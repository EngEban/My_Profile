import json
from pathlib import Path

from app.main import app

ROOT = Path(__file__).resolve().parents[2]


def test_every_api_operation_declares_a_typed_success_response():
    schema = app.openapi()
    missing = []
    for path, operations in schema["paths"].items():
        if not path.startswith("/api/v1/"):
            continue
        for method, operation in operations.items():
            success = [
                response
                for status, response in operation["responses"].items()
                if status.startswith("2")
            ]
            typed = any(
                response.get("content", {})
                .get("application/json", {})
                .get("schema")
                for response in success
            )
            if not typed:
                missing.append(f"{method.upper()} {path}")
    assert missing == []


def test_frontend_uses_generated_contract_and_tanstack_query():
    package = json.loads((ROOT / "frontend/package.json").read_text())
    assert "@tanstack/react-query" in package["dependencies"]

    generated = ROOT / "frontend/src/api/generated.ts"
    assert generated.exists()
    generated_text = generated.read_text()
    for name in (
        "AdminMeResponse",
        "DashboardResponse",
        "PublicPageResponse",
        "AgentSessionResponse",
        "AgentMessageResponse",
    ):
        assert f"export interface {name}" in generated_text or f"export type {name}" in generated_text

    main = (ROOT / "frontend/src/main.tsx").read_text()
    assert "QueryClientProvider" in main

    direct_reads = []
    for path in (ROOT / "frontend/src").rglob("*.tsx"):
        if path.name == "AgentChat.tsx":
            continue
        if "api.get" in path.read_text():
            direct_reads.append(str(path.relative_to(ROOT)))
    assert direct_reads == []
