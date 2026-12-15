from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv


BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.agent.chat_model import create_agent_model
from app.agent.evaluation import (  # noqa: E402
    EVAL_CASES_PATH,
    evaluate_agent_suite,
    load_agent_eval_cases,
)
from app.agent.models import FakeAgentModel  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run PageForge Agent evals.")
    parser.add_argument(
        "--model",
        choices=("fake", "configured"),
        default="fake",
    )
    parser.add_argument("--cases", type=Path, default=EVAL_CASES_PATH)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env", override=False)
    model = (
        FakeAgentModel()
        if args.model == "fake"
        else create_agent_model()
    )
    report = evaluate_agent_suite(
        model,
        load_agent_eval_cases(args.cases),
    )
    text = report.model_dump_json(
        indent=2,
        by_alias=True,
        exclude_none=True,
    )
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
