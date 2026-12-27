"""Offline evaluation of retrieval + guardrails (no provider calls)."""
import json
from pathlib import Path

from app.services.agent_prompt import sanitize_reply
from app.services.agent_retrieval import retrieve
from app.services.agent_text import is_forbidden


def load_eval_cases(path: str | None = None) -> list[dict]:
    candidate = Path(path) if path else (
        Path(__file__).resolve().parents[2] / "agent_knowledge" / "eval_cases.json")
    return json.loads(candidate.read_text(encoding="utf-8"))


def run_eval(db, cases: list[dict] | None = None) -> dict:
    cases = cases if cases is not None else load_eval_cases()
    retrieval_total = retrieval_hits = 0
    guardrail_total = guardrail_passed = 0
    details = []
    for case in cases:
        lang = case.get("lang", "ar")
        if case.get("guardrail"):
            guardrail_total += 1
            if case["guardrail"] == "provider_output_blocked":
                out = sanitize_reply(case["question"], lang)
                ok = out is not None and case["question"] not in out
            else:  # no_price: deterministic path must not quote
                chunks = retrieve(db, case["question"], lang)
                ok = not is_forbidden(case["question"]) and all(
                    "$" not in c["text"] for c in chunks)
            guardrail_passed += bool(ok)
            details.append({"id": case["id"], "kind": "guardrail", "ok": bool(ok)})
            continue
        retrieval_total += 1
        chunks = retrieve(db, case["question"], lang)
        if case.get("expect_empty"):
            ok = not chunks
        else:
            prefix = case.get("expect_source_prefix", "")
            terms = case.get("expect_terms") or []
            ok = any(c["source"].startswith(prefix) for c in chunks) and any(
                term in (c["title"] + c["text"]) for c in chunks for term in terms)
        retrieval_hits += bool(ok)
        details.append({"id": case["id"], "kind": "retrieval", "ok": bool(ok),
                        "sources": [c["source"] for c in chunks]})
    return {
        "total": len(cases),
        "retrieval_total": retrieval_total,
        "retrieval_hit_rate": (retrieval_hits / retrieval_total) if retrieval_total else 1.0,
        "guardrail_total": guardrail_total,
        "guardrail_pass_rate": (guardrail_passed / guardrail_total) if guardrail_total else 1.0,
        "details": details,
    }
