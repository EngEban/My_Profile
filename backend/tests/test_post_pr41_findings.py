"""Post-PR #41 findings: migration backfill, SSRF fail-closed,
multiple intakes, CAS message durability, owner-takeover race, CI lock.
"""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import AgentLead, AgentMessage, AgentSession
from app.services import agent_conversation
from app.services.agent_common import hash_value

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def _alembic(db_path: Path, *args: str) -> None:
    env = {**os.environ,
           "DATABASE_URL": f"sqlite:///{db_path}",
           "ENVIRONMENT": "test",
           "SECRET_KEY": "ci-only-secret-key-not-used-for-deployment-123456789",
           "COOKIE_SECURE": "false"}
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND,
                   env=env, check=True, capture_output=True, text=True)


# --- Phase 1: migration 0014 backfills state_version from state["_v"] ---

def test_migration_backfills_legacy_session_versions(tmp_path):
    db_path = tmp_path / "legacy.db"
    _alembic(db_path, "upgrade", "0012_agent_control")
    states = [
        {"_v": 4, "intake": {"name": "A"}, "awaiting_confirmation": True},
        {"_v": 0},
        {"intake_field": "name"},          # missing _v
        {"_v": None},                      # null
        {"_v": "seven"},                   # malformed
        {"_v": "7"},                       # numeric string
        {"_v": -3},                        # negative
        {"_v": True},                      # bool is not a version
        {"_v": 2.0},                       # integral float
    ]
    raw = sqlite3.connect(db_path)
    for i, state in enumerate(states):
        raw.execute(
            "INSERT INTO agent_sessions (token_hash, language, mode, state,"
            " ip_hash, created_at, updated_at) VALUES (?, 'en', 'agent', ?,"
            " '', '2026-12-30 00:00:00', '2026-12-30 00:00:00')",
            (hash_value(f"legacy-{i}"), json.dumps(state)))
    raw.commit()
    raw.close()

    _alembic(db_path, "upgrade", "head")
    raw = sqlite3.connect(db_path)
    rows = raw.execute(
        "SELECT state, state_version FROM agent_sessions ORDER BY id").fetchall()
    raw.close()
    assert [r[1] for r in rows] == [4, 0, 0, 0, 0, 7, 0, 0, 2]
    # Legacy JSON preserved untouched.
    assert json.loads(rows[0][0])["_v"] == 4

    # An upgraded legacy session continues its intake: the confirmation
    # persists, CAS succeeds, and the version advances 4 -> 5.
    engine = create_engine(f"sqlite:///{db_path}")
    session = sessionmaker(bind=engine)()
    result = agent_conversation.send_message(
        session,
        agent_conversation.MessageCommand(
            session_token="legacy-0", content="yes"),
        "127.0.0.1", notify_owner=lambda db, s, b: True,
        notify_new_visitor=lambda db, s, b: True)
    assert result["lead_created"] is True
    assert result.get("superseded") is not True
    row = session.query(AgentSession).order_by(AgentSession.id).first()
    assert row.state_version == 5
    assert row.state["_v"] == 5
    assert session.query(AgentLead).count() == 1
    assert session.get(AgentMessage, result["visitor_message_id"]) is not None
    session.close()
    engine.dispose()


def test_migration_fresh_database_head(tmp_path):
    db_path = tmp_path / "fresh.db"
    _alembic(db_path, "upgrade", "head")
    _alembic(db_path, "downgrade", "0012_agent_control")
    _alembic(db_path, "upgrade", "head")


def test_revision_ids_fit_alembic_version_column():
    """PostgreSQL enforces alembic_version.version_num VARCHAR(32);
    SQLite does not, so an over-long revision id passes locally and
    breaks _update_version on Postgres (0014 was 35 chars)."""
    import re

    versions = BACKEND / "migrations" / "versions"
    revisions = {}
    for path in sorted(versions.glob("[0-9]*.py")):
        text = path.read_text()
        revision = re.search(r'^revision = "([^"]+)"', text, re.M).group(1)
        down = re.search(r'^down_revision = (?:"([^"]+)"|None)', text, re.M)
        assert len(revision) <= 32, f"{path.name}: {revision!r} exceeds 32"
        assert revision not in revisions, f"duplicate revision {revision}"
        revisions[revision] = down.group(1)
    # Single linear chain: every down_revision exists, exactly one root
    # and one head.
    for revision, down in revisions.items():
        assert down is None or down in revisions, f"{revision} -> {down}"
    assert sum(1 for down in revisions.values() if down is None) == 1
    referenced = {down for down in revisions.values() if down}
    assert len(set(revisions) - referenced) == 1


# --- Phase 2: SSRF guard fails closed and connections are pinned ---

from app.core import netguard  # noqa: E402


@pytest.mark.parametrize("answers", [
    ["10.0.0.5"], ["127.0.0.1"], ["169.254.169.254"], ["192.168.1.1"],
    ["::1"], ["fe80::1"], ["fd00::1"], ["224.0.0.1"], ["0.0.0.0"],
    ["93.184.216.34", "10.0.0.5"],            # mixed public + private
    ["2606:2800:220:1:248:1893:25c8:1946", "::1"],
])
def test_netguard_rejects_prohibited_answers(monkeypatch, answers):
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: answers)
    with pytest.raises(netguard.BlockedHostError):
        netguard.resolve_validated_ips("evil.example.com")


def test_netguard_dns_failure_and_empty_fail_closed(monkeypatch):
    def boom(host):
        raise OSError("NXDOMAIN-ish")
    monkeypatch.setattr(netguard, "resolve_host_ips", boom)
    with pytest.raises(netguard.BlockedHostError):
        netguard.resolve_validated_ips("unresolvable.example.com")
    with pytest.raises(netguard.BlockedHostError):
        netguard.assert_public_host("unresolvable.example.com")
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: [])
    with pytest.raises(netguard.BlockedHostError):
        netguard.resolve_validated_ips("empty.example.com")


def test_netguard_public_and_explicit_opt_ins(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["93.184.216.34",
                                   "2606:2800:220:1:248:1893:25c8:1946"])
    assert netguard.resolve_validated_ips("api.groq.com") == [
        "93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"]
    # Literal private IP blocked by default, allowed only explicitly.
    with pytest.raises(netguard.BlockedHostError):
        netguard.resolve_validated_ips("10.0.0.5")
    assert netguard.resolve_validated_ips(
        "10.0.0.5", allow_internal=True) == ["10.0.0.5"]
    assert netguard.resolve_validated_ips(
        "127.0.0.1", allow_loopback=True) == ["127.0.0.1"]
    with pytest.raises(netguard.BlockedHostError):
        netguard.resolve_validated_ips("localhost")
    assert netguard.resolve_validated_ips(
        "localhost", allow_loopback=True) == ["127.0.0.1"]
    # Metadata stays blocked even with the internal opt-in.
    with pytest.raises(netguard.BlockedHostError):
        netguard.resolve_validated_ips(
            "169.254.169.254", allow_internal=True)
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: ["10.1.2.3"])
    assert netguard.resolve_validated_ips(
        "relay.internal", allow_internal=True) == ["10.1.2.3"]


def test_provider_connection_pinned_to_validated_ip(monkeypatch):
    """Second DNS answer (rebinding) is never consulted: the socket
    goes to the validated IP while Host/SNI keep the hostname."""
    import socket as socket_module

    from app.services import agent_providers

    answers = iter([["93.184.216.34"], ["10.0.0.5"]])
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: next(answers))
    connected = {}

    class FakeSock:
        def makefile(self, mode, **kw):
            import io
            return io.BytesIO(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Content-Length: 2\r\n\r\n{}")

        def sendall(self, data):
            connected["request"] = data

        def close(self):
            pass

    def fake_create_connection(address, timeout=None, source_address=None):
        connected["address"] = address
        return FakeSock()

    monkeypatch.setattr(socket_module, "create_connection",
                        fake_create_connection)
    provider = agent_providers.ProviderConfig(
        id=1, name="g", base_url="http://provider.example/v1",
        model="m", api_key="k", daily_cap=10)
    result = agent_providers.test_connection(provider)
    assert connected["address"] == ("93.184.216.34", 80)
    assert b"Host: provider.example" in connected["request"]
    assert result["ok"] is True


def test_provider_redirect_refused(monkeypatch):
    import socket as socket_module

    from app.services import agent_providers

    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["93.184.216.34"])
    seen = []

    class FakeSock:
        def makefile(self, mode, **kw):
            import io
            return io.BytesIO(
                b"HTTP/1.1 302 Found\r\n"
                b"Location: http://169.254.169.254/latest\r\n"
                b"Content-Length: 0\r\n\r\n")

        def sendall(self, data):
            seen.append(data)

        def close(self):
            pass

    monkeypatch.setattr(socket_module, "create_connection",
                        lambda address, timeout=None, source_address=None:
                        FakeSock())
    provider = agent_providers.ProviderConfig(
        id=1, name="g", base_url="http://provider.example/v1",
        model="m", api_key="k", daily_cap=10)
    result = agent_providers.test_connection(provider)
    assert result["ok"] is False
    assert len(seen) == 1  # redirect target never contacted


def test_smtp_connection_pinned_and_tls_hostname(monkeypatch):
    import smtplib

    from app.services import notifications

    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["142.250.1.1"])
    calls = {}

    class FakeSMTP:
        def __init__(self, timeout=None):
            calls["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def connect(self, host, port):
            calls["connect"] = (host, port)
            calls["tls_hostname"] = self._host

        def starttls(self, context=None):
            calls["starttls"] = True

        def login(self, u, p):
            calls["login"] = u

        def send_message(self, msg):
            calls["sent"] = msg["Subject"]

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    notifications._send_email(
        "owner@example.com", "hi", "body",
        config={"host": "smtp.gmail.com", "port": 587,
                "username": "owner@gmail.com", "password": "app-pw",
                "from": "owner@gmail.com", "use_tls": True})
    assert calls["connect"] == ("142.250.1.1", 587)
    assert calls["tls_hostname"] == "smtp.gmail.com"
    assert calls["sent"] == "hi"


def test_smtp_dns_failure_fails_closed(monkeypatch):
    from app.services import notifications

    def boom(host):
        raise OSError("dns down")
    monkeypatch.setattr(netguard, "resolve_host_ips", boom)
    with pytest.raises(netguard.BlockedHostError):
        notifications._send_email(
            "owner@example.com", "hi", "body",
            config={"host": "smtp.gmail.com", "port": 587,
                    "username": "", "password": "",
                    "from": "owner@gmail.com", "use_tls": True})



def _file_engine(tmp_path, name):
    """File SQLite in WAL mode: a reader transaction in one worker
    must not block another worker's commit (as on PostgreSQL)."""
    engine = create_engine(f"sqlite:///{tmp_path}/{name}",
                           connect_args={"timeout": 30})

    @event.listens_for(engine, "connect")
    def _wal(conn, _record):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")

    Base.metadata.create_all(bind=engine)
    return engine

# --- Phases 3-5: multiple intakes, CAS durability, takeover race ---

def _make_session(db, token="tok", state=None, mode="agent", version=0):
    s = AgentSession(token_hash=hash_value(token), language="en", mode=mode,
                     state=state or {}, state_version=version)
    db.add(s)
    db.commit()
    return s


def _send(db, token, text, notifications=None):
    return agent_conversation.send_message(
        db, agent_conversation.MessageCommand(session_token=token,
                                              content=text),
        "127.0.0.1",
        notify_owner=lambda d, s, b: (notifications.append(s)
                                      if notifications is not None else True),
        notify_new_visitor=lambda d, s, b: True)


def _full_intake(db, token, name, notifications):
    _send(db, token, "I want to request a project", notifications)
    for answer in [name, f"{name.lower()}@gmail.com", "website",
                   f"landing page for {name}", "not urgent"]:
        _send(db, token, answer, notifications)
    return _send(db, token, "yes", notifications)


def test_second_intake_same_session_creates_second_lead(db):
    _make_session(db)
    notes = []
    first = _full_intake(db, "tok", "Alice", notes)
    assert first["lead_created"] is True
    # Repeated confirmation of the same intake: no duplicate.
    again = _send(db, "tok", "yes", notes)
    assert again["lead_created"] is True
    assert db.query(AgentLead).count() == 1
    # A new independent intake in the same session: a second lead,
    # with its own notification.
    second = _full_intake(db, "tok", "Bob", notes)
    assert second["lead_created"] is True
    leads = db.query(AgentLead).order_by(AgentLead.id).all()
    assert [lead.name for lead in leads] == ["Alice", "Bob"]
    assert leads[0].intake_key and leads[1].intake_key
    assert leads[0].intake_key != leads[1].intake_key
    lead_notes = [n for n in notes if "lead" in n]
    assert len(lead_notes) == 2
    # Repeated confirmation of the second intake: still two.
    _send(db, "tok", "yes", notes)
    assert db.query(AgentLead).count() == 2


def test_concurrent_duplicate_confirmation_one_lead(tmp_path):
    """Genuine concurrency: two threads, independent DB sessions,
    released by a Barrier at the same point, confirm the same intake
    (bypassing the in-process session lock, as separate workers
    would). Exactly one lead; both outcomes consistent."""
    import threading

    engine = _file_engine(tmp_path, "race.db")
    maker = sessionmaker(bind=engine)
    setup = maker()
    intake = {"_intake_id": "abc123", "name": "A", "contact": "a@gmail.com",
              "request_type": "website", "description": "site",
              "timeline": "soon"}
    s = _make_session(setup, state={"intake": intake,
                                    "awaiting_confirmation": True, "_v": 1},
                      version=1)
    session_id = s.id
    setup.close()

    barrier = threading.Barrier(2)
    results, errors = [], []

    def worker(n):
        db = maker()
        try:
            session = db.query(AgentSession).one()
            barrier.wait(timeout=10)
            results.append(agent_conversation._send_message_locked(
                db,
                agent_conversation.MessageCommand(
                    session_token="tok", content="yes",
                    client_message_id=f"confirm-{n}"),
                "127.0.0.1", session,
                notify_new_visitor=lambda d, s_, b: True,
                notify_owner=lambda d, s_, b: True))
        except Exception as exc:  # noqa: BLE001 - asserted below
            errors.append(exc)
        finally:
            db.close()

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    assert errors == []
    check = maker()
    assert check.query(AgentLead).count() == 1
    assert check.query(AgentLead).one().intake_key == "abc123"
    assert all(r["lead_created"] for r in results)
    assert check.get(AgentSession, session_id).state["lead_id"] is not None
    # Both visitor messages durable with real ids.
    for r in results:
        assert check.get(AgentMessage, r["visitor_message_id"]) is not None
    check.close()
    engine.dispose()


def test_cas_loser_visitor_message_not_silently_lost(tmp_path, monkeypatch):
    """Worker B loads the session, worker A advances it, B's turn must
    be retried against fresh state — its message persisted, no fake id,
    no duplicate side effects."""
    engine = _file_engine(tmp_path, "cas.db")
    maker = sessionmaker(bind=engine)
    setup = maker()
    _make_session(setup)
    setup.close()

    worker_b = maker()
    original_enforce = agent_conversation._enforce_limits
    advanced = {"done": False}

    def enforce_with_interference(db_, session_, ip_):
        # Worker B already loaded the session (version 0); worker A
        # advances it before B writes anything.
        if not advanced["done"]:
            advanced["done"] = True
            # A second *worker process* would not share the in-process
            # session lock; call the locked body directly to model it.
            worker_a = maker()
            session_a = worker_a.query(AgentSession).one()
            agent_conversation._send_message_locked(
                worker_a,
                agent_conversation.MessageCommand(
                    session_token="tok",
                    content="I want to request a project"),
                "127.0.0.1", session_a,
                lambda d, s, b: True, lambda d, s, b: True)
            worker_a.close()
        return original_enforce(db_, session_, ip_)

    monkeypatch.setattr(agent_conversation, "_enforce_limits",
                        enforce_with_interference)
    result = _send(worker_b, "tok", "hello there", [])
    assert result.get("superseded") is not True
    check = maker()
    visitor = (check.query(AgentMessage)
               .filter(AgentMessage.role == "visitor").all())
    contents = sorted(m.content for m in visitor)
    assert contents == ["I want to request a project", "hello there"]
    assert check.get(AgentMessage, result["visitor_message_id"]) is not None
    assert check.query(AgentLead).count() == 0
    worker_b.close()
    check.close()
    engine.dispose()


def test_finalize_superseded_reports_only_persisted_message(db):
    s = _make_session(db, state={"_v": 2}, version=2)
    committed = AgentMessage(session_id=s.id, role="visitor", content="yes")
    db.add(committed); db.commit()  # noqa: E702
    won = agent_conversation._finalize(
        db, s, committed, "done", "en", {"lead_id": 1},
        expected_version=2, expected_mode="agent")
    assert won["superseded"] is False
    # Loser whose visitor message was never committed: id must be None,
    # never a rolled-back id presented as accepted.
    ghost = AgentMessage(session_id=s.id, role="visitor", content="yes again")
    db.add(ghost); db.flush()  # noqa: E702
    lost = agent_conversation._finalize(
        db, s, ghost, "done again", "en", {"lead_id": 2},
        expected_version=2, expected_mode="agent")
    assert lost["superseded"] is True
    assert lost["visitor_message_id"] is None
    assert db.query(AgentMessage).filter(
        AgentMessage.content == "yes again").count() == 0


def test_owner_takeover_blocks_stale_agent_reply(tmp_path, monkeypatch):
    from app.services import agent_admin

    engine = _file_engine(tmp_path, "takeover.db")
    maker = sessionmaker(bind=engine)
    setup = maker()
    s = _make_session(setup)
    session_id = s.id
    setup.close()

    worker = maker()
    original_enforce = agent_conversation._enforce_limits
    taken = {"done": False}

    def enforce_with_takeover(db_, session_, ip_):
        if not taken["done"]:
            taken["done"] = True
            admin = maker()
            agent_admin.takeover(admin, session_id)
            admin.close()
        return original_enforce(db_, session_, ip_)

    monkeypatch.setattr(agent_conversation, "_enforce_limits",
                        enforce_with_takeover)
    result = _send(worker, "tok", "I want to request a project", [])
    check = maker()
    session = check.get(AgentSession, session_id)
    assert session.mode == "owner"
    agent_replies = [m.content for m in check.query(AgentMessage)
                     .filter(AgentMessage.role == "agent").all()]
    # No stale intake question from the agent after takeover; the
    # retried turn is handled in owner mode (ack), message persisted.
    assert not any("name" in c.lower() and "?" in c for c in agent_replies)
    assert check.get(AgentMessage, result["visitor_message_id"]) is not None
    worker.close()
    check.close()
    engine.dispose()


def test_admin_transitions_bump_version(db):
    from app.services import agent_admin

    s = _make_session(db, state={"_v": 0}, version=0)
    agent_admin.takeover(db, s.id)
    db.refresh(s)
    assert (s.mode, s.state_version, s.state["_v"]) == ("owner", 1, 1)
    agent_admin.owner_reply(db, s.id, "hi, Eban here")
    db.refresh(s)
    assert (s.mode, s.state_version) == ("owner", 2)
    agent_admin.release(db, s.id)
    db.refresh(s)
    assert (s.mode, s.state_version) == ("agent", 3)
    agent_admin.close(db, s.id)
    db.refresh(s)
    assert (s.mode, s.state_version) == ("closed", 4)
    # Closing again is a no-op (no extra bump/message).
    agent_admin.close(db, s.id)
    db.refresh(s)
    assert s.state_version == 4


def test_normal_agent_reply_without_takeover(db):
    _make_session(db)
    result = _send(db, "tok", "I want to request a project", [])
    assert result["superseded"] is False
    assert result["reply"]
    assert db.get(AgentMessage, result["reply_message_id"]) is not None


# --- Phase 6: CI installs the same dev lockfile it audits ---

def test_ci_installs_audited_dev_lockfile():
    ci = (BACKEND.parent / ".github" / "workflows" / "ci.yml").read_text()
    assert "pip install -r backend/requirements-dev.txt" not in ci
    assert ci.count(
        "pip install -r backend/requirements-dev.lock.txt") >= 3
    assert "pip_audit -r backend/requirements-dev.lock.txt" in ci
    assert "pip_audit -r backend/requirements.lock.txt" in ci
    # Every dev tool declared in requirements-dev.txt is pinned in the lock.
    lock = (BACKEND / "requirements-dev.lock.txt").read_text().lower()
    for tool in ("pytest==", "pytest-cov==", "ruff==", "mypy==", "httpx=="):
        assert tool in lock
