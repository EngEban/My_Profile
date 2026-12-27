from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PASTE_WORKFLOW = ROOT / "docs" / "ci-workflow-paste.yml"


def test_paste_ready_workflow_runs_all_quality_gates():
    assert PASTE_WORKFLOW.exists(), "paste-ready CI workflow is missing"
    workflow = PASTE_WORKFLOW.read_text()
    for gate in (
        "--cov=app",
        "--cov-fail-under=",
        "scripts/agent_eval.py",
        "scripts/generate_api_contract.py --check",
        "npm run test:a11y",
        "npm run test:e2e",
        "postgres:16",
        "docker build",
    ):
        assert gate in workflow, f"CI gate missing: {gate}"


def test_backend_dev_requirements_include_coverage():
    requirements = (ROOT / "backend" / "requirements-dev.txt").read_text()
    assert "pytest-cov" in requirements
