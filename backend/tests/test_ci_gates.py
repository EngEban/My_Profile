from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
PASTE_WORKFLOW = ROOT / "docs" / "ci-workflow-paste.yml"


def test_real_workflow_runs_all_quality_gates():
    assert WORKFLOW.exists(), "CI workflow is missing"
    assert not PASTE_WORKFLOW.exists(), "paste copy must be deleted; the real workflow is the gate"
    workflow = WORKFLOW.read_text()
    for gate in (
        "--cov=app",
        "--cov-fail-under=",
        "scripts/agent_eval.py",
        "scripts/generate_api_contract.py --check",
        "npm run test:a11y",
        "npm run test:e2e",
        "postgres:16",
        "docker build",
        # Task 19 gates
        "ruff check",
        "mypy",
        "docker compose up",
        "microphone=(self)",
        "/feed.xml",
        "/sitemap.xml",
        "scripts/prerender-postdeploy.sh",
        "X-Forwarded-For",
    ):
        assert gate in workflow, f"CI gate missing: {gate}"


def test_postgres_job_runs_full_suite_not_only_health():
    workflow = WORKFLOW.read_text()
    postgres_job = workflow.split("postgres-migrations:", 1)[1].split("\n  frontend:", 1)[0]
    assert "python -m pytest" in postgres_job
    assert "tests/test_health.py" not in postgres_job, "PostgreSQL job must run the full suite"
    # Populated migration script needs its explicit create/drop opt-in,
    # and the PG row-lock concurrency tests must run (never skip).
    assert 'ALLOW_CREATE_DROP_MIGRATION_DB: "1"' in postgres_job
    assert "PG_CONCURRENCY_REQUIRED" in postgres_job
    assert "tests/test_pg_stale_recovery_concurrency.py" in postgres_job


def test_backend_dev_requirements_include_quality_tools():
    requirements = (ROOT / "backend" / "requirements-dev.txt").read_text()
    for tool in ("pytest-cov", "ruff", "mypy"):
        assert tool in requirements, f"{tool} missing from requirements-dev.txt"
    assert (ROOT / "backend" / "pyproject.toml").exists(), "ruff/mypy config must be committed"
