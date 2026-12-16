from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, TypeAdapter

from app.schemas.page import ContractModel, PageDocument
from app.schemas.patch import PagePatch
from app.services.component_registry import load_example_page
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision


FAULT_CASES_PATH = (
    Path(__file__).resolve().parents[2] / "evals" / "patch_fault_cases.json"
)
STALE_REVISION = "sha256:" + "0" * 64


class PatchFaultCase(ContractModel):
    id: str
    description: str
    base_revision: Literal["current", "stale"]
    operations: list[dict[str, Any]] = Field(min_length=1)
    expected_code: str


class PatchFaultCaseResult(ContractModel):
    id: str
    description: str
    expected_code: str
    actual_codes: list[str]
    detected: bool
    latency_ms: float


class PatchFaultReport(ContractModel):
    total: int
    detected: int
    detection_rate: float
    cases: list[PatchFaultCaseResult]


def load_patch_fault_cases(
    path: Path = FAULT_CASES_PATH,
) -> list[PatchFaultCase]:
    return TypeAdapter(list[PatchFaultCase]).validate_json(
        path.read_text(encoding="utf-8")
    )


def evaluate_patch_faults(
    cases: list[PatchFaultCase] | None = None,
) -> PatchFaultReport:
    cases = cases if cases is not None else load_patch_fault_cases()
    page = PageDocument.model_validate(load_example_page())
    revision = page_revision(page)
    applier = PagePatchApplier()
    results: list[PatchFaultCaseResult] = []

    for case in cases:
        started = time.perf_counter()
        patch = PagePatch.model_validate(
            {
                "patchVersion": 1,
                "baseRevision": (
                    revision
                    if case.base_revision == "current"
                    else STALE_REVISION
                ),
                "summary": case.description,
                "operations": case.operations,
            }
        )
        result = applier.apply(page, patch)
        codes = [issue.code for issue in result.issues]
        results.append(
            PatchFaultCaseResult(
                id=case.id,
                description=case.description,
                expected_code=case.expected_code,
                actual_codes=codes,
                detected=(
                    not result.applied
                    and case.expected_code in codes
                ),
                latency_ms=round(
                    (time.perf_counter() - started) * 1000,
                    2,
                ),
            )
        )

    detected = sum(item.detected for item in results)
    return PatchFaultReport(
        total=len(results),
        detected=detected,
        detection_rate=(
            round(detected / len(results), 4) if results else 0
        ),
        cases=results,
    )
