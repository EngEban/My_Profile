import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import engine
from app.main import app
from app.services import agent as svc

Base.metadata.create_all(bind=engine)
CASES = json.loads((Path(__file__).parent / "data" / "intent_cases.json").read_text(encoding="utf-8"))


def test_labelled_intent_precision_and_recall():
    assert len(CASES) >= 60
    assert sum(case["language"] == "ar" for case in CASES) >= len(CASES) // 2
    tp = fp = fn = 0
    failures = []
    for case in CASES:
        predicted = svc.wants_intake(case["text"])
        if predicted and case["intake"]:
            tp += 1
        elif predicted:
            fp += 1
            failures.append(case["text"])
        elif case["intake"]:
            fn += 1
            failures.append(case["text"])
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    assert precision >= 0.9, f"precision={precision:.3f} failures={failures}"
    assert recall >= 0.9, f"recall={recall:.3f} failures={failures}"


def _session(client, lang="ar"):
    response = client.post("/api/v1/public/agent/session", json={"language": lang})
    assert response.status_code == 200, response.text
    return response.json()["session_token"]


def _msg(client, token, content):
    response = client.post("/api/v1/public/agent/message",
                           json={"session_token": token, "content": content})
    assert response.status_code == 200, response.text
    return response.json()


def test_experience_question_is_answered_with_offer_then_yes_starts_intake():
    with TestClient(app) as client:
        token = _session(client, "ar")
        answer = _msg(client, token, "هل اشتغلت على مشروع RAG؟")["reply"]
        assert "اسمك" not in answer
        assert "أسجّل طلبك" in answer or "أسجل طلبك" in answer
        started = _msg(client, token, "نعم")["reply"]
        assert "اسمك" in started


def test_capability_question_does_not_start_intake_but_build_for_me_does():
    with TestClient(app) as client:
        token = _session(client, "ar")
        answer = _msg(client, token, "بتقدر تشتغل بـ React؟")["reply"]
        assert "اسمك" not in answer
        started = _msg(client, token, "بتقدر تعملي موقع؟")["reply"]
        assert "اسمك" in started
