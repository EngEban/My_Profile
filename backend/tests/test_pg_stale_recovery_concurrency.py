"""PostgreSQL-only concurrency proof for stale provider recovery.

_terminalize_processing must serialize against admin mode transitions
at the database level (SELECT ... FOR UPDATE on the session row):
once takeover/close wins the row lock and commits, recovery must
observe the new mode and insert no agent reply; if recovery locks
first, the transition waits and history stays serializable.

SQLite has no equivalent row-lock semantics, so these tests are
skipped there and are NOT proof on SQLite. The PostgreSQL CI job
runs this module with PG_CONCURRENCY_REQUIRED=1, which turns a
missing PostgreSQL DATABASE_URL into a hard failure instead of a
silent skip.
"""
import faulthandler
import os
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.models import AgentLead, AgentMessage, AgentSession, NotificationOutbox
from app.services import agent_admin, agent_conversation
from app.services.agent_common import hash_value

DATABASE_URL = os.environ.get("DATABASE_URL", "")
if os.environ.get("PG_CONCURRENCY_REQUIRED") == "1" and not (
        DATABASE_URL.startswith("postgresql")):
    raise RuntimeError(
        "PG_CONCURRENCY_REQUIRED=1 but DATABASE_URL is not PostgreSQL; "
        "the stale-recovery concurrency tests must not be skipped")

pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith("postgresql"),
    reason="PostgreSQL row-lock semantics required; SQLite cannot prove this")


@pytest.fixture()
def pg():
    engine = create_engine(DATABASE_URL)
    maker = sessionmaker(bind=engine)
    db = maker()
    session = AgentSession(
        token_hash=hash_value(f"pg-race-{uuid.uuid4().hex}"),
        language="en", mode="agent",
        state={"_v": 5}, state_version=5)
    db.add(session)
    db.flush()
    visitor = AgentMessage(
        session_id=session.id, role="visitor", content="What services?",
        client_message_id=f"stale-{uuid.uuid4().hex}",
        response_payload={
            "status": "processing",
            "started_at": (datetime.now(UTC) - timedelta(seconds=120)).isoformat(),
            "fallback": "Published fallback answer.", "suffix": "",
            "state": {"_v": 2}, "language": "en"},
        created_at=datetime.now(UTC) - timedelta(seconds=120))
    db.add(visitor)
    db.commit()
    ids = (session.id, visitor.id)
    db.close()
    yield maker, ids
    cleanup = maker()
    cleanup.execute(text("DELETE FROM agent_sessions WHERE id = :id"),
                    {"id": ids[0]})
    cleanup.commit()
    cleanup.close()
    engine.dispose()


def _recover(maker, visitor_id, outcome, key="result"):
    db = maker()
    try:
        outcome[key] = agent_conversation._terminalize_processing(
            db, visitor_id, "Published fallback answer.", "en")
    except Exception as exc:  # noqa: BLE001 - asserted by caller
        outcome[key] = exc
    finally:
        db.close()


def _transition_wins(maker, ids, mode, role, content):
    """Hold the session-row lock in an uncommitted transition (the
    exact UPDATE _set_mode performs), start recovery so it blocks on
    FOR UPDATE, then commit the transition first."""
    session_id, visitor_id = ids
    transition = maker()
    transition.execute(
        update(AgentSession)
        .where(AgentSession.id == session_id,
               AgentSession.state_version == 5,
               AgentSession.mode == "agent")
        .values(mode=mode, state_version=6, state={"_v": 6}))
    transition.add(AgentMessage(session_id=session_id, role=role,
                                content=content))
    transition.flush()  # row lock held, not yet committed

    outcome = {}
    thread = threading.Thread(
        target=_recover, args=(maker, visitor_id, outcome), name="recovery")
    thread.start()
    thread.join(timeout=1.0)
    assert thread.is_alive(), "recovery finished before transition committed"
    assert outcome == {}
    transition.commit()
    transition.close()
    thread.join(timeout=10)
    assert not thread.is_alive()
    return outcome["result"]


def _assert_terminal_no_reply(maker, ids, mode, result):
    session_id, visitor_id = ids
    assert not isinstance(result, Exception), result
    assert result["reply"] is None
    assert result["superseded"] is True
    assert result["mode"] == mode
    check = maker()
    row = check.get(AgentSession, session_id)
    assert (row.mode, row.state_version) == (mode, 6)  # recovery bumped nothing
    assert check.query(AgentMessage).filter(
        AgentMessage.session_id == session_id,
        AgentMessage.role == "agent").count() == 0
    payload = check.get(AgentMessage, visitor_id).response_payload
    assert payload.get("status") != "processing"
    assert payload["reply"] is None and payload["superseded"] is True
    assert check.query(AgentLead).filter(
        AgentLead.session_id == session_id).count() == 0
    check.close()
    # Repeated retry returns the same stable terminal result.
    retry = {}
    _recover(maker, visitor_id, retry)
    assert retry["result"]["duplicate"] is True
    assert retry["result"]["reply"] is None
    assert retry["result"]["mode"] == mode


def test_pg_close_wins_no_stale_reply(pg):
    maker, ids = pg
    result = _transition_wins(
        maker, ids, "closed", "owner",
        "This conversation is closed. Thanks for reaching out; "
        "you can start a new one any time.")
    _assert_terminal_no_reply(maker, ids, "closed", result)
    check = maker()
    contents = [m.content for m in check.query(AgentMessage).filter(
        AgentMessage.session_id == ids[0]).order_by(AgentMessage.id)]
    assert any("closed" in c for c in contents)  # closing message preserved
    check.close()


def test_pg_takeover_wins_no_stale_reply(pg):
    maker, ids = pg
    result = _transition_wins(maker, ids, "owner", "owner",
                              "Eban joined the conversation.")
    _assert_terminal_no_reply(maker, ids, "owner", result)
    check = maker()
    contents = [m.content for m in check.query(AgentMessage).filter(
        AgentMessage.session_id == ids[0]).order_by(AgentMessage.id)]
    assert "Eban joined the conversation." in contents
    check.close()


def test_pg_recovery_wins_transition_waits(pg, monkeypatch):
    maker, ids = pg
    session_id, visitor_id = ids
    locked = threading.Event()
    proceed = threading.Event()
    original_add = agent_conversation.add_message

    def gated_add(db, session, role, content, **kwargs):
        if threading.current_thread().name == "recovery":
            # Session-row lock is already held at this point.
            locked.set()
            assert proceed.wait(timeout=10)
        return original_add(db, session, role, content, **kwargs)

    monkeypatch.setattr(agent_conversation, "add_message", gated_add)
    outcome = {}
    recovery = threading.Thread(
        target=_recover, args=(maker, visitor_id, outcome), name="recovery")
    recovery.start()
    assert locked.wait(timeout=10)

    close_outcome = {}

    def do_close():
        db = maker()
        try:
            close_outcome["result"] = agent_admin.close(db, session_id)
        except Exception as exc:  # noqa: BLE001 - asserted below
            close_outcome["result"] = exc
        finally:
            db.close()

    closer = threading.Thread(target=do_close, name="closer")
    closer.start()
    closer.join(timeout=1.0)
    assert closer.is_alive(), "close did not wait for recovery's row lock"
    proceed.set()
    recovery.join(timeout=10)
    closer.join(timeout=10)
    assert not recovery.is_alive() and not closer.is_alive()
    assert not isinstance(outcome["result"], Exception), outcome
    assert outcome["result"]["reply"] == "Published fallback answer."
    assert not isinstance(close_outcome["result"], Exception), close_outcome

    check = maker()
    row = check.get(AgentSession, session_id)
    assert (row.mode, row.state_version) == ("closed", 6)
    messages = check.query(AgentMessage).filter(
        AgentMessage.session_id == session_id).order_by(AgentMessage.id).all()
    roles = [m.role for m in messages]
    # Serializable history: recovery reply strictly before closing msg.
    assert roles == ["visitor", "agent", "owner"]
    payload = check.get(AgentMessage, visitor_id).response_payload
    assert payload.get("status") != "processing"
    check.close()


def test_pg_two_recovery_workers_converge(pg, monkeypatch):
    """Deterministic lock-contention proof, not a Barrier race.

    Worker A is paused inside _terminalize_processing after it has
    acquired the session-row FOR UPDATE lock (intercepted at
    add_message, before commit). Worker B then recovers the same
    message on its own connection, and a third monitoring connection
    must observe PostgreSQL itself reporting B blocked by A
    (pg_blocking_pids) before A is released. A Barrier alone could
    pass if A finished before B ever reached the lock.
    """
    maker, ids = pg
    session_id, visitor_id = ids

    baseline = maker()
    engine = baseline.get_bind()
    outbox_before = baseline.query(NotificationOutbox).count()
    baseline.close()

    a_locked = threading.Event()
    release_a = threading.Event()
    b_started = threading.Event()
    pids = {}
    outcomes = {}
    original_add = agent_conversation.add_message

    def gated_add(db, session, role, content, **kwargs):
        if threading.current_thread().name == "recovery-a":
            # Session-row FOR UPDATE lock already held, tx uncommitted.
            pids["a"] = db.execute(
                text("SELECT pg_backend_pid()")).scalar_one()
            a_locked.set()
            if not release_a.wait(timeout=15):
                raise AssertionError("worker A was never released")
        return original_add(db, session, role, content, **kwargs)

    monkeypatch.setattr(agent_conversation, "add_message", gated_add)

    def worker_b():
        # Pin B to one physical connection so its backend PID is the
        # connection that later blocks on A's row lock (a pooled
        # session could switch connections across rollback()).
        conn = engine.connect()
        db = Session(bind=conn)
        try:
            pids["b"] = db.execute(
                text("SELECT pg_backend_pid()")).scalar_one()
            b_started.set()
            outcomes["b"] = agent_conversation._terminalize_processing(
                db, visitor_id, "Published fallback answer.", "en")
        except Exception as exc:  # noqa: BLE001 - asserted in main thread
            outcomes["b"] = exc
        finally:
            db.close()
            conn.close()

    worker_a = threading.Thread(
        target=_recover, args=(maker, visitor_id, outcomes),
        kwargs={"key": "a"}, name="recovery-a")
    thread_b = threading.Thread(target=worker_b, name="recovery-b")
    monitor = engine.connect().execution_options(
        isolation_level="AUTOCOMMIT")
    # Watchdog: if anything here ever hangs in CI, dump all thread
    # stacks to the log instead of dying silently at job timeout.
    faulthandler.dump_traceback_later(90, repeat=True)
    try:
        worker_a.start()
        assert a_locked.wait(timeout=10), "worker A never took the row lock"
        thread_b.start()
        assert b_started.wait(timeout=10), "worker B never started"
        assert pids["a"] != pids["b"]

        # Key assertion: PostgreSQL reports B waiting on a lock held
        # by A. Bounded polling; thread liveness alone proves nothing.
        deadline = time.monotonic() + 10
        observed = None
        while time.monotonic() < deadline:
            row = monitor.execute(text(
                "SELECT wait_event_type, wait_event, "
                "pg_blocking_pids(pid) AS blockers "
                "FROM pg_stat_activity WHERE pid = :pid"),
                {"pid": pids["b"]}).one_or_none()
            if row is not None and pids["a"] in (row.blockers or []):
                observed = row
                break
            time.sleep(0.05)
        assert observed is not None, (
            f"PostgreSQL never reported worker B (pid {pids.get('b')}) "
            f"blocked by worker A (pid {pids.get('a')}); "
            f"outcomes so far: {outcomes!r}")
        assert observed.wait_event_type == "Lock", observed
        assert thread_b.is_alive() and "b" not in outcomes
    finally:
        release_a.set()
        worker_a.join(timeout=15)
        if thread_b.ident is not None:
            thread_b.join(timeout=15)
        monitor.close()
        faulthandler.cancel_dump_traceback_later()

    assert not worker_a.is_alive() and not thread_b.is_alive()
    results = [outcomes.get("a"), outcomes.get("b")]
    assert all(not isinstance(r, Exception) for r in results), results
    assert {r["reply"] for r in results} == {"Published fallback answer."}
    assert len({r["reply_message_id"] for r in results}) == 1
    assert sum(1 for r in results if r.get("duplicate")) == 1
    assert outcomes["a"].get("duplicate") is not True  # A completed it
    assert outcomes["b"].get("duplicate") is True      # B got A's result

    check = maker()
    try:
        assert check.query(AgentMessage).filter(
            AgentMessage.session_id == session_id,
            AgentMessage.role == "agent").count() == 1
        payload = check.get(AgentMessage, visitor_id).response_payload
        assert payload.get("status") != "processing"
        assert payload["reply"] == "Published fallback answer."
        assert payload["reply_message_id"] == results[0]["reply_message_id"]
        assert check.query(AgentLead).filter(
            AgentLead.session_id == session_id).count() == 0
        assert check.query(NotificationOutbox).count() == outbox_before
        row = check.get(AgentSession, session_id)
        assert (row.mode, row.state_version) == ("agent", 5)
    finally:
        check.close()
