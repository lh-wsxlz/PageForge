from __future__ import annotations

import argparse
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.agent.fault_evaluation import (  # noqa: E402
    FAULT_CASES_PATH,
    evaluate_patch_faults,
    load_patch_fault_cases,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run deterministic PagePatch fault injection evals."
    )
    parser.add_argument("--cases", type=Path, default=FAULT_CASES_PATH)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate_patch_faults(load_patch_fault_cases(args.cases))
    text = report.model_dump_json(indent=2, by_alias=True)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
