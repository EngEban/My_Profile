"""Architecture regression tests for the Task 9 agent refactor.

The public behaviour is covered by the conversation/intake/guardrail suites;
these tests pin the module boundaries introduced by the refactor and the
backwards-compatible facades existing callers and tests rely on.
"""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def _function_lengths(path: Path) -> dict[str, int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name: (node.end_lineno or node.lineno) - node.lineno + 1
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def test_agent_modules_have_single_responsibilities():
    from app.services import (
        agent_admin,
        agent_conversation,
        agent_intake,
        agent_knowledge,
        agent_persona,
        agent_prompt,
        agent_retrieval,
        agent_text,
    )

    assert agent_text.normalize_text("نعم.") == "نعم"
    assert agent_intake.next_intake_field({}) == "name"
    assert callable(agent_knowledge.knowledge_answer)
    assert callable(agent_persona.load_persona)
    assert callable(agent_retrieval.retrieve)
    assert callable(agent_prompt.build_system_prompt)
    assert callable(agent_conversation.send_message)
    assert callable(agent_admin.list_leads)


def test_legacy_facades_reexport_the_same_callables():
    from app.services import agent as svc
    from app.services import (
        agent_brain,
        agent_intake,
        agent_knowledge,
        agent_persona,
        agent_prompt,
        agent_retrieval,
        agent_text,
    )

    assert svc.normalize_text is agent_text.normalize_text
    assert svc.classify is agent_intake.classify
    assert svc.knowledge_answer is agent_knowledge.knowledge_answer
    assert agent_brain.load_persona is agent_persona.load_persona
    assert agent_brain.retrieve is agent_retrieval.retrieve
    assert agent_brain.build_system_prompt is agent_prompt.build_system_prompt
    assert agent_brain.sanitize_reply is agent_prompt.sanitize_reply


def test_api_routes_are_thin_and_conversation_is_decomposed():
    api_lengths = _function_lengths(APP / "api" / "agent.py")
    assert api_lengths
    assert max(api_lengths.values()) <= 20

    conversation_lengths = _function_lengths(APP / "services" / "agent_conversation.py")
    assert conversation_lengths["send_message"] <= 90
    assert {"_handle_owner_mode", "_handle_confirmation", "_handle_intake_field",
            "_handle_new_intake", "_prepare_general_answer"} <= set(conversation_lengths)
