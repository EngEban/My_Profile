#!/usr/bin/env python3
"""Populated-database migration verification (CI PostgreSQL job).

Proves the real Alembic chain backfills legacy agent-session versions
on a populated database, not only an empty one:

  upgrade 0012 -> insert legacy sessions with JSON state["_v"]
  -> upgrade head -> verify state_version backfill + "_v" preserved
  -> real CAS conditional update -> downgrade 0013 -> verify versions
  preserved -> upgrade head -> verify again.

Runs against a dedicated database derived from DATABASE_URL, so the
suite's own test database is never touched. A SQLite DATABASE_URL
runs the same script logic against a temp file for local
smoke-testing; the authoritative run is PostgreSQL in CI.

Safety: PostgreSQL mode creates and drops a database, so it refuses
to run without the explicit opt-in ALLOW_CREATE_DROP_MIGRATION_DB=1
(set only by the dedicated CI step). Every invocation generates a
unique database name (portfolio_migration_check_<random hex>) and
only ever terminates/drops the exact database it created itself; a
pre-existing database is never touched, and a failed creation
triggers no cleanup against an unowned database.
"""
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from sqlalchemy import create_engine, text

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
OPT_IN_ENV = "ALLOW_CREATE_DROP_MIGRATION_DB"
STATES = [{"_v": 12, "intake": {"name": "A"}}, {"_v": 0},
          {"intake_field": "name"}, {"_v": None}, {"_v": "bad"},
          {"_v": "7"}]
EXPECTED = [12, 0, 0, 0, 0, 7]


def alembic(url: str, *args: str) -> None:
    env = {**os.environ, "DATABASE_URL": url, "ENVIRONMENT": "test",
           "SECRET_KEY": os.environ.get(
               "SECRET_KEY",
               "ci-only-secret-key-not-used-for-deployment-123456789"),
           "COOKIE_SECURE": "false"}
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND,
                   env=env, check=True)


def versions(url: str):
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT state, state_version FROM agent_sessions"
                " ORDER BY id")).fetchall()
        return [(json.loads(r[0]) if isinstance(r[0], str) else r[0], r[1])
                for r in rows]
    finally:
        engine.dispose()


def check(url: str) -> None:
    alembic(url, "upgrade", "0012_agent_control")
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            for i, state in enumerate(STATES):
                conn.execute(text(
                    "INSERT INTO agent_sessions (token_hash, language, mode,"
                    " state, ip_hash, owner_last_read_message_id,"
                    " owner_ack_sent, created_at, updated_at) VALUES"
                    " (:h, 'en', 'agent', CAST(:state AS JSON), '', 0,"
                    " false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    if url.startswith("postgresql") else
                    "INSERT INTO agent_sessions (token_hash, language, mode,"
                    " state, ip_hash, owner_last_read_message_id,"
                    " owner_ack_sent, created_at, updated_at) VALUES"
                    " (:h, 'en', 'agent', :state, '', 0, 0,"
                    " CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"),
                    {"h": f"populated-check-{i}", "state": json.dumps(state)})
    finally:
        engine.dispose()

    alembic(url, "upgrade", "head")
    rows = versions(url)
    assert [r[1] for r in rows] == EXPECTED, rows
    assert rows[0][0]["_v"] == 12, rows  # legacy JSON preserved

    # Real CAS update against an upgraded legacy session.
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            state_sql = ("CAST(:state AS JSON)" if url.startswith("postgresql")
                         else ":state")
            result = conn.execute(text(
                "UPDATE agent_sessions SET state_version = 13,"
                f" state = {state_sql}"
                " WHERE id = (SELECT MIN(id) FROM agent_sessions)"
                " AND state_version = 12 AND mode = 'agent'"),
                {"state": json.dumps({"_v": 13})})
            assert result.rowcount == 1, "CAS update did not apply"
    finally:
        engine.dispose()

    alembic(url, "downgrade", "0013_external_review_fixes")
    rows = versions(url)
    assert [r[1] for r in rows] == [13, 0, 0, 0, 0, 7], rows
    assert rows[0][0]["_v"] == 13, rows

    alembic(url, "upgrade", "head")
    rows = versions(url)
    assert [r[1] for r in rows] == [13, 0, 0, 0, 0, 7], rows
    print("populated migration check: PASS")


def generate_db_name() -> str:
    """Unique, identifier-safe database name for one invocation.

    Lowercase letters/digits/underscore only, well within
    PostgreSQL's 63-byte identifier limit, from a CSPRNG so a
    collision with a pre-existing database is not a practical
    concern — and if creation still fails, nothing is dropped.
    """
    return f"portfolio_migration_check_{secrets.token_hex(8)}"


def _terminate_and_drop(admin, db_name: str) -> None:
    with admin.connect() as conn:
        conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
            " WHERE datname = :db AND pid <> pg_backend_pid()"),
            {"db": db_name})
        conn.execute(text(f'DROP DATABASE "{db_name}"'))


def run_postgres(base_url: str, check_fn=None) -> None:
    """Create a unique database, verify migrations, drop only it."""
    if os.environ.get(OPT_IN_ENV) != "1":
        raise PermissionError(
            f"PostgreSQL mode creates/drops a database; set {OPT_IN_ENV}=1 "
            "explicitly to opt in (CI does this in its dedicated step)")
    check_fn = check_fn or check
    db_name = generate_db_name()
    parsed = urlparse(base_url)
    dedicated = urlunparse(parsed._replace(path=f"/{db_name}"))
    admin = create_engine(base_url, isolation_level="AUTOCOMMIT")
    created = False
    primary: BaseException | None = None
    try:
        with admin.connect() as conn:
            # No IF EXISTS / pre-drop: if this name somehow exists,
            # creation fails and the existing database is untouched.
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
        created = True
        check_fn(dedicated)
    except BaseException as exc:  # noqa: BLE001 - re-raised after cleanup
        primary = exc
    finally:
        if created:
            try:
                _terminate_and_drop(admin, db_name)
            except Exception as cleanup_exc:
                print(f"cleanup of {db_name} failed: {cleanup_exc}",
                      file=sys.stderr)
                if primary is None:
                    admin.dispose()
                    raise
                # Preserve the original failure; cleanup error is
                # reported above and chained as its context.
                primary.__context__ = cleanup_exc
        admin.dispose()
    if primary is not None:
        raise primary


def main() -> int:
    base_url = os.environ.get("DATABASE_URL", "")
    if base_url.startswith("postgresql"):
        if os.environ.get(OPT_IN_ENV) != "1":
            print(f"refusing PostgreSQL mode without {OPT_IN_ENV}=1",
                  file=sys.stderr)
            return 2
        run_postgres(base_url)
        return 0
    if base_url.startswith("sqlite"):
        with tempfile.TemporaryDirectory() as tmp:
            check(f"sqlite:///{tmp}/populated.db")
        return 0
    print("DATABASE_URL must be postgresql (CI) or sqlite (local smoke)",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
