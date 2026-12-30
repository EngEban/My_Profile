"""Final reliability hardening after PR #42: closed-session races,
stale provider recovery, migration downgrade, POST/SMTP replay,
genuine intake concurrency, populated PostgreSQL migration CI."""
import threading

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models import AgentMessage, AgentSession
from app.services import agent_admin
from app.services.agent_common import hash_value


def _file_engine(tmp_path, name):
    engine = create_engine(f"sqlite:///{tmp_path}/{name}",
                           connect_args={"timeout": 30})

    @event.listens_for(engine, "connect")
    def _wal(conn, _record):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")

    Base.metadata.create_all(bind=engine)
    return engine


def _make_session(db, token="tok", state=None, mode="agent", version=0):
    s = AgentSession(token_hash=hash_value(token), language="en", mode=mode,
                     state=state or {"_v": version}, state_version=version)
    db.add(s)
    db.commit()
    return s


# --- Phase 1: closed is terminal under concurrent admin transitions ---

def _race_close_wins(tmp_path, monkeypatch, loser_op, start_mode="owner"):
    """Loser loads the open session in its own thread/session, close
    commits from another session, then the loser attempts its
    transition with the stale snapshot. Returns (outcome, check_db)."""
    engine = _file_engine(tmp_path, "race.db")
    maker = sessionmaker(bind=engine)
    setup = maker()
    session_id = _make_session(setup, mode=start_mode).id
    setup.close()

    loaded = threading.Event()
    proceed = threading.Event()
    original_get = agent_admin.get_admin_session

    def gated_get(db, sid):
        row = original_get(db, sid)
        if threading.current_thread().name == "loser":
            loaded.set()
            assert proceed.wait(timeout=10)
        return row

    monkeypatch.setattr(agent_admin, "get_admin_session", gated_get)
    outcome = {}

    def loser():
        db = maker()
        try:
            outcome["result"] = loser_op(db, session_id)
        except HTTPException as exc:
            outcome["error"] = exc.status_code
        finally:
            db.close()

    thread = threading.Thread(target=loser, name="loser")
    thread.start()
    assert loaded.wait(timeout=10)
    closer = maker()
    agent_admin.close(closer, session_id)
    closer.close()
    proceed.set()
    thread.join(timeout=10)
    assert not thread.is_alive()
    return outcome, maker, engine, session_id


@pytest.mark.parametrize("op_name,start_mode", [
    ("release", "owner"), ("takeover", "agent"), ("owner_reply", "owner"),
])
def test_close_race_cannot_reopen(tmp_path, monkeypatch, op_name, start_mode):
    ops = {
        "release": lambda db, sid: agent_admin.release(db, sid),
        "takeover": lambda db, sid: agent_admin.takeover(db, sid),
        "owner_reply": lambda db, sid: agent_admin.owner_reply(db, sid, "hi"),
    }
    outcome, maker, engine, session_id = _race_close_wins(
        tmp_path, monkeypatch, ops[op_name], start_mode)
    assert outcome.get("error") == 409
    check = maker()
    row = check.get(AgentSession, session_id)
    assert row.mode == "closed"
    assert row.state_version == 1  # only the close bumped it
    contents = [m.content for m in check.query(AgentMessage).all()]
    assert len(contents) == 1  # only the closing message
    assert "closed" in contents[0]
    assert not any("back with you" in c or "joined" in c or c == "hi"
                   for c in contents)
    check.close()
    engine.dispose()


def test_concurrent_double_close_idempotent(tmp_path, monkeypatch):
    outcome, maker, engine, session_id = _race_close_wins(
        tmp_path, monkeypatch,
        lambda db, sid: agent_admin.close(db, sid), start_mode="agent")
    # The losing close is a safe no-op, not an error or a duplicate.
    assert outcome["result"]["mode"] == "closed"
    assert outcome["result"]["message_id"] is None
    check = maker()
    row = check.get(AgentSession, session_id)
    assert (row.mode, row.state_version) == ("closed", 1)
    assert check.query(AgentMessage).count() == 1
    check.close()
    engine.dispose()


def test_normal_takeover_release_and_repeat_takeover(tmp_path):
    engine = _file_engine(tmp_path, "normal.db")
    maker = sessionmaker(bind=engine)
    db = maker()
    sid = _make_session(db).id
    assert agent_admin.takeover(db, sid)["mode"] == "owner"
    # Repeat takeover while already owner stays explicitly allowed.
    assert agent_admin.takeover(db, sid)["mode"] == "owner"
    assert agent_admin.release(db, sid)["mode"] == "agent"
    row = db.get(AgentSession, sid)
    db.refresh(row)
    assert row.state_version == 3
    db.close()
    engine.dispose()


# --- Phase 2: stale provider processing always reaches terminal ---

from datetime import UTC, datetime, timedelta  # noqa: E402

from app.models import AgentLead, NotificationOutbox  # noqa: E402
from app.services import agent_conversation  # noqa: E402


def _stale_setup(tmp_path, name, mode="agent", version=2, state=None):
    engine = _file_engine(tmp_path, name)
    maker = sessionmaker(bind=engine)
    db = maker()
    session = _make_session(db, mode=mode, version=version,
                            state=state if state is not None else {"_v": version})
    visitor = AgentMessage(
        session_id=session.id, role="visitor", content="What services?",
        client_message_id="stale-1",
        response_payload={
            "status": "processing",
            "started_at": (datetime.now(UTC) - timedelta(seconds=120)).isoformat(),
            "fallback": "Published fallback answer.",
            "suffix": "\n\nSTALE-SUFFIX",
            "state": {"_v": 2}, "language": "en"},
        created_at=datetime.now(UTC) - timedelta(seconds=120))
    db.add(visitor)
    db.commit()
    ids = (session.id, visitor.id)
    db.close()
    return maker, engine, ids


def _retry_stale(maker, notes):
    db = maker()
    try:
        return agent_conversation.send_message(
            db, agent_conversation.MessageCommand(
                session_token="tok", content="What services?",
                client_message_id="stale-1"),
            "127.0.0.1",
            notify_owner=lambda d, s, b: notes.append(s) or True,
            notify_new_visitor=lambda d, s, b: notes.append(s) or True)
    finally:
        db.close()


def test_stale_unchanged_session_completes(tmp_path):
    maker, engine, (sid, vid) = _stale_setup(tmp_path, "a.db")
    notes = []
    result = _retry_stale(maker, notes)
    assert result["visitor_message_id"] == vid
    assert result["reply"] == "Published fallback answer.\n\nSTALE-SUFFIX"
    assert result["superseded"] is False
    check = maker()
    assert check.get(AgentSession, sid).state_version == 3
    payload = check.get(AgentMessage, vid).response_payload
    assert payload.get("status") != "processing"
    assert payload["reply"] == result["reply"]
    check.close()

    engine.dispose()


def test_stale_after_newer_message_preserves_state(tmp_path):
    maker, engine, (sid, vid) = _stale_setup(
        tmp_path, "b.db", version=5, state={"_v": 5, "lead_id": 9})
    notes = []
    result = _retry_stale(maker, notes)
    # Deterministic fallback, stale suffix dropped, state untouched.
    assert result["reply"] == "Published fallback answer."
    assert result["superseded"] is False
    check = maker()
    row = check.get(AgentSession, sid)
    assert (row.state_version, row.state) == (5, {"_v": 5, "lead_id": 9})
    assert check.query(AgentMessage).filter(
        AgentMessage.client_message_id == "stale-1").count() == 1
    assert check.query(AgentLead).count() == 0
    assert check.query(NotificationOutbox).count() == 0
    assert notes == []
    payload = check.get(AgentMessage, vid).response_payload
    assert payload.get("status") != "processing"
    assert check.get(AgentMessage, result["reply_message_id"]) is not None
    check.close()

    engine.dispose()


@pytest.mark.parametrize("mode", ["owner", "closed"])
def test_stale_after_takeover_or_close(tmp_path, mode):
    maker, engine, (sid, vid) = _stale_setup(
        tmp_path, f"{mode}.db", mode=mode, version=3, state={"_v": 3})
    notes = []
    result = _retry_stale(maker, notes)
    assert result["reply"] is None
    assert result["superseded"] is True
    assert result["mode"] == mode
    check = maker()
    row = check.get(AgentSession, sid)
    assert (row.mode, row.state_version) == (mode, 3)  # not reopened/bumped
    assert check.query(AgentMessage).filter(
        AgentMessage.role == "agent").count() == 0
    assert check.get(AgentMessage, vid).response_payload.get("status") != "processing"
    check.close()

    engine.dispose()


def test_stale_repeated_retry_stable(tmp_path):
    maker, engine, (sid, _vid) = _stale_setup(
        tmp_path, "e.db", version=5, state={"_v": 5})
    notes = []
    first = _retry_stale(maker, notes)
    for _ in range(3):
        again = _retry_stale(maker, notes)
        assert again["duplicate"] is True
        assert again["reply"] == first["reply"]
        assert again["reply_message_id"] == first["reply_message_id"]
    check = maker()
    assert check.get(AgentSession, sid).state_version == 5
    assert check.query(AgentMessage).count() == 2  # visitor + one reply
    assert check.query(AgentLead).count() == 0
    assert check.query(NotificationOutbox).count() == 0
    check.close()

    engine.dispose()


# --- Phase 3: migration 0014 downgrade preserves compatibility ---

import json  # noqa: E402
import os  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


def _alembic(db_path, *args):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}",
           "ENVIRONMENT": "test",
           "SECRET_KEY": "ci-only-secret-key-not-used-for-deployment-123456789",
           "COOKIE_SECURE": "false"}
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND,
                   env=env, check=True, capture_output=True, text=True)


def _versions(db_path):
    raw = sqlite3.connect(db_path)
    rows = raw.execute(
        "SELECT state, state_version FROM agent_sessions ORDER BY id").fetchall()
    raw.close()
    return rows


def test_migration_0014_downgrade_to_0013_preserves_versions(tmp_path):
    db_path = tmp_path / "populated.db"
    _alembic(db_path, "upgrade", "0012_agent_control")
    states = [{"_v": 12}, {"_v": 0}, {"intake_field": "name"},
              {"_v": None}, {"_v": "bad"}]
    raw = sqlite3.connect(db_path)
    for i, state in enumerate(states):
        raw.execute(
            "INSERT INTO agent_sessions (token_hash, language, mode, state,"
            " ip_hash, created_at, updated_at) VALUES (?, 'en', 'agent', ?,"
            " '', '2026-12-30 00:00:00', '2026-12-30 00:00:00')",
            (hash_value(f"mig-{i}"), json.dumps(state)))
    raw.commit()

    raw.close()

    _alembic(db_path, "upgrade", "head")
    assert [r[1] for r in _versions(db_path)] == [12, 0, 0, 0, 0]

    # Downgrade to 0013 must not reset backfilled versions.
    _alembic(db_path, "downgrade", "0013_external_review_fixes")
    rows = _versions(db_path)
    assert [r[1] for r in rows] == [12, 0, 0, 0, 0]
    assert json.loads(rows[0][0])["_v"] == 12
    # CAS behaviour paired with 0013: conditional update on the
    # preserved version succeeds exactly once.
    raw = sqlite3.connect(db_path)
    cur = raw.execute(
        "UPDATE agent_sessions SET state_version = 13"
        " WHERE id = 1 AND state_version = 12")
    assert cur.rowcount == 1
    cur = raw.execute(
        "UPDATE agent_sessions SET state_version = 13"
        " WHERE id = 1 AND state_version = 12")
    assert cur.rowcount == 0
    raw.execute("UPDATE agent_sessions SET state = ? WHERE id = 1",
                (json.dumps({"_v": 13}),))
    raw.commit()

    raw.close()

    _alembic(db_path, "upgrade", "head")
    assert [r[1] for r in _versions(db_path)] == [13, 0, 0, 0, 0]
    # Full cycle to 0012 (column dropped there) and back still works.
    _alembic(db_path, "downgrade", "0012_agent_control")
    _alembic(db_path, "upgrade", "head")
    assert [r[1] for r in _versions(db_path)] == [13, 0, 0, 0, 0]


# --- Phase 4: IP failover never replays a transmitted POST / email ---

import io  # noqa: E402
import socket as socket_module  # noqa: E402

from app.core import netguard  # noqa: E402
from app.services import agent_providers, notifications  # noqa: E402

_CHAT_OK = (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            b"Content-Length: 52\r\n\r\n"
            b'{"choices":[{"message":{"content":"hello"}}]}')


class _FakeSock:
    def __init__(self, response=_CHAT_OK, read_error=False):
        self.response = response
        self.read_error = read_error
        self.sent = []
        self.closed = False

    def makefile(self, mode, **kw):
        if self.read_error:
            class _Boom(io.BytesIO):
                def readline(self, *a):
                    raise ConnectionResetError("reset after POST")
            return _Boom(b"")
        return io.BytesIO(self.response)

    def sendall(self, data):
        self.sent.append(data)

    def close(self):
        self.closed = True


def _provider(url="http://provider.example/v1"):
    return agent_providers.ProviderConfig(
        id=1, name="g", base_url=url, model="m",
        api_key="sk-secret", daily_cap=10)


def test_provider_failover_before_transmission_sends_once(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["1.1.1.1", "2.2.2.2", "3.3.3.3"])
    attempts, socks = [], []

    def fake_connect(address, timeout=None, source_address=None):
        attempts.append(address)
        if len(attempts) < 3:
            raise OSError("connect refused")
        sock = _FakeSock()
        socks.append(sock)
        return sock

    monkeypatch.setattr(socket_module, "create_connection", fake_connect)
    result = agent_providers.chat_completion(_provider(), [{"role": "user", "content": "hi"}])
    assert result["content"] == "hello"
    assert attempts == [("1.1.1.1", 80), ("2.2.2.2", 80), ("3.3.3.3", 80)]
    assert len(socks) == 1 and len(socks[0].sent) >= 1
    assert b"POST /v1/chat/completions" in b"".join(socks[0].sent)
    assert b"Host: provider.example" in b"".join(socks[0].sent)


def test_provider_no_replay_after_post_accepted(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["1.1.1.1", "2.2.2.2"])
    attempts, socks = [], []

    def fake_connect(address, timeout=None, source_address=None):
        attempts.append(address)
        sock = _FakeSock(read_error=True)
        socks.append(sock)
        return sock

    monkeypatch.setattr(socket_module, "create_connection", fake_connect)
    result = agent_providers.chat_completion(_provider(), [{"role": "user", "content": "hi"}])
    assert result is None  # ambiguous failure -> provider fallback
    assert attempts == [("1.1.1.1", 80)]  # second IP never contacted
    assert len(socks) == 1
    assert b"POST /v1/chat/completions" in b"".join(socks[0].sent)


def test_provider_https_sni_and_cert_verification(monkeypatch):
    import ssl as ssl_module
    resolutions = []
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: resolutions.append(h) or ["1.1.1.1"])
    real_context = ssl_module.create_default_context()
    assert real_context.check_hostname is True
    assert real_context.verify_mode == ssl_module.CERT_REQUIRED
    wrapped = {}

    class FakeContext:
        check_hostname = True
        verify_mode = ssl_module.CERT_REQUIRED

        def wrap_socket(self, sock, server_hostname=None):
            wrapped["server_hostname"] = server_hostname
            return _FakeSock()

    monkeypatch.setattr(agent_providers.ssl, "create_default_context",
                        lambda: FakeContext())
    attempts = []
    monkeypatch.setattr(
        socket_module, "create_connection",
        lambda address, timeout=None, source_address=None:
        attempts.append(address) or _FakeSock())
    result = agent_providers.chat_completion(
        _provider("https://provider.example/v1"),
        [{"role": "user", "content": "hi"}])
    assert result["content"] == "hello"
    assert attempts == [("1.1.1.1", 443)]
    assert wrapped["server_hostname"] == "provider.example"
    assert resolutions == ["provider.example"]  # resolved once, pinned


def test_provider_redirect_never_sends_key_elsewhere(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: ["1.1.1.1"])
    socks = []

    def fake_connect(address, timeout=None, source_address=None):
        sock = _FakeSock(response=(
            b"HTTP/1.1 302 Found\r\n"
            b"Location: http://169.254.169.254/latest\r\n"
            b"Content-Length: 0\r\n\r\n"))
        socks.append(sock)
        return sock

    monkeypatch.setattr(socket_module, "create_connection", fake_connect)
    result = agent_providers.chat_completion(_provider(), [{"role": "user", "content": "hi"}])
    assert result is None
    assert len(socks) == 1  # redirect target never contacted


def _smtp_config():
    return {"host": "smtp.example.com", "port": 587,
            "username": "owner@example.com", "password": "app-pw",
            "from": "owner@example.com", "use_tls": True}


def test_smtp_failover_before_data(monkeypatch):
    import smtplib
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["1.1.1.1", "2.2.2.2"])
    connects, sends = [], []

    class FakeSMTP:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def connect(self, host, port):
            connects.append(host)
            if host == "1.1.1.1":
                raise OSError("connect refused")

        def starttls(self, context=None):
            pass

        def login(self, u, p):
            pass

        def send_message(self, msg):
            sends.append(msg["Message-ID"])

    monkeypatch.setattr(smtplib, "SMTP", lambda timeout=None: FakeSMTP())
    notifications._send_email("owner@example.com", "hi", "body",
                              config=_smtp_config(),
                              message_id="<outbox-1@portfolio>")
    assert connects == ["1.1.1.1", "2.2.2.2"]
    assert sends == ["<outbox-1@portfolio>"]


def test_smtp_no_resend_after_ambiguous_send_failure(monkeypatch):
    import smtplib
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["1.1.1.1", "2.2.2.2"])
    connects, sends = [], []

    class FakeSMTP:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def connect(self, host, port):
            connects.append(host)

        def starttls(self, context=None):
            pass

        def login(self, u, p):
            pass

        def send_message(self, msg):
            sends.append(1)
            raise smtplib.SMTPServerDisconnected("dropped after DATA")

    monkeypatch.setattr(smtplib, "SMTP", lambda timeout=None: FakeSMTP())
    with pytest.raises(smtplib.SMTPServerDisconnected):
        notifications._send_email("owner@example.com", "hi", "body",
                                  config=_smtp_config(),
                                  message_id="<outbox-1@portfolio>")
    assert connects == ["1.1.1.1"]  # second IP never tried
    assert sends == [1]


# --- Phase 5: genuine intake concurrency + old-confirmation retry ---

def test_simultaneous_confirmation_one_lead_one_outbox(tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "notify_email_to", "owner@example.com")
    engine = _file_engine(tmp_path, "intake-race.db")
    maker = sessionmaker(bind=engine)
    setup = maker()
    intake = {"_intake_id": "race-1", "name": "A", "contact": "a@gmail.com",
              "request_type": "website", "description": "site",
              "timeline": "soon"}
    sid = _make_session(setup, version=1, state={
        "intake": intake, "awaiting_confirmation": True, "_v": 1}).id
    setup.close()

    barrier = threading.Barrier(2)
    results, errors = [], []

    def worker(n):
        db = maker()
        try:
            session = db.query(AgentSession).one()
            barrier.wait(timeout=10)
            results.append(agent_conversation._send_message_locked(
                db, agent_conversation.MessageCommand(
                    session_token="tok", content="yes",
                    client_message_id=f"confirm-{n}"),
                "127.0.0.1", session,
                notify_new_visitor=lambda d, s, b: True,
                notify_owner=notifications.enqueue_owner))
        except Exception as exc:  # noqa: BLE001 - asserted below
            errors.append(exc)
        finally:
            db.close()

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(t.is_alive() for t in threads)
    assert errors == []
    check = maker()
    assert check.query(AgentLead).count() == 1
    assert check.query(NotificationOutbox).count() == 1
    assert all(r["lead_created"] for r in results)
    visitor_ids = {r["visitor_message_id"] for r in results}
    assert len(visitor_ids) == 2
    for vid in visitor_ids:
        assert check.get(AgentMessage, vid) is not None
    assert check.get(AgentSession, sid).state["lead_id"] is not None
    check.close()

    engine.dispose()


def test_old_confirmation_retry_does_not_resolve_new_intake(tmp_path):
    engine = _file_engine(tmp_path, "old-confirm.db")
    maker = sessionmaker(bind=engine)
    db = maker()
    intake1 = {"_intake_id": "first", "name": "A", "contact": "a@gmail.com",
               "request_type": "website", "description": "site",
               "timeline": "soon"}
    sid = _make_session(db, version=1, state={
        "intake": intake1, "awaiting_confirmation": True, "_v": 1}).id

    def send(content, client_id):
        return agent_conversation.send_message(
            db, agent_conversation.MessageCommand(
                session_token="tok", content=content,
                client_message_id=client_id),
            "127.0.0.1", notify_owner=lambda d, s, b: True,
            notify_new_visitor=lambda d, s, b: True)

    first = send("yes", "confirm-first")
    assert first["lead_created"] is True
    # Begin a second, independent intake awaiting confirmation.
    row = db.get(AgentSession, sid)
    db.refresh(row)
    intake2 = {**intake1, "_intake_id": "second", "name": "B"}
    row.state = {"intake": intake2, "awaiting_confirmation": True,
                 "_v": row.state_version}
    db.commit()
    # Retrying the original confirmation returns its stored result
    # and must not confirm/resolve the new intake.
    retry = send("yes", "confirm-first")
    assert retry["duplicate"] is True
    db.refresh(row)
    assert row.state["awaiting_confirmation"] is True
    assert row.state["intake"]["_intake_id"] == "second"
    assert db.query(AgentLead).count() == 1
    # The second intake then confirms independently: second lead.
    second = send("yes", "confirm-second")
    assert second["lead_created"] is True
    leads = db.query(AgentLead).order_by(AgentLead.id).all()
    assert [lead.intake_key for lead in leads] == ["first", "second"]
    db.close()

    engine.dispose()


def test_ci_runs_populated_postgres_migration_check():
    ci = (BACKEND.parent / ".github" / "workflows" / "ci.yml").read_text()
    assert "verify_populated_pg_migration.py" in ci
    script = (BACKEND.parent / "scripts"
              / "verify_populated_pg_migration.py").read_text()
    assert "0012_agent_control" in script
    assert "0013_external_review_fixes" in script
    assert "portfolio_migration_check" in script  # dedicated database
