"""Batch 3 (infra/deps/backup) regression checks.

Static checks only: dependency alignment, CI install/audit gates,
Dependabot coverage, and the backup/restore safety properties. The shell
scripts themselves are exercised manually in a sandbox, not from pytest.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def _satisfies(locked: str, specifier: str) -> bool:
    locked_tuple = _version_tuple(locked)
    for clause in specifier.split(","):
        clause = clause.strip()
        if not clause:
            continue
        match = re.fullmatch(r"(>=|<=|==|>|<)\s*([0-9][0-9A-Za-z.]*)", clause)
        assert match, f"unsupported specifier clause: {clause!r}"
        operator, bound = match.groups()
        bound_tuple = _version_tuple(bound)
        width = max(len(locked_tuple), len(bound_tuple))
        left = locked_tuple + (0,) * (width - len(locked_tuple))
        right = bound_tuple + (0,) * (width - len(bound_tuple))
        holds = {
            ">=": left >= right,
            "<=": left <= right,
            "==": left == right,
            ">": left > right,
            "<": left < right,
        }[operator]
        if not holds:
            return False
    return True


def _lock_pins() -> dict[str, str]:
    pins = {}
    for line in (BACKEND / "requirements.lock.txt").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, version = line.split("==")
        pins[name.lower().replace("_", "-")] = version
    return pins


def test_every_declared_range_is_satisfied_by_the_lock():
    pins = _lock_pins()
    for line in (BACKEND / "requirements.txt").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)(\[[^\]]+\])?\s*(.*)", line)
        assert match, f"unparseable requirement: {line!r}"
        name, _extras, specifier = match.groups()
        key = name.lower().replace("_", "-")
        assert key in pins, f"{name} is declared but missing from requirements.lock.txt"
        assert _satisfies(pins[key], specifier), (
            f"{name}{specifier} conflicts with lock pin {pins[key]}"
        )


def test_lock_pins_previously_floating_transitive_dependencies():
    pins = _lock_pins()
    # anyio (fastapi/starlette/watchfiles), h11 (uvicorn) and idna
    # (email-validator) used to resolve unpinned at install time.
    for name in ("anyio", "h11", "idna"):
        assert name in pins, f"{name} must be pinned in requirements.lock.txt"


def test_dev_requirements_build_on_the_lock_not_open_ranges():
    dev = (BACKEND / "requirements-dev.txt").read_text()
    assert "-r requirements.lock.txt" in dev
    assert "-r requirements.txt" not in dev


def test_ci_installs_locked_deps_and_audits_them():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    # backend, postgres-migrations and e2e jobs install exactly the
    # two lockfiles that pip-audit checks (prod + dev), nothing looser.
    assert workflow.count("pip install -r backend/requirements.lock.txt") == 3
    assert workflow.count(
        "pip install -r backend/requirements-dev.lock.txt -c backend/requirements.lock.txt"
    ) == 3
    assert "pip install -r backend/requirements-dev.txt" not in workflow
    assert "pip_audit -r backend/requirements.lock.txt" in workflow
    for job in ("backend:", "postgres-migrations:", "frontend:", "e2e:", "docker:", "compose:"):
        assert job in workflow, f"CI job missing: {job}"


def test_dependabot_covers_all_ecosystems():
    config = (ROOT / ".github" / "dependabot.yml").read_text()
    for ecosystem in ("pip", "npm", "github-actions", "docker"):
        assert f"package-ecosystem: {ecosystem}" in config, f"Dependabot missing {ecosystem}"
    assert "open-pull-requests-limit" in config


def test_backup_scripts_fail_loud_and_scope_retention():
    backup = (ROOT / "scripts" / "backup.sh").read_text()
    assert "nothing was backed up" in backup
    assert "-name 'portfolio-*'" in backup
    assert "-name 'uploads-*'" in backup
    # Retention must never again delete every old file in the directory.
    assert '-mtime +\"$RETENTION\" -delete' in backup
    assert 'find "$BACKUP_ROOT" -type f -mtime' not in backup
    assert ".hmac" in backup

    external = (ROOT / "scripts" / "backup-external.sh").read_text()
    assert "no recent backup artifacts" in external

    powershell = (ROOT / "scripts" / "backup.ps1").read_text()
    assert "nothing was backed up" in powershell
    assert "portfolio-*" in powershell
    assert "Get-FileHash" in powershell


def test_restore_requires_checksum_confirmation_and_safe_paths():
    restore = (ROOT / "scripts" / "restore.sh").read_text()
    assert "checksum file missing" in restore
    assert "--yes" in restore
    assert "RESTORE_YES" in restore
    assert "unsafe path in uploads archive" in restore
    assert "symlink/hardlink" in restore
    assert "docker compose stop backend" in restore
    # Decrypted plaintext is staged in a temp dir removed via trap.
    assert "mktemp -d" in restore
    assert "trap" in restore
