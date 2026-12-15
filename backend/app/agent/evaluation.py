from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from pydantic import Field, TypeAdapter

from app.agent.graph import AgentRunService
from app.agent.models import AgentModel
from app.schemas.agent import AgentRequest, AgentRunResult, AgentRunStatus
from app.schemas.page import ComponentNode, ContractModel, PageDocument
from app.services.component_registry import load_example_page
from app.services.page_patch import PagePatchApplier


EVAL_CASES_PATH = (
    Path(__file__).resolve().parents[2] / "evals" / "agent_cases.json"
)


class AgentEvalExpectation(ContractModel):
    status: AgentRunStatus | None = None
    page_name: str | None = None
    added_components: list[str] = Field(default_factory=list)
    min_added_nodes: int = 0
    max_added_nodes: int | None = None
    removed_node_ids: list[str] = Field(default_factory=list)
    moved_node_ids: list[str] = Field(default_factory=list)
    changed_node_fields: dict[str, list[str]] = Field(default_factory=dict)
    expected_props: dict[str, dict[str, Any]] = Field(default_factory=dict)
    required_preset_ids: list[str] = Field(default_factory=list)
    unchanged_node_ids: list[str] = Field(default_factory=list)
    required_bindings_changed: list[str] = Field(default_factory=list)
    required_events_changed: list[str] = Field(default_factory=list)
    state_changed: bool | None = None
    max_operations: int | None = None
    max_repair_attempts: int | None = None


class AgentEvalCase(ContractModel):
    id: str
    category: str
    instruction: str
    selected_node_id: str | None = None
    expect: AgentEvalExpectation


class AgentEvalCaseResult(ContractModel):
    id: str
    category: str
    passed: bool
    status: AgentRunStatus
    checks: dict[str, bool]
    failed_checks: list[str]
    latency_ms: float
    repair_attempts: int
    protected_nodes_checked: int
    protected_nodes_changed: int
    error: str | None = None


class AgentEvalReport(ContractModel):
    model: str
    total: int
    passed: int
    pass_rate: float
    patch_schema_rate: float
    patch_apply_rate: float
    protected_nodes_checked: int
    protected_nodes_changed: int
    unrelated_change_rate: float
    average_repair_attempts: float
    p50_latency_ms: float
    p95_latency_ms: float
    cases: list[AgentEvalCaseResult]


def load_agent_eval_cases(
    path: Path = EVAL_CASES_PATH,
) -> list[AgentEvalCase]:
    adapter = TypeAdapter(list[AgentEvalCase])
    return adapter.validate_json(path.read_text(encoding="utf-8"))


def evaluate_agent_suite(
    model: AgentModel,
    cases: list[AgentEvalCase] | None = None,
) -> AgentEvalReport:
    cases = cases if cases is not None else load_agent_eval_cases()
    service = AgentRunService(model)
    applier = PagePatchApplier()
    fixture = PageDocument.model_validate(load_example_page())
    results: list[AgentEvalCaseResult] = []
    success_cases = 0
    valid_patches = 0
    applied_patches = 0

    for case in cases:
        page = fixture.model_copy(deep=True)
        started = time.perf_counter()
        result = service.run(
            AgentRequest(
                page=page,
                instruction=case.instruction,
                selected_node_id=case.selected_node_id,
            )
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        case_result = _evaluate_case(
            case,
            page,
            result,
            applier,
            latency_ms,
        )
        results.append(case_result)

        if case.expect.status == AgentRunStatus.AWAITING_CONFIRMATION:
            success_cases += 1
            valid_patches += int(
                case_result.checks.get("patch_present", False)
            )
            applied_patches += int(
                case_result.checks.get("patch_applies", False)
            )

    total = len(results)
    passed = sum(item.passed for item in results)
    protected_checked = sum(
        item.protected_nodes_checked for item in results
    )
    protected_changed = sum(
        item.protected_nodes_changed for item in results
    )
    latencies = [item.latency_ms for item in results]
    repairs = [item.repair_attempts for item in results]
    return AgentEvalReport(
        model=model.name,
        total=total,
        passed=passed,
        pass_rate=_rate(passed, total),
        patch_schema_rate=_rate(valid_patches, success_cases),
        patch_apply_rate=_rate(applied_patches, success_cases),
        protected_nodes_checked=protected_checked,
        protected_nodes_changed=protected_changed,
        unrelated_change_rate=_rate(
            protected_changed,
            protected_checked,
        ),
        average_repair_attempts=(
            round(sum(repairs) / total, 3) if total else 0
        ),
        p50_latency_ms=_percentile(latencies, 0.5),
        p95_latency_ms=_percentile(latencies, 0.95),
        cases=results,
    )


def _evaluate_case(
    case: AgentEvalCase,
    page: PageDocument,
    result: AgentRunResult,
    applier: PagePatchApplier,
    latency_ms: float,
) -> AgentEvalCaseResult:
    expect = case.expect
    checks: dict[str, bool] = {}
    expected_status = expect.status
    if expected_status is not None:
        checks["status"] = result.status == expected_status

    applied = (
        applier.apply(page, result.patch)
        if result.patch is not None
        else None
    )
    candidate = applied.page if applied and applied.applied else None
    diff = applied.diff if applied and applied.applied else None

    if expected_status == AgentRunStatus.AWAITING_CONFIRMATION:
        checks["patch_present"] = result.patch is not None
        checks["patch_applies"] = candidate is not None
        if candidate is not None and diff is not None:
            _check_mutations(case, page, candidate, result, diff, checks)
        else:
            _fail_mutation_checks(case, checks)
    elif expect.page_name is not None:
        checks["page_name"] = (
            candidate is not None and candidate.name == expect.page_name
        )

    if expect.max_repair_attempts is not None:
        checks["max_repair_attempts"] = (
            result.repair_attempts <= expect.max_repair_attempts
        )

    protected_changed = 0
    if candidate is not None and expect.unchanged_node_ids:
        before_nodes = _nodes_by_id(page.root)
        after_nodes = _nodes_by_id(candidate.root)
        for node_id in expect.unchanged_node_ids:
            before = before_nodes.get(node_id)
            after = after_nodes.get(node_id)
            changed = before is None or after is None or (
                _own_fields(before) != _own_fields(after)
            )
            protected_changed += int(changed)
        checks["protected_nodes_unchanged"] = protected_changed == 0
    elif result.status == AgentRunStatus.FAILED:
        protected_changed = 0

    failed_checks = [
        name for name, passed in checks.items() if not passed
    ]
    return AgentEvalCaseResult(
        id=case.id,
        category=case.category,
        passed=bool(checks) and not failed_checks,
        status=result.status,
        checks=checks,
        failed_checks=failed_checks,
        latency_ms=latency_ms,
        repair_attempts=result.repair_attempts,
        protected_nodes_checked=len(expect.unchanged_node_ids),
        protected_nodes_changed=protected_changed,
        error=result.error,
    )


def _check_mutations(
    case: AgentEvalCase,
    page: PageDocument,
    candidate: PageDocument,
    result: AgentRunResult,
    diff: Any,
    checks: dict[str, bool],
) -> None:
    expect = case.expect
    if expect.page_name is not None:
        checks["page_name"] = candidate.name == expect.page_name
    if expect.added_components:
        added = {item.component_id for item in diff.added_nodes}
        checks["added_components"] = set(expect.added_components) <= added
    if expect.min_added_nodes:
        checks["min_added_nodes"] = (
            len(diff.added_nodes) >= expect.min_added_nodes
        )
    if expect.max_added_nodes is not None:
        checks["max_added_nodes"] = (
            len(diff.added_nodes) <= expect.max_added_nodes
        )
    if expect.removed_node_ids:
        removed = {item.id for item in diff.removed_nodes}
        checks["removed_node_ids"] = set(expect.removed_node_ids) <= removed
    if expect.moved_node_ids:
        moved = {item.id for item in diff.moved_nodes}
        checks["moved_node_ids"] = set(expect.moved_node_ids) <= moved
    if expect.changed_node_fields:
        changed = {
            item.id: set(item.fields) for item in diff.changed_nodes
        }
        checks["changed_node_fields"] = all(
            set(fields) <= changed.get(node_id, set())
            for node_id, fields in expect.changed_node_fields.items()
        )
    if expect.expected_props:
        nodes = _nodes_by_id(candidate.root)
        checks["expected_props"] = all(
            node_id in nodes
            and all(
                nodes[node_id].props.get(key) == value
                for key, value in values.items()
            )
            for node_id, values in expect.expected_props.items()
        )
    if expect.required_preset_ids:
        added_ids = {item.id for item in diff.added_nodes}
        presets = {
            node.preset_id
            for node in _nodes_by_id(candidate.root).values()
            if node.id in added_ids and node.preset_id
        }
        checks["required_preset_ids"] = (
            set(expect.required_preset_ids) <= presets
        )
    if expect.required_bindings_changed:
        checks["required_bindings_changed"] = (
            set(expect.required_bindings_changed)
            <= set(diff.bindings_changed)
        )
    if expect.required_events_changed:
        checks["required_events_changed"] = (
            set(expect.required_events_changed)
            <= set(diff.events_changed)
        )
    if expect.state_changed is not None:
        checks["state_changed"] = diff.state_changed == expect.state_changed
    if expect.max_operations is not None:
        checks["max_operations"] = (
            result.patch is not None
            and len(result.patch.operations) <= expect.max_operations
        )

    if expect.unchanged_node_ids:
        before_nodes = _nodes_by_id(page.root)
        after_nodes = _nodes_by_id(candidate.root)
        for node_id in expect.unchanged_node_ids:
            before = before_nodes.get(node_id)
            after = after_nodes.get(node_id)
            if before is not None and after is not None:
                checks[f"unchanged:{node_id}"] = (
                    _own_fields(before) == _own_fields(after)
                )


def _fail_mutation_checks(
    case: AgentEvalCase,
    checks: dict[str, bool],
) -> None:
    expect = case.expect
    optional_checks = {
        "page_name": expect.page_name is not None,
        "added_components": bool(expect.added_components),
        "min_added_nodes": expect.min_added_nodes > 0,
        "max_added_nodes": expect.max_added_nodes is not None,
        "removed_node_ids": bool(expect.removed_node_ids),
        "moved_node_ids": bool(expect.moved_node_ids),
        "changed_node_fields": bool(expect.changed_node_fields),
        "expected_props": bool(expect.expected_props),
        "required_preset_ids": bool(expect.required_preset_ids),
        "required_bindings_changed": bool(
            expect.required_bindings_changed
        ),
        "required_events_changed": bool(
            expect.required_events_changed
        ),
        "state_changed": expect.state_changed is not None,
        "max_operations": expect.max_operations is not None,
    }
    for name, required in optional_checks.items():
        if required:
            checks[name] = False
    for node_id in expect.unchanged_node_ids:
        checks[f"unchanged:{node_id}"] = False
    if expect.unchanged_node_ids:
        checks["protected_nodes_unchanged"] = False


def _nodes_by_id(root: ComponentNode) -> dict[str, ComponentNode]:
    result = {root.id: root}
    for child in root.children:
        result.update(_nodes_by_id(child))
    return result


def _own_fields(node: ComponentNode) -> dict[str, Any]:
    return node.model_dump(
        mode="json",
        by_alias=True,
        exclude={"children"},
    )


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0
    ordered = sorted(values)
    index = round((len(ordered) - 1) * percentile)
    return round(ordered[index], 2)
