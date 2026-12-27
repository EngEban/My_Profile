"""Run offline agent retrieval/guardrail evaluation: python scripts/agent_eval.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.db.session import SessionLocal  # noqa: E402
from app.services.agent_eval import run_eval  # noqa: E402

if __name__ == "__main__":
    db = SessionLocal()
    try:
        print(json.dumps(run_eval(db), ensure_ascii=False, indent=2))
    finally:
        db.close()
