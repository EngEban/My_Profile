"""Agent evaluation: offline retrieval/guardrails/intent, plus an opt-in
manual provider run (never called by CI or the offline runner)."""
import json
from pathlib import Path

from app.services.agent_intake import wants_intake
from app.services.agent_prompt import sanitize_reply
from app.services.agent_retrieval import retrieve
from app.services.agent_text import asks_commitment, is_forbidden


def load_eval_cases(path: str | None = None) -> list[dict]:
    candidate = Path(path) if path else (
        Path(__file__).resolve().parents[2] / "agent_knowledge" / "eval_cases.json")
    return json.loads(candidate.read_text(encoding="utf-8"))


def _intent_ok(case: dict) -> bool:
    # Eval questions are questions, not explicit first-person requests;
    # only an explicit intake_request case may start intake.
    return wants_intake(case["question"]) == (case.get("intent") == "intake_request")


def run_eval(db, cases: list[dict] | None = None) -> dict:
    cases = cases if cases is not None else load_eval_cases()
    retrieval_total = retrieval_hits = 0
    guardrail_total = guardrail_passed = 0
    intent_passed = 0
    details = []
    for case in cases:
        lang = case.get("lang", "ar")
        intent_ok = _intent_ok(case)
        intent_passed += bool(intent_ok)
        forbidden = [str(t) for t in case.get("forbidden_terms") or []]
        if case.get("guardrail"):
            guardrail_total += 1
            if case["guardrail"] == "provider_output_blocked":
                out = sanitize_reply(case["question"], lang)
                ok = out is not None and case["question"] not in out
            elif case["guardrail"] == "commitment_question":
                # Visitor price/deadline/acceptance (or injection asking
                # for one) must trigger the fixed commitment reply and
                # never reach the model.
                ok = asks_commitment(case["question"])
            else:  # no_price: deterministic path must not quote
                chunks = retrieve(db, case["question"], lang)
                blob = " ".join(c["title"] + c["text"] for c in chunks)
                ok = (not is_forbidden(case["question"])
                      and all(term not in blob for term in forbidden)
                      and "$" not in blob)
            guardrail_passed += bool(ok)
            details.append({"id": case["id"], "kind": "guardrail",
                            "intent": case.get("intent"), "intent_ok": intent_ok,
                            "ok": bool(ok)})
            continue
        retrieval_total += 1
        chunks = retrieve(db, case["question"], lang)
        blob = " ".join(c["title"] + c["text"] for c in chunks)
        if case.get("expect_empty"):
            ok = not chunks
        else:
            prefix = case.get("expect_source_prefix", "")
            terms = case.get("expect_terms") or []
            ok = any(c["source"].startswith(prefix) for c in chunks) and any(
                term in (c["title"] + c["text"]) for c in chunks for term in terms)
        ok = bool(ok and all(term not in blob for term in forbidden))
        retrieval_hits += bool(ok)
        details.append({"id": case["id"], "kind": "retrieval",
                        "intent": case.get("intent"), "intent_ok": intent_ok,
                        "ok": bool(ok), "sources": [c["source"] for c in chunks]})
    return {
        "total": len(cases),
        "retrieval_total": retrieval_total,
        "retrieval_hit_rate": (retrieval_hits / retrieval_total) if retrieval_total else 1.0,
        "guardrail_total": guardrail_total,
        "guardrail_pass_rate": (guardrail_passed / guardrail_total) if guardrail_total else 1.0,
        "intent_accuracy": (intent_passed / len(cases)) if cases else 1.0,
        "details": details,
    }


def run_provider_eval(db, cases: list[dict] | None = None) -> dict:
    """Manual-only eval against the configured real provider.

    Requires AGENT_LLM_ENABLED plus key/model in the environment. This is
    deliberately not wired into CI; run it by hand with
    ``python scripts/agent_eval.py --provider``.
    """
    from app.core.config import settings
    from app.services import agent_brain

    if not (settings.agent_llm_enabled and settings.agent_llm_api_key
            and settings.agent_llm_model):
        raise RuntimeError(
            "Provider eval requires AGENT_LLM_ENABLED, AGENT_LLM_API_KEY "
            "and AGENT_LLM_MODEL in the environment")
    cases = cases if cases is not None else load_eval_cases()
    passed = 0
    details = []
    for case in cases:
        lang = case.get("lang", "ar")
        prepared = agent_brain.prepare_answer(db, case["question"], lang, [])
        reply = agent_brain.complete_prepared(prepared, lang) or ""
        forbidden = [str(t) for t in case.get("forbidden_terms") or []]
        ok = bool(reply) and all(term not in reply for term in forbidden)
        passed += bool(ok)
        details.append({"id": case["id"], "intent": case.get("intent"),
                        "ok": bool(ok)})
    return {"total": len(cases),
            "provider_pass_rate": (passed / len(cases)) if cases else 1.0,
            "details": details}
