"""Run agent evaluation.

Offline (default, used by CI):  python scripts/agent_eval.py
Manual real-provider run:        python scripts/agent_eval.py --provider
The provider mode requires AGENT_LLM_ENABLED, AGENT_LLM_API_KEY and
AGENT_LLM_MODEL in the environment and is never run by CI.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.db.session import SessionLocal  # noqa: E402
from app.services.agent_eval import run_eval, run_provider_eval  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", action="store_true",
                        help="manual eval against the configured real provider")
    args = parser.parse_args()
    db = SessionLocal()
    try:
        report = run_provider_eval(db) if args.provider else run_eval(db)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        db.close()
