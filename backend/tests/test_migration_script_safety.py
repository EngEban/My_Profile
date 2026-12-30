"""Safety tests for scripts/verify_populated_pg_migration.py.

The script must never drop/terminate a database it did not create
itself, must use a unique name per invocation, and PostgreSQL mode
requires the explicit ALLOW_CREATE_DROP_MIGRATION_DB=1 opt-in.
Real-PostgreSQL execution happens in the CI populated-migration
step; these tests pin the command sequence with a recording fake.
"""
import importlib.util
import re
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).resolve().parents[2]
          / "scripts" / "verify_populated_pg_migration.py")
_spec = importlib.util.spec_from_file_location("verify_populated_pg", SCRIPT)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

PG_URL = "postgresql+psycopg://postgres:pw@localhost:5432/postgres"
FIXED = "portfolio_migration_check"


class _FakeConn:
    def __init__(self, recorder, fail_on_create=False):
        self.recorder = recorder
        self.fail_on_create = fail_on_create

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, statement, params=None):
        sql = str(statement)
        self.recorder.append((sql, params))
        if self.fail_on_create and sql.startswith("CREATE DATABASE"):
            raise RuntimeError("database already exists")


class _FakeEngine:
    def __init__(self, recorder, fail_on_create=False):
        self.recorder = recorder
        self.fail_on_create = fail_on_create

    def connect(self):
        return _FakeConn(self.recorder, self.fail_on_create)

    def dispose(self):
        pass


def _install_fake(monkeypatch, recorder, fail_on_create=False):
    monkeypatch.setattr(
        mod, "create_engine",
        lambda *a, **k: _FakeEngine(recorder, fail_on_create))


def _created_name(recorder):
    creates = [s for s, _ in recorder if s.startswith("CREATE DATABASE")]
    assert len(creates) == 1
    return creates[0].split('"')[1]


def test_unique_valid_db_names():
    names = {mod.generate_db_name() for _ in range(200)}
    assert len(names) == 200
    for name in names:
        assert re.fullmatch(r"[a-z0-9_]+", name)
        assert len(name) <= 63
        assert name != FIXED


def test_preexisting_fixed_name_untouched(monkeypatch):
    monkeypatch.setenv(mod.OPT_IN_ENV, "1")
    recorder = []
    _install_fake(monkeypatch, recorder)
    seen = {}
    mod.run_postgres(PG_URL, check_fn=lambda url: seen.setdefault("url", url))
    created = _created_name(recorder)
    assert created != FIXED
    assert seen["url"].endswith(f"/{created}")
    for sql, params in recorder:
        assert f'"{FIXED}"' not in sql
        assert not params or params.get("db") != FIXED
    drops = [s for s, _ in recorder if s.startswith("DROP DATABASE")]
    assert drops == [f'DROP DATABASE "{created}"']  # own DB cleaned up


def test_creation_failure_no_cleanup(monkeypatch):
    monkeypatch.setenv(mod.OPT_IN_ENV, "1")
    recorder = []
    _install_fake(monkeypatch, recorder, fail_on_create=True)
    with pytest.raises(RuntimeError, match="already exists"):
        mod.run_postgres(PG_URL, check_fn=lambda url: None)
    assert not any(s.startswith("DROP DATABASE") for s, _ in recorder)
    assert not any("pg_terminate_backend" in s for s, _ in recorder)


def test_migration_failure_cleans_own_db_and_reraises(monkeypatch):
    monkeypatch.setenv(mod.OPT_IN_ENV, "1")
    recorder = []
    _install_fake(monkeypatch, recorder)

    def boom(url):
        raise AssertionError("backfill mismatch")

    with pytest.raises(AssertionError, match="backfill mismatch"):
        mod.run_postgres(PG_URL, check_fn=boom)
    created = _created_name(recorder)
    drops = [s for s, _ in recorder if s.startswith("DROP DATABASE")]
    assert drops == [f'DROP DATABASE "{created}"']
    terminates = [p for s, p in recorder if "pg_terminate_backend" in s]
    assert terminates == [{"db": created}]


def test_opt_in_enforced_before_any_db_command(monkeypatch):
    monkeypatch.delenv(mod.OPT_IN_ENV, raising=False)
    recorder = []
    _install_fake(monkeypatch, recorder)
    with pytest.raises(PermissionError):
        mod.run_postgres(PG_URL, check_fn=lambda url: None)
    assert recorder == []
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    assert mod.main() == 2
    assert recorder == []


def test_sqlite_smoke_mode_still_works(monkeypatch):
    monkeypatch.delenv(mod.OPT_IN_ENV, raising=False)
    monkeypatch.setenv("DATABASE_URL", "sqlite:////tmp/ignored.db")
    assert mod.main() == 0
