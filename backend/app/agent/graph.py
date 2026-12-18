from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Iterator
from inspect import signature
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agent.models import (
    AgentCancelledError,
    AgentInterruptedError,
    AgentModel,
    AgentModelError,
    AgentTimeoutError,
    ControlCheck,
)
from app.agent.audit import AuditSink, capture_audit, emit_audit_event
from app.agent.runtime import runtime_timeout_guard
from app.agent.usage import (
    ModelUsageCapture,
    capture_model_usage,
    model_call_scope,
    summarize_model_usage,
)
from app.schemas.agent import (
    AgentAssetSummary,
    AgentChangeRisk,
    AgentContext,
    AgentMemorySummary,
    AgentModelCall,
    AgentPageNodeSummary,
    AgentPlan,
    AgentRequest,
    AgentReviewDecision,
    AgentRunCheckpoint,
    AgentRunResult,
    AgentRunStatus,
    AgentTaskExecution,
    AgentTaskProgress,
    AgentTaskReview,
    AgentTaskSpec,
    AgentTraceStep,
)
from app.schemas.changeset import (
    AgentChangeSet,
    AgentResourceSummary,
    ChangeSetResourceDraft,
)
from app.schemas.page import ComponentNode, PageDocument, ValidationIssue
from app.schemas.patch import PagePatch, PatchApplyResult, PatchDiff
from app.services.changeset import (
    build_overlay_catalog,
    compile_resource_drafts,
    merge_resource_drafts,
    validate_draft_usage,
)
from app.services.change_risk import assess_change_risk
from app.services.live_assets import (
    runtime_tokens,
    search_runtime_components,
    search_runtime_modules,
    search_runtime_presets,
)
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision
from app.services.page_validator import PageValidator


MAX_PLAN_TASKS = 8
MAX_REPLANS = 2
RESUMABLE_ERROR_CODES = {
    "budget_exhausted",
    "run_timeout",
    "cancelled",
}
RESUME_TARGETS = {
    "build_context",
    "retrieve_assets",
    "plan_tasks",
    "validate_execution_plan",
    "select_task",
    "execute_task",
    "deterministic_gate",
    "review_task",
    "apply_review_decision",
    "replan_tasks",
    "final_validation",
}
logger = logging.getLogger(__name__)

ControlProvider = Callable[[], list[dict[str, Any]]]


class AgentGraphState(TypedDict, total=False):
    request: AgentRequest
    run_id: str | None
    resume_from: str | None
    base_revision: str
    original_page: PageDocument
    working_page: PageDocument
    context: AgentContext
    plan: AgentPlan
    task_progress: list[AgentTaskProgress]
    current_task_id: str | None
    current_feedback: list[str]
    task_feedback: list[str]
    current_execution: AgentTaskExecution | None
    candidate_page: PageDocument | None
    gate_diff: PatchDiff | None
    current_id_mappings: dict[str, str]
    current_review: AgentReviewDecision | None
    accepted_patches: list[PagePatch]
    accepted_resources: list[ChangeSetResourceDraft]
    reviews: list[AgentTaskReview]
    id_mappings: dict[str, str]
    validation_issues: list[ValidationIssue]
    final_diff: PatchDiff | None
    change_risk: AgentChangeRisk | None
    replan_count: int
    repair_attempts: int
    total_tool_rounds: int
    next_action: str
    status: str
    error: str | None
    error_code: str | None
    trace: list[AgentTraceStep]
    state_version: int
    cancel_check: ControlCheck | None
    interrupt_check: ControlCheck | None
    control_provider: ControlProvider | None


MemoryProvider = Callable[[str], list[AgentMemorySummary]]
CheckpointHook = Callable[[AgentRunCheckpoint], None]


def _trace(
    state: AgentGraphState,
    node: str,
    status: str,
    message: str,
    *,
    agent: str | None = None,
    task_id: str | None = None,
) -> list[AgentTraceStep]:
    return [
        *state.get("trace", []),
        AgentTraceStep(
            node=node,
            status=status,
            message=message,
            agent=agent,
            task_id=task_id,
        ),
    ]


def _commit(
    state: AgentGraphState,
    *,
    node: str,
    status: str,
    message: str,
    agent: str | None = None,
    task_id: str | None = None,
    **updates: Any,
) -> AgentGraphState:
    next_status = updates.pop("state_status", None)
    result: AgentGraphState = {
        **updates,
        "trace": _trace(
            state,
            node,
            status,
            message,
            agent=agent,
            task_id=task_id,
        ),
        "state_version": state.get("state_version", 0) + 1,
    }
    if next_status is not None:
        result["status"] = next_status
    return result


def _is_cancelled(state: AgentGraphState) -> bool:
    check = state.get("cancel_check")
    return bool(check and check())


def _cancel_state(
    state: AgentGraphState,
    node: str,
) -> AgentGraphState:
    return _commit(
        state,
        node=node,
        status="error",
        message=(
            "收到暂停请求，已保留检查点并停止后续步骤；"
            "当前未提交步骤将在继续时重新执行。"
        ),
        state_status="cancelled",
        error="运行已暂停，可从检查点继续。",
        error_code="cancelled",
    )


def _next_control(
    state: AgentGraphState,
) -> dict[str, Any] | None:
    provider = state.get("control_provider")
    if provider is None:
        return None
    controls = provider()
    if not controls:
        return None
    for kind in ("cancel", "page_changed"):
        for item in controls:
            if item.get("kind") == kind:
                return item
    amendments = [
        str((item.get("payload") or {}).get("instruction") or "").strip()
        for item in controls
        if item.get("kind") == "amend_instruction"
    ]
    amendments = [item for item in amendments if item]
    if amendments:
        return {
            "id": controls[-1].get("id"),
            "kind": "amend_instruction",
            "payload": {"instruction": "\n".join(amendments)},
        }
    return None


def _page_changed_state(
    state: AgentGraphState,
    node: str,
    control: dict[str, Any],
) -> AgentGraphState:
    payload = control.get("payload") or {}
    revision = str(payload.get("revision") or "未知版本")
    error = (
        "检测到画布已被手动修改（版本 "
        f"{revision}），已停止本次运行，避免覆盖你的编辑。"
    )
    return _commit(
        state,
        node=node,
        status="error",
        message=error,
        agent="coordinator",
        state_status="cancelled",
        error=error,
        error_code="page_changed",
    )


def _amend_state(
    state: AgentGraphState,
    node: str,
    control: dict[str, Any],
) -> AgentGraphState:
    payload = control.get("payload") or {}
    appended = str(payload.get("instruction") or "").strip()
    if not appended:
        return {}
    request = state["request"].model_copy(
        update={
            "instruction": (
                f"{state['request'].instruction}\n\n"
                f"用户追加要求：{appended}"
            )
        }
    )
    context = (
        state["context"].model_copy(update={"instruction": request.instruction})
        if state.get("context")
        else None
    )
    progress = state.get("task_progress", [])
    current_task_id = state.get("current_task_id")
    if current_task_id:
        progress = _update_progress(
            progress,
            current_task_id,
            status="replanned",
        )
    review = AgentReviewDecision(
        decision="replan",
        summary=f"用户追加要求：{appended}",
        required_changes=[appended],
    )
    updates: dict[str, Any] = {
        "request": request,
        "context": context,
        "task_progress": progress,
        "current_review": review,
        "current_execution": None,
        "candidate_page": None,
        "gate_diff": None,
        "validation_issues": [],
        "current_id_mappings": {},
        "next_action": "replan",
    }
    return _commit(
        state,
        node=node,
        status="ok",
        message="收到用户追加要求，丢弃未提交候选结果并准备重规划。",
        agent="coordinator",
        state_status="running",
        error=None,
        **updates,
    )


def _handle_control(
    state: AgentGraphState,
    node: str,
) -> AgentGraphState | None:
    if _is_cancelled(state):
        return _cancel_state(state, node)
    control = _next_control(state)
    if control is None:
        return None
    kind = str(control.get("kind") or "")
    if kind == "cancel":
        return _cancel_state(state, node)
    if kind == "page_changed":
        return _page_changed_state(state, node, control)
    if kind == "amend_instruction":
        return _amend_state(state, node, control)
    return None


def _page_tree(
    node: ComponentNode,
    parent_id: str | None = None,
) -> list[AgentPageNodeSummary]:
    items = [
        AgentPageNodeSummary(
            id=node.id,
            component_id=node.component_id,
            display_name=node.display_name,
            parent_id=parent_id,
            child_count=len(node.children),
        )
    ]
    for child in node.children:
        items.extend(_page_tree(child, node.id))
    return items


def _find_task(
    plan: AgentPlan,
    task_id: str | None,
) -> AgentTaskSpec:
    for task in plan.tasks:
        if task.id == task_id:
            return task
    raise AgentModelError(f"找不到任务：{task_id}")


def _find_progress(
    progress: list[AgentTaskProgress],
    task_id: str,
) -> AgentTaskProgress:
    for item in progress:
        if item.task_id == task_id:
            return item
    raise AgentModelError(f"找不到任务进度：{task_id}")


def _update_progress(
    progress: list[AgentTaskProgress],
    task_id: str,
    **updates: Any,
) -> list[AgentTaskProgress]:
    result: list[AgentTaskProgress] = []
    for item in progress:
        if item.task_id == task_id:
            result.append(item.model_copy(update=updates))
        else:
            result.append(item)
    return result


def _progress_map(
    progress: list[AgentTaskProgress],
) -> dict[str, AgentTaskProgress]:
    return {item.task_id: item for item in progress}


def _validate_task_graph(tasks: list[AgentTaskSpec]) -> None:
    if not tasks:
        raise AgentModelError("执行计划至少需要一个任务。")
    if len(tasks) > MAX_PLAN_TASKS:
        raise AgentModelError(
            f"执行计划最多允许 {MAX_PLAN_TASKS} 个任务。"
        )
    task_ids = [task.id for task in tasks]
    if len(task_ids) != len(set(task_ids)):
        raise AgentModelError("执行计划包含重复的任务 ID。")
    known = set(task_ids)
    for task in tasks:
        missing = [
            dependency
            for dependency in task.depends_on
            if dependency not in known
        ]
        if missing:
            raise AgentModelError(
                f"任务 {task.id} 依赖不存在的任务：{', '.join(missing)}"
            )
        if task.id in task.depends_on:
            raise AgentModelError(f"任务 {task.id} 不能依赖自身。")

    visiting: set[str] = set()
    visited: set[str] = set()
    task_map = {task.id: task for task in tasks}

    def visit(task_id: str) -> None:
        if task_id in visiting:
            raise AgentModelError(
                f"执行计划存在循环依赖，涉及任务 {task_id}。"
            )
        if task_id in visited:
            return
        visiting.add(task_id)
        for dependency in task_map[task_id].depends_on:
            visit(dependency)
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in task_ids:
        visit(task_id)


def _normalize_execution_plan(
    plan: AgentPlan,
    context: AgentContext,
) -> AgentPlan:
    normalized = plan.model_copy(deep=True)
    normalized.goal = normalized.goal or context.instruction
    if not normalized.tasks:
        title = normalized.summary.strip()[:120] or "执行用户请求"
        normalized.tasks = [
            AgentTaskSpec(
                id="task-1",
                title=title,
                objective=normalized.summary,
                target_node_ids=(
                    [normalized.target_node_id]
                    if normalized.target_node_id
                    else []
                ),
                acceptance_criteria=[normalized.summary],
            )
        ]
    _attach_required_component_artifacts(normalized, context)
    _validate_task_graph(normalized.tasks)
    return normalized


_COMPONENT_BEHAVIOR_PATTERN = re.compile(
    r"(?:"
    r"(?:升级|修改|更新|修复|改造|重构|优化|扩展|替换|删除|移除|"
    r"增加|添加|新增|支持)"
    r"[^。；\n]{0,20}"
    r"(?:现有|已有|自定义)[^。；\n]{0,16}组件"
    r"|"
    r"(?:升级|修改|更新|修复|改造|重构|优化|扩展|替换|删除|移除|"
    r"增加|添加|新增|支持)"
    r"[^。；\n]{0,28}"
    r"(?:炮台|防御塔|路径|波次|波数|敌人|怪物|音效|声音|"
    r"动画|玩法|逻辑|交互|渲染|画面|视角|物理|碰撞|计分|分数|"
    r"金币|生命|技能|攻击|射程|攻速|数值|行为|功能|源码|代码)"
    r"|"
    r"(?:炮台|防御塔|路径|波次|波数|敌人|怪物|音效|声音|动画|"
    r"玩法|逻辑|交互|渲染|画面|视角|物理|碰撞|计分)"
    r"[^。；\n]{0,20}"
    r"(?:升级|修改|更新|修复|改造|重构|优化|扩展|替换|删除|"
    r"移除|增加|添加|新增|支持|更曲折|更丰富|无限|无尽)"
    r")",
    re.IGNORECASE,
)


def _custom_component_nodes(node: ComponentNode) -> list[ComponentNode]:
    nodes: list[ComponentNode] = []
    stack = [node]
    while stack:
        current = stack.pop()
        if current.component_id.startswith("custom."):
            nodes.append(current)
        stack.extend(reversed(current.children))
    return nodes


def _component_target_for_task(
    context: AgentContext,
    task: AgentTaskSpec,
    text: str,
) -> ComponentNode | None:
    nodes = _custom_component_nodes(context.page.root)
    if not nodes:
        return None

    asset_titles = {
        item.id: item.title
        for item in context.assets
        if item.kind == "component" and item.title
    }
    lowered = text.casefold()
    mentioned = [
        node
        for node in nodes
        if any(
            alias and alias.casefold() in lowered
            for alias in (
                node.component_id,
                node.display_name,
                asset_titles.get(node.component_id),
            )
        )
    ]
    if len(mentioned) == 1:
        return mentioned[0]

    target_node_ids = set(task.target_node_ids)
    targeted = [
        node for node in nodes if node.id in target_node_ids
    ]
    if len(targeted) == 1:
        return targeted[0]

    if context.selected_node_id:
        selected = next(
            (
                node
                for node in nodes
                if node.id == context.selected_node_id
            ),
            None,
        )
        if selected is not None:
            return selected
    if len(nodes) == 1:
        return nodes[0]
    return None


def _attach_required_component_artifacts(
    plan: AgentPlan,
    context: AgentContext,
) -> None:
    mutation_tasks = [
        task for task in plan.tasks if task.kind == "mutation"
    ]
    for task in plan.tasks:
        if task.kind != "mutation":
            continue
        component_declared = "component" in task.artifact_kinds
        task_text = "\n".join(
            [
                task.title,
                task.objective,
                *task.acceptance_criteria,
            ]
        )
        requires_component = component_declared or bool(
            _COMPONENT_BEHAVIOR_PATTERN.search(task_text)
        )
        if not requires_component and len(mutation_tasks) == 1:
            requires_component = bool(
                _COMPONENT_BEHAVIOR_PATTERN.search(
                    context.instruction
                )
            )
        if not requires_component:
            continue

        target = _component_target_for_task(
            context,
            task,
            "\n".join([context.instruction, task_text]),
        )
        if target is None:
            continue

        artifact_kinds = list(task.artifact_kinds)
        if "page" not in artifact_kinds:
            artifact_kinds.insert(0, "page")
        if "component" not in artifact_kinds:
            artifact_kinds.append("component")
        target_ids = list(task.target_node_ids)
        if target.id not in target_ids:
            target_ids.append(target.id)
        note = (
            f"修改对象：现有自定义组件 "
            f"{target.component_id}@{target.component_version}"
            f"（页面节点 {target.id}）。执行前读取其精确源码，"
            "并通过 component 资源草稿提交更新。"
        )
        objective = task.objective
        if target.component_id not in objective:
            combined = f"{objective.rstrip()} {note}"
            objective = (
                combined
                if len(combined) <= 1000
                else f"{note} {objective}"[:1000]
            )
        task.objective = objective
        task.target_node_ids = target_ids
        task.artifact_kinds = artifact_kinds


def _merge_progress(
    plan: AgentPlan,
    existing: list[AgentTaskProgress],
) -> list[AgentTaskProgress]:
    existing_by_id = _progress_map(existing)
    return [
        existing_by_id.get(task.id, AgentTaskProgress(task_id=task.id))
        for task in plan.tasks
    ]


def _task_review(
    task: AgentTaskSpec,
    attempt: int,
    decision: AgentReviewDecision,
) -> AgentTaskReview:
    return AgentTaskReview(
        task_id=task.id,
        attempt=attempt,
        decision=decision.decision,
        summary=decision.summary,
        required_changes=decision.required_changes,
        failed_criteria=decision.failed_criteria,
    )


def _gate_issues(
    task: AgentTaskSpec,
    execution: AgentTaskExecution,
    working_page: PageDocument,
    applier: PagePatchApplier,
    accepted_resources: list[ChangeSetResourceDraft] | None = None,
) -> tuple[
    list[ValidationIssue],
    PageDocument | None,
    PatchDiff | None,
    PatchApplyResult | None,
]:
    existing_resources = list(accepted_resources or [])
    if task.kind != "mutation":
        if execution.patch is not None or execution.resource_drafts:
            return (
                [
                    ValidationIssue(
                        code="unexpected_mutation",
                        path="patch",
                        message="只读或验证任务不能提交页面或资源修改。",
                    )
                ],
                None,
                None,
                None,
            )
        return [], working_page.model_copy(deep=True), None, None

    if execution.status == "blocked":
        return (
            [
                ValidationIssue(
                    code="task_blocked",
                    path="status",
                    message=execution.summary,
                )
            ],
            None,
            None,
            None,
        )
    if execution.patch is None:
        return (
            [
                ValidationIssue(
                    code="missing_patch",
                    path="patch",
                    message="修改任务必须提交 PagePatch。",
                )
            ],
            None,
            None,
            None,
        )

    merged_resources, merge_issues = merge_resource_drafts(
        existing_resources,
        execution.resource_drafts,
    )
    if merge_issues:
        return merge_issues, None, None, None

    declared_resources = {
        kind
        for kind in task.artifact_kinds
        if kind != "page"
    }
    submitted_resources = {
        item.kind for item in execution.resource_drafts
    }
    missing_drafts = sorted(declared_resources - submitted_resources)
    if missing_drafts:
        return (
            [
                ValidationIssue(
                    code="missing_resource_draft",
                    path="resourceDrafts",
                    message=(
                        "任务声明了资源产物但没有提交对应草稿："
                        + "、".join(missing_drafts)
                        + "。"
                    ),
                )
            ],
            None,
            None,
            None,
        )

    compiled, compile_issues = compile_resource_drafts(
        execution.resource_drafts
    )
    if compile_issues:
        return compile_issues, None, None, None
    if len(compiled) != len(execution.resource_drafts):
        return (
            [
                ValidationIssue(
                    code="resource_compilation_incomplete",
                    path="resourceDrafts",
                    message="资源草稿未能全部通过编译校验。",
                )
            ],
            None,
            None,
            None,
        )

    catalog = build_overlay_catalog(merged_resources)
    result = applier.apply(working_page, execution.patch, catalog)
    if not result.applied:
        return result.issues, None, None, result
    usage_issues = validate_draft_usage(
        result.page,
        execution.resource_drafts,
    )
    if usage_issues:
        return usage_issues, result.page, result.diff, result
    if result.diff is None or not _has_diff(result.diff):
        return (
            [
                ValidationIssue(
                    code="no_page_change",
                    path="patch",
                    message="Patch 没有产生实际页面变化。",
                )
            ],
            result.page,
            result.diff,
            result,
        )
    return [], result.page, result.diff, result


def _resource_summaries(
    drafts: list[ChangeSetResourceDraft],
) -> list[AgentResourceSummary]:
    summaries: list[AgentResourceSummary] = []
    for item in drafts:
        contract: dict[str, Any] = {}
        if item.kind == "component":
            manifest = item.manifest_for_version("0.0.0")
            contract = {
                "props": [
                    prop.model_dump(
                        mode="json",
                        by_alias=True,
                        exclude_none=True,
                    )
                    for prop in manifest.props
                ],
                "events": manifest.events,
                "acceptsChildren": manifest.accepts_children,
                "entryFile": manifest.entry_file,
            }
        elif item.kind == "script":
            contract = {
                "runtime": "export async function run(input): Promise<unknown>"
            }
        else:
            contract = {
                "method": item.method,
                "path": item.path,
                "authMode": item.auth_mode,
                "responseMode": item.response_mode,
                "timeoutMs": item.timeout_ms,
            }
        summaries.append(
            AgentResourceSummary(
                key=item.key,
                kind=item.kind,
                id=item.id,
                mode=item.mode,
                base_version=item.base_version,
                title=getattr(item, "title", item.id),
                summary=item.summary,
                reference=f"draft:{item.key}",
                contract=contract,
            )
        )
    return summaries


def _has_diff(diff: PatchDiff) -> bool:
    return any(
        [
            diff.added_nodes,
            diff.removed_nodes,
            diff.moved_nodes,
            diff.changed_nodes,
            diff.bindings_changed,
            diff.events_changed,
            diff.state_changed,
            diff.page_name_changed,
        ]
    )


def _execute_with_model(
    model: AgentModel,
    context: AgentContext,
    plan: AgentPlan,
    task: AgentTaskSpec,
    working_page: PageDocument,
    feedback: list[str],
    cancel_check: ControlCheck | None,
    interrupt_check: ControlCheck | None,
) -> AgentTaskExecution:
    executor = getattr(model, "execute_task", None)
    if callable(executor):
        parameters = signature(executor).parameters
        control_kwargs: dict[str, Any] = {}
        if "cancel_check" in parameters:
            control_kwargs["cancel_check"] = cancel_check
        if "interrupt_check" in parameters:
            control_kwargs["interrupt_check"] = interrupt_check
        result = executor(
            context,
            plan,
            task,
            working_page,
            feedback,
            **control_kwargs,
        )
        if isinstance(result, AgentTaskExecution):
            return result
        raise AgentModelError("执行模型返回了无效的任务结果。")

    legacy_plan = AgentPlan(
        intent=plan.intent,
        summary=task.objective,
        target_node_id=(
            task.target_node_ids[0]
            if task.target_node_ids
            else plan.target_node_id
        ),
        target_position=plan.target_position,
        goal=plan.goal,
        tasks=plan.tasks,
        final_acceptance_criteria=plan.final_acceptance_criteria,
    )
    patch = model.generate_patch(context, legacy_plan)
    return AgentTaskExecution(
        task_id=task.id,
        summary=f"已完成任务“{task.title}”。",
        patch=patch,
    )


def _plan_with_model(
    model: AgentModel,
    context: AgentContext,
    cancel_check: ControlCheck | None,
) -> AgentPlan:
    planner = model.plan
    if (
        cancel_check is not None
        and "cancel_check" in signature(planner).parameters
    ):
        return planner(context, cancel_check=cancel_check)
    return planner(context)


def _review_with_model(
    model: AgentModel,
    *,
    context: AgentContext,
    plan: AgentPlan,
    task: AgentTaskSpec,
    working_page: PageDocument,
    execution: AgentTaskExecution,
    candidate_page: PageDocument | None,
    diff: PatchDiff | None,
    validation_issues: list[ValidationIssue],
    attempt: int,
    feedback: list[str],
    cancel_check: ControlCheck | None,
    interrupt_check: ControlCheck | None,
) -> AgentReviewDecision:
    reviewer = getattr(model, "review_task", None)
    if callable(reviewer):
        parameters = signature(reviewer).parameters
        control_kwargs: dict[str, Any] = {}
        if "cancel_check" in parameters:
            control_kwargs["cancel_check"] = cancel_check
        if "interrupt_check" in parameters:
            control_kwargs["interrupt_check"] = interrupt_check
        result = reviewer(
            context,
            plan,
            task,
            working_page,
            execution,
            candidate_page,
            diff,
            validation_issues,
            attempt,
            feedback,
            **control_kwargs,
        )
        if isinstance(result, AgentReviewDecision):
            return result
        raise AgentModelError("审查模型返回了无效的审查结果。")
    return AgentReviewDecision(
        decision="pass",
        summary="确定性校验通过。",
    )


def resume_checkpoint_issue(
    checkpoint: AgentRunCheckpoint,
) -> str | None:
    node = checkpoint.resume_node
    if node not in RESUME_TARGETS:
        return "检查点不包含可恢复的图节点。"
    if (
        checkpoint.request is None
        or checkpoint.working_page is None
        or checkpoint.original_page is None
        or not checkpoint.base_revision
    ):
        return "检查点缺少恢复所需的请求或页面快照。"
    if node in {
        "retrieve_assets",
        "validate_execution_plan",
        "select_task",
        "plan_tasks",
        "execute_task",
        "review_task",
        "replan_tasks",
    } and checkpoint.context is None:
        return "检查点缺少恢复所需的 Agent 上下文。"
    if node in {
        "validate_execution_plan",
        "select_task",
        "execute_task",
        "deterministic_gate",
        "review_task",
        "apply_review_decision",
        "replan_tasks",
        "final_validation",
    } and checkpoint.plan is None:
        return "检查点缺少执行计划。"
    if node in {
        "execute_task",
        "deterministic_gate",
        "review_task",
        "apply_review_decision",
    } and not checkpoint.current_task_id:
        return "检查点缺少当前任务。"
    if node in {
        "deterministic_gate",
        "review_task",
        "apply_review_decision",
    } and checkpoint.current_execution is None:
        return "检查点缺少当前执行结果。"
    if node in {
        "review_task",
        "apply_review_decision",
    } and checkpoint.candidate_page is None:
        return "检查点缺少待审查的候选页面。"
    if node == "apply_review_decision" and checkpoint.current_review is None:
        return "检查点缺少审查决定。"
    return None


def _resume_node_from_state(
    state: AgentGraphState,
) -> str | None:
    trace = state.get("trace", [])
    if not trace:
        return "build_context" if state.get("request") else None
    last = trace[-1]
    if last.node == "resume_run":
        target = state.get("resume_from")
        return target if target in RESUME_TARGETS else None
    if last.status == "error":
        if (
            state.get("error_code") in RESUMABLE_ERROR_CODES
            and last.node in RESUME_TARGETS
        ):
            return last.node
        return None

    if last.node == "normalize_request":
        return "build_context"
    if last.node == "build_context":
        return "retrieve_assets"
    if last.node == "retrieve_assets":
        return "plan_tasks"
    if last.node in {"plan_tasks", "replan_tasks"}:
        return "validate_execution_plan"
    if last.node == "validate_execution_plan":
        return "select_task"
    if last.node == "select_task":
        next_action = state.get("next_action")
        if next_action == "final":
            return "final_validation"
        if next_action == "replan":
            return "replan_tasks"
        if next_action == "execute":
            return "execute_task"
        return None
    if last.node == "execute_task":
        if state.get("next_action") == "replan":
            return "replan_tasks"
        return "deterministic_gate"
    if last.node == "deterministic_gate":
        if state.get("next_action") == "replan":
            return "replan_tasks"
        return "review_task"
    if last.node == "review_task":
        if state.get("next_action") == "replan":
            return "replan_tasks"
        return "apply_review_decision"
    if last.node == "apply_review_decision":
        review = state.get("current_review")
        if review is not None and review.decision == "replan":
            return "replan_tasks"
        return "select_task"
    return None


def build_agent_graph(
    model: AgentModel,
    memory_provider: MemoryProvider | None = None,
):
    applier = PagePatchApplier()
    page_validator = PageValidator()

    def normalize_request(state: AgentGraphState) -> AgentGraphState:
        request = state["request"].model_copy(deep=True)
        request.instruction = request.instruction.strip()
        revision = page_revision(request.page)
        original = request.page.model_copy(deep=True)
        base_validation = page_validator.validate(request.page)
        if not base_validation.valid:
            codes = ", ".join(
                dict.fromkeys(issue.code for issue in base_validation.issues)
            )
            error = (
                "当前页面未通过基础校验，无法安全应用 Agent 修改"
                f"（{codes}）。"
            )
            return _commit(
                state,
                node="normalize_request",
                status="error",
                message=error,
                base_revision=revision,
                original_page=original,
                working_page=original.model_copy(deep=True),
                validation_issues=base_validation.issues,
                state_status="failed",
                error=error,
            )
        return _commit(
            state,
            node="normalize_request",
            status="ok",
            message=f"已归一化请求，页面版本为 {revision}。",
            request=request,
            base_revision=revision,
            original_page=original,
            working_page=original.model_copy(deep=True),
            task_progress=[],
            current_task_id=None,
            current_feedback=[],
            task_feedback=[],
            current_execution=None,
            candidate_page=None,
            gate_diff=None,
            current_id_mappings={},
            current_review=None,
            accepted_patches=[],
            accepted_resources=[],
            reviews=[],
            id_mappings={},
            validation_issues=[],
            final_diff=None,
            change_risk=None,
            replan_count=0,
            repair_attempts=0,
            total_tool_rounds=0,
            next_action="",
            state_status="running",
            error=None,
            error_code=None,
        )

    def build_context(state: AgentGraphState) -> AgentGraphState:
        request = state["request"]
        node_ids = {item.id for item in _page_tree(request.page.root)}
        selected_id = (
            request.selected_node_id
            if request.selected_node_id in node_ids
            else None
        )
        context = AgentContext(
            page=request.page,
            original_page=request.page,
            instruction=request.instruction,
            selected_node_id=selected_id,
            base_revision=state["base_revision"],
            page_tree=_page_tree(request.page.root),
            allow_clarification=request.allow_clarification,
            memories=(
                memory_provider(request.instruction)[:8]
                if memory_provider
                else []
            ),
        )
        return _commit(
            state,
            node="build_context",
            status="ok",
            message=f"已构建 {len(context.page_tree)} 个节点的页面上下文。",
            context=context,
        )

    def retrieve_assets(state: AgentGraphState) -> AgentGraphState:
        context = state["context"]
        components = search_runtime_components(context.instruction)
        presets = search_runtime_presets(context.instruction)
        modules = search_runtime_modules(context.instruction)
        if not presets:
            presets = search_runtime_presets("")[:12]
        if not modules:
            modules = search_runtime_modules("")[:6]

        assets_by_key = {
            f"component:{component['id']}": AgentAssetSummary(
                id=component["id"],
                kind="component",
                title=component["title"],
                description=component["description"],
                version=component.get("version"),
            )
            for component in components[:12]
        }
        assets_by_key.update(
            {
                f"preset:{preset['id']}": AgentAssetSummary(
                    id=preset["id"],
                    kind="preset",
                    title=preset["title"],
                    description=preset["description"],
                    version=preset.get("version"),
                )
                for preset in presets[:12]
            }
        )
        assets_by_key.update(
            {
                f"module:{module.id}@{module.version}": AgentAssetSummary(
                    id=module.id,
                    kind="module",
                    title=module.title,
                    description=module.description,
                    version=module.version,
                )
                for module in modules[:6]
            }
        )
        assets_by_key.update(
            {
                f"token:{token['id']}": AgentAssetSummary(
                    id=token["id"],
                    kind="token",
                    title=token["label"],
                    description=f"{token['category']} / {token['cssVariable']}",
                    version=str(token["version"]),
                )
                for token in runtime_tokens()
            }
        )
        assets = list(assets_by_key.values())
        updated_context = context.model_copy(update={"assets": assets})
        return _commit(
            state,
            node="retrieve_assets",
            status="ok",
            message=(
                f"检索到 {len(assets)} 个组件、预设、可复用模块或 Token。"
            ),
            context=updated_context,
        )

    def plan_tasks(state: AgentGraphState) -> AgentGraphState:
        if _is_cancelled(state):
            return _cancel_state(state, "plan_tasks")
        try:
            with model_call_scope(stage="plan_tasks"):
                plan = _plan_with_model(
                    model,
                    state["context"],
                    state.get("cancel_check"),
                )
        except AgentCancelledError:
            return _cancel_state(state, "plan_tasks")
        except AgentModelError as error:
            return _commit(
                state,
                node="plan_tasks",
                status="error",
                message=str(error),
                agent="planner",
                state_status="failed",
                error=str(error),
                error_code=getattr(error, "code", "model_error"),
            )
        return _commit(
            state,
            node="plan_tasks",
            status="ok",
            message=plan.summary,
            agent="planner",
            plan=plan,
        )

    def validate_execution_plan(
        state: AgentGraphState,
    ) -> AgentGraphState:
        if state.get("status") in {"failed", "cancelled"}:
            return {}
        plan = state["plan"]
        if plan.clarification and state["context"].allow_clarification:
            clarification = plan.clarification
            assumptions = "；".join(clarification.assumptions)
            detail = (
                f"默认假设：{assumptions}"
                if assumptions
                else "用户可以直接补充说明或按默认理解继续。"
            )
            return _commit(
                state,
                node="validate_execution_plan",
                status="ok",
                message=(
                    f"开始执行前需要确认一个问题：{clarification.question}"
                    f"（{detail}）"
                ),
                agent="planner",
                plan=plan.model_copy(
                    update={
                        "goal": plan.goal or state["context"].instruction
                    }
                ),
                state_status=AgentRunStatus.NEEDS_CLARIFICATION.value,
            )
        if plan.clarification:
            updates: dict[str, Any] = {"clarification": None}
            if not plan.tasks:
                updates["summary"] = (
                    plan.goal or state["context"].instruction
                )[:500]
            plan = plan.model_copy(update=updates)
        try:
            original_kinds = {
                task.id: set(task.artifact_kinds)
                for task in plan.tasks
            }
            plan = _normalize_execution_plan(
                plan,
                state["context"],
            )
            _validate_task_graph(plan.tasks)
        except AgentModelError as error:
            return _commit(
                state,
                node="validate_execution_plan",
                status="error",
                message=str(error),
                state_status="failed",
                error=str(error),
                error_code=getattr(error, "code", "model_error"),
            )
        progress = _merge_progress(
            plan,
            state.get("task_progress", []),
        )
        enriched_components = sum(
            1
            for task in plan.tasks
            if "component" in task.artifact_kinds
            and "component"
            not in original_kinds.get(task.id, set())
        )
        return _commit(
            state,
            node="validate_execution_plan",
            status="ok",
            message=(
                f"执行计划有效，共 {len(plan.tasks)} 个任务。"
                + (
                    f" 已为 {enriched_components} 个任务补齐 "
                    "component 资源声明。"
                    if enriched_components
                    else ""
                )
            ),
            plan=plan,
            task_progress=progress,
        )

    def select_task(state: AgentGraphState) -> AgentGraphState:
        control_state = _handle_control(state, "select_task")
        if control_state is not None:
            return control_state
        plan = state["plan"]
        progress = state.get("task_progress", [])
        progress_by_id = _progress_map(progress)
        skipped_ids: list[str] = []
        for task in plan.tasks:
            item = progress_by_id.get(
                task.id,
                AgentTaskProgress(task_id=task.id),
            )
            if (
                task.kind != "mutation"
                and item.status not in {"passed", "skipped"}
            ):
                progress = _update_progress(
                    progress,
                    task.id,
                    status="skipped",
                )
                progress_by_id[task.id] = _find_progress(
                    progress,
                    task.id,
                )
                skipped_ids.append(task.id)

        if all(
            progress_by_id.get(task.id, AgentTaskProgress(task_id=task.id)).status
            in {"passed", "skipped"}
            for task in plan.tasks
        ):
            skipped_suffix = (
                f"（已跳过 {len(skipped_ids)} 个由 Gate/Reviewer 覆盖的只读或验证任务）"
                if skipped_ids
                else ""
            )
            return _commit(
                state,
                node="select_task",
                status="ok",
                message=f"所有任务均已处理{skipped_suffix}，准备最终校验。",
                next_action="final",
                task_progress=progress,
            )

        selected: AgentTaskSpec | None = None
        for task in plan.tasks:
            item = progress_by_id.get(
                task.id,
                AgentTaskProgress(task_id=task.id),
            )
            if item.status not in {"pending", "revise"}:
                continue
            dependencies_passed = all(
                progress_by_id.get(
                    dependency,
                    AgentTaskProgress(task_id=dependency),
                ).status
                in {"passed", "skipped"}
                for dependency in task.depends_on
            )
            if dependencies_passed:
                selected = task
                break

        if selected is None:
            return _commit(
                state,
                node="select_task",
                status="error",
                message="没有可执行的剩余任务，任务依赖无法满足。",
                state_status="failed",
                error="任务依赖无法满足。",
                next_action="stop",
            )

        item = progress_by_id.get(
            selected.id,
            AgentTaskProgress(task_id=selected.id),
        )
        attempts = item.attempts + 1
        repair_attempts = state.get("repair_attempts", 0) + (
            1 if attempts > 1 else 0
        )
        progress = _update_progress(
            progress,
            selected.id,
            status="running",
            attempts=attempts,
        )
        feedback = list(state.get("task_feedback", []))
        return _commit(
            state,
            node="select_task",
            status="ok",
            message=(
                f"开始任务“{selected.title}”（第 {attempts} 次尝试）"
                + (
                    f"，已跳过 {len(skipped_ids)} 个非修改任务。"
                    if skipped_ids
                    else "。"
                )
            ),
            next_action="execute",
            current_task_id=selected.id,
            current_feedback=feedback,
            task_feedback=[],
            current_execution=None,
            candidate_page=None,
            gate_diff=None,
            current_id_mappings={},
            current_review=None,
            validation_issues=[],
            task_progress=progress,
            repair_attempts=repair_attempts,
        )

    def execute_task(state: AgentGraphState) -> AgentGraphState:
        control_state = _handle_control(state, "execute_task")
        if control_state is not None:
            return control_state
        task = _find_task(state["plan"], state.get("current_task_id"))
        working_page = state["working_page"]
        execution_context = state["context"].model_copy(
            update={
                "page": working_page,
                "original_page": state["original_page"],
                "base_revision": page_revision(working_page),
                "page_tree": _page_tree(working_page.root),
                "pending_resources": _resource_summaries(
                    state.get("accepted_resources", [])
                ),
            }
        )
        try:
            attempt = _find_progress(
                state.get("task_progress", []),
                task.id,
            ).attempts
            with model_call_scope(
                stage="execute_task",
                task_id=task.id,
                attempt=attempt,
            ):
                execution = _execute_with_model(
                    model,
                    execution_context,
                    state["plan"],
                    task,
                    working_page,
                    state.get("current_feedback", []),
                    state.get("cancel_check"),
                    state.get("interrupt_check"),
                )
        except AgentCancelledError:
            return _cancel_state(state, "execute_task")
        except AgentInterruptedError:
            handled = _handle_control(state, "execute_task")
            return (
                handled
                if handled is not None
                else _cancel_state(state, "execute_task")
            )
        except AgentModelError as error:
            return _commit(
                state,
                node="execute_task",
                status="error",
                message=str(error),
                agent="executor",
                task_id=task.id,
                state_status="failed",
                error=str(error),
                error_code=getattr(error, "code", "model_error"),
            )
        if execution.task_id != task.id:
            error = (
                f"Executor 返回了错误的任务 ID：{execution.task_id}，"
                f"预期 {task.id}。"
            )
            return _commit(
                state,
                node="execute_task",
                status="error",
                message=error,
                agent="executor",
                task_id=task.id,
                state_status="failed",
                error=error,
            )
        progress = _update_progress(
            state.get("task_progress", []),
            task.id,
            summaries=[
                *_find_progress(
                    state.get("task_progress", []),
                    task.id,
                ).summaries,
                execution.summary,
            ],
        )
        return _commit(
            state,
            node="execute_task",
            status="ok",
            message=execution.summary,
            agent="executor",
            task_id=task.id,
            current_execution=execution,
            task_progress=progress,
            total_tool_rounds=(
                state.get("total_tool_rounds", 0)
                + execution.tool_rounds
            ),
        )

    def deterministic_gate(state: AgentGraphState) -> AgentGraphState:
        control_state = _handle_control(state, "deterministic_gate")
        if control_state is not None:
            return control_state
        task = _find_task(state["plan"], state.get("current_task_id"))
        execution = state.get("current_execution")
        if execution is None:
            return _commit(
                state,
                node="deterministic_gate",
                status="error",
                message="没有可校验的执行结果。",
                agent="validator",
                task_id=task.id,
                state_status="failed",
                error="没有可校验的执行结果。",
            )
        issues, candidate, diff, apply_result = _gate_issues(
            task,
            execution,
            state["working_page"],
            applier,
            state.get("accepted_resources", []),
        )
        mappings = (
            apply_result.id_mappings
            if apply_result is not None
            else {}
        )
        if issues:
            item = _find_progress(
                state.get("task_progress", []),
                task.id,
            )
            blocked_issue = next(
                (
                    issue
                    for issue in issues
                    if issue.code == "task_blocked"
                ),
                None,
            )
            blocked_reason = (
                blocked_issue.message.strip()
                if blocked_issue is not None
                else ""
            )
            blocked_lower = blocked_reason.casefold()
            needs_component_replan = (
                blocked_issue is not None
                and "component" not in task.artifact_kinds
                and any(
                    marker in blocked_lower
                    for marker in (
                        "artifactkinds",
                        "component",
                        "自定义组件",
                        "组件源码",
                    )
                )
            )
            if needs_component_replan:
                reason = blocked_reason[:500]
                review = AgentReviewDecision(
                    decision="replan",
                    summary=(
                        "执行器无法完成当前任务声明，准备重新规划："
                        f"{reason}"
                    ),
                    required_changes=[reason],
                    failed_criteria=[task.objective],
                )
                progress = _update_progress(
                    state.get("task_progress", []),
                    task.id,
                    status="replanned",
                    last_review=review,
                )
                return _commit(
                    state,
                    node="deterministic_gate",
                    status="error",
                    message=(
                        "执行器返回阻塞结果，立即进入重规划，"
                        "避免重复相同的任务声明。"
                    ),
                    agent="validator",
                    task_id=task.id,
                    validation_issues=issues,
                    candidate_page=None,
                    gate_diff=None,
                    current_id_mappings={},
                    current_review=review,
                    task_progress=progress,
                    task_feedback=[reason],
                    next_action="replan",
                    state_status="running",
                    error=None,
                )
            terminal = item.attempts >= task.max_attempts
            codes = ", ".join(issue.code for issue in issues)
            feedback = [issue.message for issue in issues]
            if (
                blocked_issue is not None
                and "component" in task.artifact_kinds
            ):
                feedback.append(
                    "该任务已经声明 component 资源。不要只返回 blocked；"
                    "请基于已读取的源码提交 PagePatch 和 component "
                    "resourceDraft，优先使用局部 edits，不要重写整个文件。"
                )
            progress = _update_progress(
                state.get("task_progress", []),
                task.id,
                status="failed" if terminal else "revise",
            )
            return _commit(
                state,
                node="deterministic_gate",
                status="error",
                message=(
                    f"任务确定性校验失败（{codes}）。"
                    if terminal
                    else f"任务确定性校验失败（{codes}），准备返工。"
                ),
                agent="validator",
                task_id=task.id,
                validation_issues=issues,
                candidate_page=candidate,
                gate_diff=diff,
                current_id_mappings=mappings,
                task_progress=progress,
                task_feedback=feedback,
                state_status=(
                    "failed"
                    if terminal
                    else state.get("status", "running")
                ),
                error=(
                    f"任务 {task.title} 达到最大尝试次数："
                    + "；".join(issue.message for issue in issues)
                    if terminal
                    else None
                ),
            )
        return _commit(
            state,
            node="deterministic_gate",
            status="ok",
            message="候选 Patch 已通过确定性校验，提交 Reviewer 审查。",
            agent="validator",
            task_id=task.id,
            validation_issues=[],
            candidate_page=candidate,
            gate_diff=diff,
            current_id_mappings=mappings,
        )

    def review_task(state: AgentGraphState) -> AgentGraphState:
        control_state = _handle_control(state, "review_task")
        if control_state is not None:
            return control_state
        task = _find_task(state["plan"], state.get("current_task_id"))
        execution = state.get("current_execution")
        if execution is None:
            return _commit(
                state,
                node="review_task",
                status="error",
                message="Reviewer 收不到执行结果。",
                agent="reviewer",
                task_id=task.id,
                state_status="failed",
                error="Reviewer 收不到执行结果。",
            )
        item = _find_progress(
            state.get("task_progress", []),
            task.id,
        )
        try:
            with model_call_scope(
                stage="review_task",
                task_id=task.id,
                attempt=item.attempts,
            ):
                review = _review_with_model(
                    model,
                    context=state["context"].model_copy(
                        update={
                            "page": state["working_page"],
                            "pending_resources": _resource_summaries(
                                state.get("accepted_resources", [])
                            ),
                        }
                    ),
                    plan=state["plan"],
                    task=task,
                    working_page=state["working_page"],
                    execution=execution,
                    candidate_page=state.get("candidate_page"),
                    diff=state.get("gate_diff"),
                    validation_issues=state.get("validation_issues", []),
                    attempt=item.attempts,
                    feedback=state.get("current_feedback", []),
                    cancel_check=state.get("cancel_check"),
                    interrupt_check=state.get("interrupt_check"),
                )
        except AgentCancelledError:
            return _cancel_state(state, "review_task")
        except AgentInterruptedError:
            handled = _handle_control(state, "review_task")
            return (
                handled
                if handled is not None
                else _cancel_state(state, "review_task")
            )
        except AgentModelError as error:
            return _commit(
                state,
                node="review_task",
                status="error",
                message=str(error),
                agent="reviewer",
                task_id=task.id,
                state_status="failed",
                error=str(error),
                error_code=getattr(error, "code", "model_error"),
            )
        record = _task_review(task, item.attempts, review)
        return _commit(
            state,
            node="review_task",
            status="ok" if review.decision == "pass" else "error",
            message=review.summary,
            agent="reviewer",
            task_id=task.id,
            current_review=review,
            reviews=[*state.get("reviews", []), record],
        )

    def apply_review_decision(
        state: AgentGraphState,
    ) -> AgentGraphState:
        control_state = _handle_control(state, "apply_review_decision")
        if control_state is not None:
            return control_state
        task = _find_task(state["plan"], state.get("current_task_id"))
        execution = state.get("current_execution")
        review = state.get("current_review")
        if execution is None or review is None:
            return _commit(
                state,
                node="apply_review_decision",
                status="error",
                message="缺少执行结果或审查决定。",
                agent="coordinator",
                task_id=task.id,
                state_status="failed",
                error="缺少执行结果或审查决定。",
            )
        item = _find_progress(
            state.get("task_progress", []),
            task.id,
        )
        if review.decision == "pass":
            accepted = list(state.get("accepted_patches", []))
            if execution.patch is not None:
                accepted.append(execution.patch)
            accepted_resources = [
                *state.get("accepted_resources", []),
                *execution.resource_drafts,
            ]
            mappings = {
                **state.get("id_mappings", {}),
                **state.get("current_id_mappings", {}),
            }
            progress = _update_progress(
                state.get("task_progress", []),
                task.id,
                status="passed",
                last_review=review,
                patches_applied=item.patches_applied
                + (1 if execution.patch is not None else 0),
            )
            return _commit(
                state,
                node="apply_review_decision",
                status="ok",
                message=f"任务“{task.title}”已通过并写入工作副本。",
                agent="coordinator",
                task_id=task.id,
                working_page=(
                    state.get("candidate_page")
                    if state.get("candidate_page") is not None
                    else state["working_page"]
                ),
                accepted_patches=accepted,
                accepted_resources=accepted_resources,
                id_mappings=mappings,
                task_progress=progress,
                current_execution=None,
                current_review=None,
                current_task_id=None,
                current_feedback=[],
                task_feedback=[],
                candidate_page=None,
                gate_diff=None,
                current_id_mappings={},
                validation_issues=[],
            )

        if review.decision == "revise":
            terminal = item.attempts >= task.max_attempts
            progress = _update_progress(
                state.get("task_progress", []),
                task.id,
                status="failed" if terminal else "revise",
                last_review=review,
            )
            return _commit(
                state,
                node="apply_review_decision",
                status="error",
                message=(
                    f"任务“{task.title}”达到最大尝试次数。"
                    if terminal
                    else f"Reviewer 要求返工：{review.summary}"
                ),
                agent="coordinator",
                task_id=task.id,
                task_progress=progress,
                task_feedback=(
                    review.required_changes or [review.summary]
                ),
                state_status="failed" if terminal else "running",
                error=(
                    f"任务 {task.title} 达到最大尝试次数。"
                    if terminal
                    else None
                ),
            )

        if review.decision == "replan":
            progress = _update_progress(
                state.get("task_progress", []),
                task.id,
                status="replanned",
                last_review=review,
            )
            replan_terminal = state.get("replan_count", 0) >= MAX_REPLANS
            return _commit(
                state,
                node="apply_review_decision",
                status="error",
                message=(
                    "已达到最大重规划次数。"
                    if replan_terminal
                    else f"Reviewer 要求重规划：{review.summary}"
                ),
                agent="coordinator",
                task_id=task.id,
                task_progress=progress,
                state_status="failed" if replan_terminal else "running",
                error="已达到最大重规划次数。" if replan_terminal else None,
            )

        progress = _update_progress(
            state.get("task_progress", []),
            task.id,
            status="failed",
            last_review=review,
        )
        return _commit(
            state,
            node="apply_review_decision",
            status="error",
            message=review.summary,
            agent="coordinator",
            task_id=task.id,
            task_progress=progress,
            state_status="failed",
            error=review.summary,
        )

    def replan_tasks(state: AgentGraphState) -> AgentGraphState:
        if _is_cancelled(state):
            return _cancel_state(state, "replan_tasks")
        next_count = state.get("replan_count", 0) + 1
        if next_count > MAX_REPLANS:
            return _commit(
                state,
                node="replan_tasks",
                status="error",
                message="已达到最大重规划次数。",
                agent="planner",
                state_status="failed",
                error="已达到最大重规划次数。",
            )

        old_plan = state["plan"]
        old_progress = state.get("task_progress", [])
        passed_ids = {
            item.task_id
            for item in old_progress
            if item.status == "passed"
        }
        retained_tasks = [
            task for task in old_plan.tasks if task.id in passed_ids
        ]
        current_review = state.get("current_review")
        reason = (
            current_review.summary
            if current_review is not None
            else "任务计划需要调整。"
        )
        completed_summary = "；".join(
            f"{task.id}: {task.title}" for task in retained_tasks
        )
        replan_instruction = (
            f"{state['request'].instruction}\n\n"
            f"此前任务需要重规划：{reason}\n"
            "请基于当前工作页面只规划尚未完成的工作。"
        )
        if completed_summary:
            replan_instruction += f"\n已经完成且不要重复：{completed_summary}"
        working_page = state["working_page"]
        replan_context = state["context"].model_copy(
            update={
                "page": working_page,
                "original_page": state["original_page"],
                "base_revision": page_revision(working_page),
                "instruction": replan_instruction,
                "page_tree": _page_tree(working_page.root),
                "previous_issues": [
                    ValidationIssue(
                        code="review_replan",
                        path="review",
                        message=reason,
                    )
                ],
            }
        )
        try:
            with model_call_scope(stage="replan_tasks"):
                replanned = _plan_with_model(
                    model,
                    replan_context,
                    state.get("cancel_check"),
                )
            replanned = _normalize_execution_plan(
                replanned,
                replan_context,
            )
        except AgentCancelledError:
            return _cancel_state(state, "replan_tasks")
        except AgentModelError as error:
            return _commit(
                state,
                node="replan_tasks",
                status="error",
                message=str(error),
                agent="planner",
                state_status="failed",
                error=str(error),
                error_code=getattr(error, "code", "model_error"),
            )

        prefix = f"r{next_count}-"
        new_tasks = [
            task.model_copy(
                update={
                    "id": prefix + task.id,
                    "depends_on": [
                        prefix + dependency
                        for dependency in task.depends_on
                    ],
                }
            )
            for task in replanned.tasks
        ]
        new_plan = replanned.model_copy(
            update={
                "tasks": [*retained_tasks, *new_tasks],
                "summary": (
                    f"第 {next_count} 次重规划：{replanned.summary}"
                ),
                "goal": state["request"].instruction,
            }
        )
        try:
            _validate_task_graph(new_plan.tasks)
        except AgentModelError as error:
            return _commit(
                state,
                node="replan_tasks",
                status="error",
                message=str(error),
                agent="planner",
                state_status="failed",
                error=str(error),
                error_code=getattr(error, "code", "model_error"),
            )
        retained_progress = [
            item
            for item in old_progress
            if item.task_id in passed_ids
        ]
        progress = [
            *retained_progress,
            *[
                AgentTaskProgress(task_id=task.id)
                for task in new_tasks
            ],
        ]
        return _commit(
            state,
            node="replan_tasks",
            status="ok",
            message=(
                f"Planner 完成第 {next_count} 次重规划，"
                f"新增 {len(new_tasks)} 个剩余任务。"
            ),
            agent="planner",
            plan=new_plan,
            task_progress=progress,
            replan_count=next_count,
            current_task_id=None,
            current_feedback=[],
            task_feedback=[],
            current_execution=None,
            candidate_page=None,
            gate_diff=None,
            current_review=None,
            current_id_mappings={},
            validation_issues=[],
        )

    def final_validation(state: AgentGraphState) -> AgentGraphState:
        control_state = _handle_control(state, "final_validation")
        if control_state is not None:
            return control_state
        task_map = {task.id: task for task in state["plan"].tasks}
        progress_map = _progress_map(state.get("task_progress", []))
        incomplete = [
            task_id
            for task_id in task_map
            if progress_map.get(task_id) is None
            or progress_map[task_id].status not in {"passed", "skipped"}
        ]
        if incomplete:
            error = f"仍有未完成任务：{', '.join(incomplete)}"
            return _commit(
                state,
                node="final_validation",
                status="error",
                message=error,
                agent="validator",
                state_status="failed",
                error=error,
            )

        accepted_resources = state.get("accepted_resources", [])
        catalog = build_overlay_catalog(accepted_resources)
        validation = page_validator.validate(
            state["working_page"],
            catalog,
        )
        if not validation.valid:
            return _commit(
                state,
                node="final_validation",
                status="error",
                message="最终页面没有通过整页校验。",
                agent="validator",
                validation_issues=validation.issues,
                state_status="failed",
                error="最终页面没有通过整页校验。",
            )
        unused_resources = validate_draft_usage(
            state["working_page"],
            accepted_resources,
        )
        if unused_resources:
            return _commit(
                state,
                node="final_validation",
                status="error",
                message="存在没有被最终页面引用的资源草稿。",
                agent="validator",
                validation_issues=unused_resources,
                state_status="failed",
                error="存在没有被最终页面引用的资源草稿。",
            )
        patches = state.get("accepted_patches", [])
        if not patches:
            return _commit(
                state,
                node="final_validation",
                status="error",
                message="执行计划没有产生可应用的页面修改。",
                agent="validator",
                state_status="failed",
                error="执行计划没有产生可应用的页面修改。",
            )

        diff = applier.diff(
            state["original_page"],
            state["working_page"],
        )
        if not _has_diff(diff):
            return _commit(
                state,
                node="final_validation",
                status="error",
                message="累计修改没有产生最终页面差异。",
                agent="validator",
                state_status="failed",
                error="累计修改没有产生最终页面差异。",
            )
        change_risk = assess_change_risk(
            state["original_page"],
            state["working_page"],
            diff,
            patches,
        )
        return _commit(
            state,
            node="final_validation",
            status="ok",
            message=(
                f"最终页面校验通过，共通过 {len(patches)} 个 Patch，"
                "等待用户确认。"
            ),
            agent="validator",
            final_diff=diff,
            change_risk=change_risk,
            validation_issues=[],
            state_status=AgentRunStatus.AWAITING_CONFIRMATION.value,
        )

    def after_plan_validation(state: AgentGraphState) -> str:
        if state.get("status") in {
            "failed",
            "cancelled",
            AgentRunStatus.NEEDS_CLARIFICATION.value,
        }:
            return END
        return "select_task"

    def after_normalize(state: AgentGraphState) -> str:
        if state.get("status") in {"failed", "cancelled"}:
            return END
        return "build_context"

    def after_select(state: AgentGraphState) -> str:
        if state.get("status") in {"failed", "cancelled"}:
            return END
        if state.get("next_action") == "replan":
            return "replan_tasks"
        if state.get("next_action") == "final":
            return "final_validation"
        if state.get("next_action") == "execute":
            return "execute_task"
        return END

    def after_execute(state: AgentGraphState) -> str:
        if state.get("status") in {"failed", "cancelled"}:
            return END
        if state.get("next_action") == "replan":
            return "replan_tasks"
        return "deterministic_gate"

    def after_gate(state: AgentGraphState) -> str:
        if state.get("status") in {"failed", "cancelled"}:
            return END
        if state.get("next_action") == "replan":
            return "replan_tasks"
        if state.get("validation_issues"):
            return "select_task"
        return "review_task"

    def after_review(state: AgentGraphState) -> str:
        if state.get("status") in {"failed", "cancelled"}:
            return END
        if state.get("next_action") == "replan":
            return "replan_tasks"
        return "apply_review_decision"

    def after_apply_review(state: AgentGraphState) -> str:
        if state.get("status") in {"failed", "cancelled"}:
            return END
        if state.get("next_action") == "replan":
            return "replan_tasks"
        review = state.get("current_review")
        if review is not None and review.decision == "replan":
            return "replan_tasks"
        return "select_task"

    def after_final_validation(state: AgentGraphState) -> str:
        if state.get("next_action") == "replan":
            return "replan_tasks"
        return END

    def entry_route(state: AgentGraphState) -> str:
        target = state.get("resume_from")
        if target in RESUME_TARGETS:
            return target
        return "normalize_request"

    graph = StateGraph(AgentGraphState)
    graph.add_node("normalize_request", normalize_request)
    graph.add_node("build_context", build_context)
    graph.add_node("retrieve_assets", retrieve_assets)
    graph.add_node("plan_tasks", plan_tasks)
    graph.add_node("validate_execution_plan", validate_execution_plan)
    graph.add_node("select_task", select_task)
    graph.add_node("execute_task", execute_task)
    graph.add_node("deterministic_gate", deterministic_gate)
    graph.add_node("review_task", review_task)
    graph.add_node("apply_review_decision", apply_review_decision)
    graph.add_node("replan_tasks", replan_tasks)
    graph.add_node("final_validation", final_validation)

    graph.add_conditional_edges(
        START,
        entry_route,
        ["normalize_request", *sorted(RESUME_TARGETS)],
    )
    graph.add_conditional_edges(
        "normalize_request",
        after_normalize,
        ["build_context", END],
    )
    graph.add_edge("build_context", "retrieve_assets")
    graph.add_edge("retrieve_assets", "plan_tasks")
    graph.add_edge("plan_tasks", "validate_execution_plan")
    graph.add_conditional_edges(
        "validate_execution_plan",
        after_plan_validation,
        ["select_task", END],
    )
    graph.add_conditional_edges(
        "select_task",
        after_select,
        ["execute_task", "final_validation", "replan_tasks", END],
    )
    graph.add_conditional_edges(
        "execute_task",
        after_execute,
        ["deterministic_gate", "replan_tasks", END],
    )
    graph.add_conditional_edges(
        "deterministic_gate",
        after_gate,
        ["review_task", "select_task", "replan_tasks", END],
    )
    graph.add_conditional_edges(
        "review_task",
        after_review,
        ["apply_review_decision", "replan_tasks", END],
    )
    graph.add_conditional_edges(
        "apply_review_decision",
        after_apply_review,
        ["select_task", "replan_tasks", END],
    )
    graph.add_edge("replan_tasks", "validate_execution_plan")
    graph.add_conditional_edges(
        "final_validation",
        after_final_validation,
        ["replan_tasks", END],
    )
    return graph.compile()


class AgentRunService:
    def __init__(
        self,
        model: AgentModel,
        memory_provider: MemoryProvider | None = None,
        *,
        max_run_seconds: float = 600.0,
    ) -> None:
        self._graph = build_agent_graph(model, memory_provider)
        self._max_run_seconds = max(5.0, max_run_seconds)

    @staticmethod
    def _usage_for_resume(
        checkpoint: AgentRunCheckpoint | None,
    ) -> ModelUsageCapture:
        if checkpoint is None:
            return ModelUsageCapture()
        calls = list(checkpoint.model_calls)
        sequence = max((call.sequence for call in calls), default=0)
        return ModelUsageCapture(
            calls=calls,
            sequence=sequence,
            budget_start_index=len(calls),
        )

    @staticmethod
    def _initial_state(
        request: AgentRequest,
        *,
        run_id: str | None,
        cancel_check: ControlCheck | None,
        interrupt_check: ControlCheck | None,
        control_provider: ControlProvider | None,
        resume_checkpoint: AgentRunCheckpoint | None,
    ) -> AgentGraphState:
        if resume_checkpoint is None:
            return {
                "request": request,
                "run_id": run_id,
                "trace": [],
                "state_version": 0,
                "cancel_check": cancel_check,
                "interrupt_check": interrupt_check,
                "control_provider": control_provider,
            }

        issue = resume_checkpoint_issue(resume_checkpoint)
        if issue is not None:
            raise AgentModelError(
                issue,
                code="resume_unavailable",
            )
        checkpoint_request = resume_checkpoint.request
        original_page = resume_checkpoint.original_page
        working_page = resume_checkpoint.working_page
        assert checkpoint_request is not None
        assert original_page is not None
        assert working_page is not None
        resume_node = resume_checkpoint.resume_node
        trace = [
            *resume_checkpoint.trace,
            AgentTraceStep(
                node="resume_run",
                status="ok",
                message=(
                    f"从第 {resume_checkpoint.version} 个检查点继续执行"
                    f"（恢复到 {resume_node}）。"
                ),
            ),
        ]
        return {
            "request": checkpoint_request,
            "run_id": run_id,
            "resume_from": resume_node,
            "base_revision": resume_checkpoint.base_revision,
            "original_page": original_page,
            "working_page": working_page,
            "context": resume_checkpoint.context,
            "plan": resume_checkpoint.plan,
            "task_progress": resume_checkpoint.task_progress,
            "current_task_id": resume_checkpoint.current_task_id,
            "current_feedback": resume_checkpoint.current_feedback,
            "task_feedback": resume_checkpoint.task_feedback,
            "current_execution": resume_checkpoint.current_execution,
            "candidate_page": resume_checkpoint.candidate_page,
            "gate_diff": resume_checkpoint.gate_diff,
            "current_id_mappings": resume_checkpoint.current_id_mappings,
            "current_review": resume_checkpoint.current_review,
            "accepted_patches": resume_checkpoint.accepted_patches,
            "accepted_resources": resume_checkpoint.accepted_resources,
            "reviews": resume_checkpoint.reviews,
            "id_mappings": resume_checkpoint.id_mappings,
            "final_diff": resume_checkpoint.final_diff,
            "change_risk": resume_checkpoint.change_risk,
            "replan_count": resume_checkpoint.replan_count,
            "repair_attempts": resume_checkpoint.repair_attempts,
            "total_tool_rounds": resume_checkpoint.total_tool_rounds,
            "next_action": resume_checkpoint.next_action,
            "status": "running",
            "error": None,
            "error_code": None,
            "trace": trace,
            "state_version": resume_checkpoint.version,
            "cancel_check": cancel_check,
            "interrupt_check": interrupt_check,
            "control_provider": control_provider,
        }

    def run(
        self,
        request: AgentRequest,
        *,
        run_id: str | None = None,
        checkpoint_hook: CheckpointHook | None = None,
        control_provider: ControlProvider | None = None,
        interrupt_check: ControlCheck | None = None,
        audit_hook: AuditSink | None = None,
        timeout_seconds: float | None = None,
        resume_checkpoint: AgentRunCheckpoint | None = None,
    ) -> AgentRunResult:
        started = time.perf_counter()
        timeout_check = _deadline_check(
            timeout_seconds or self._max_run_seconds
        )
        _emit_with_sink(
            audit_hook,
            "run_started",
            status="running",
            summary="Agent 运行开始。",
            payload={"runId": run_id},
        )
        usage = self._usage_for_resume(resume_checkpoint)
        try:
            with (
                capture_model_usage(usage),
                runtime_timeout_guard(timeout_check),
                capture_audit(audit_hook),
            ):
                state = self._invoke(
                    request,
                    run_id=run_id,
                    cancel_check=None,
                    interrupt_check=interrupt_check,
                    checkpoint_hook=checkpoint_hook,
                    control_provider=control_provider,
                    model_calls=usage.calls,
                    audit_hook=audit_hook,
                    resume_checkpoint=resume_checkpoint,
                )
        except AgentTimeoutError as error:
            state = _runtime_failed_state({}, error)
        result = self._result_from_state(state, usage.calls).model_copy(
            update={
                "duration_ms": round(
                    (time.perf_counter() - started) * 1000
                )
            }
        )
        _emit_with_sink(
            audit_hook,
            "run_finished",
            status=result.status.value,
            summary=(
                result.error
                or f"Agent 运行结束，状态：{result.status.value}。"
            ),
            payload={
                "runId": run_id,
                "durationMs": result.duration_ms,
                "modelCalls": result.token_usage.model_calls,
                "totalTokens": result.token_usage.total_tokens,
                "patchCount": len(result.patches),
                "resourceCount": len(
                    result.change_set.resource_drafts
                    if result.change_set
                    else []
                ),
            },
        )
        return result

    def stream(
        self,
        request: AgentRequest,
        *,
        run_id: str | None = None,
        cancel_check: ControlCheck | None = None,
        interrupt_check: ControlCheck | None = None,
        checkpoint_hook: CheckpointHook | None = None,
        control_provider: ControlProvider | None = None,
        audit_hook: AuditSink | None = None,
        timeout_seconds: float | None = None,
        resume_checkpoint: AgentRunCheckpoint | None = None,
    ) -> Iterator[tuple[str, AgentTraceStep | AgentRunResult]]:
        started = time.perf_counter()
        timeout_check = _deadline_check(
            timeout_seconds or self._max_run_seconds
        )
        _emit_with_sink(
            audit_hook,
            "run_started",
            status="running",
            summary="Agent 流式运行开始。",
            payload={"runId": run_id},
        )
        initial = self._initial_state(
            request,
            run_id=run_id,
            cancel_check=cancel_check,
            interrupt_check=interrupt_check,
            control_provider=control_provider,
            resume_checkpoint=resume_checkpoint,
        )
        state = initial
        usage = self._usage_for_resume(resume_checkpoint)
        updates = iter(
            self._graph.stream(initial, stream_mode="updates")
        )
        while True:
            try:
                # Keep the context local to one graph advance so SSE yields
                # cannot resume the generator in a different Context.
                with (
                    capture_model_usage(usage),
                    runtime_timeout_guard(timeout_check),
                    capture_audit(audit_hook),
                ):
                    chunk = next(updates)
            except StopIteration:
                break
            except AgentTimeoutError as error:
                state = _runtime_failed_state(state, error)
                if checkpoint_hook is not None:
                    checkpoint_hook(
                        self._checkpoint_from_state(
                            state,
                            usage.calls,
                        )
                    )
                trace = _trace(
                    state,
                    "run_timeout",
                    "error",
                    str(error),
                )[-1]
                state["trace"] = [*state.get("trace", []), trace]
                _emit_with_sink(
                    audit_hook,
                    "runtime_limit",
                    status="failed",
                    summary=str(error),
                    payload={"errorCode": "run_timeout"},
                )
                yield "trace", trace
                break
            for update in chunk.values():
                if not isinstance(update, dict):
                    continue
                state = {**state, **update}
                if checkpoint_hook is not None:
                    checkpoint_hook(
                        self._checkpoint_from_state(
                            state,
                            usage.calls,
                        )
                    )
                trace = update.get("trace")
                if trace:
                    _log_trace_step(run_id, trace[-1])
                    _audit_trace(audit_hook, trace[-1])
                    yield "trace", trace[-1]
        result = self._result_from_state(state, usage.calls).model_copy(
            update={
                "duration_ms": round(
                    (time.perf_counter() - started) * 1000
                )
            }
        )
        _emit_with_sink(
            audit_hook,
            "run_finished",
            status=result.status.value,
            summary=(
                result.error
                or f"Agent 运行结束，状态：{result.status.value}。"
            ),
            payload={
                "runId": run_id,
                "durationMs": result.duration_ms,
                "modelCalls": result.token_usage.model_calls,
                "totalTokens": result.token_usage.total_tokens,
                "patchCount": len(result.patches),
            },
        )
        yield "result", result

    def _invoke(
        self,
        request: AgentRequest,
        *,
        run_id: str | None,
        cancel_check: ControlCheck | None,
        interrupt_check: ControlCheck | None,
        checkpoint_hook: CheckpointHook | None,
        control_provider: ControlProvider | None,
        model_calls: list[AgentModelCall] | None = None,
        audit_hook: AuditSink | None = None,
        resume_checkpoint: AgentRunCheckpoint | None = None,
    ) -> AgentGraphState:
        initial = self._initial_state(
            request,
            run_id=run_id,
            cancel_check=cancel_check,
            interrupt_check=interrupt_check,
            control_provider=control_provider,
            resume_checkpoint=resume_checkpoint,
        )
        state = initial
        for chunk in self._graph.stream(initial, stream_mode="updates"):
            for update in chunk.values():
                if not isinstance(update, dict):
                    continue
                state = {**state, **update}
                trace = update.get("trace")
                if trace:
                    _log_trace_step(run_id, trace[-1])
                    _audit_trace(audit_hook, trace[-1])
                if checkpoint_hook is not None:
                    checkpoint_hook(
                        self._checkpoint_from_state(
                            state,
                            model_calls,
                        )
                    )
        return state

    @staticmethod
    def _checkpoint_from_state(
        state: AgentGraphState,
        model_calls: list[AgentModelCall] | None = None,
    ) -> AgentRunCheckpoint:
        calls = list(model_calls or [])
        return AgentRunCheckpoint(
            run_id=state.get("run_id"),
            version=state.get("state_version", 0),
            status=state.get("status", "failed"),
            base_revision=state.get("base_revision", ""),
            request=state.get("request"),
            original_page=state.get("original_page"),
            context=state.get("context"),
            plan=state.get("plan"),
            working_page=state.get("working_page"),
            current_task_id=state.get("current_task_id"),
            current_feedback=state.get("current_feedback", []),
            task_feedback=state.get("task_feedback", []),
            current_execution=state.get("current_execution"),
            candidate_page=state.get("candidate_page"),
            gate_diff=state.get("gate_diff"),
            current_id_mappings=state.get("current_id_mappings", {}),
            current_review=state.get("current_review"),
            task_progress=state.get("task_progress", []),
            accepted_patches=state.get("accepted_patches", []),
            accepted_resources=state.get("accepted_resources", []),
            reviews=state.get("reviews", []),
            id_mappings=state.get("id_mappings", {}),
            final_diff=state.get("final_diff"),
            change_risk=state.get("change_risk"),
            replan_count=state.get("replan_count", 0),
            repair_attempts=state.get("repair_attempts", 0),
            total_tool_rounds=state.get("total_tool_rounds", 0),
            next_action=state.get("next_action", ""),
            resume_node=_resume_node_from_state(state),
            token_usage=summarize_model_usage(calls),
            model_calls=calls,
            trace=state.get("trace", []),
            error=state.get("error"),
            error_code=state.get("error_code"),
        )

    @staticmethod
    def _result_from_state(
        state: AgentGraphState,
        model_calls: list[AgentModelCall] | None = None,
    ) -> AgentRunResult:
        calls = list(model_calls or [])
        raw_status = state.get("status", "failed")
        try:
            status = AgentRunStatus(raw_status)
        except ValueError:
            status = AgentRunStatus.FAILED
        patches = state.get("accepted_patches", [])
        resources = state.get("accepted_resources", [])
        working_page = state.get("working_page")
        validation_issues = (
            state.get("validation_issues", [])
            if status != AgentRunStatus.AWAITING_CONFIRMATION
            else []
        )
        change_set = (
            AgentChangeSet(
                base_revision=state["base_revision"],
                summary=(
                    state.get("plan").summary
                    if state.get("plan")
                    else patches[0].summary
                )[:500],
                page_patches=patches,
                resource_drafts=resources,
            )
            if status == AgentRunStatus.AWAITING_CONFIRMATION
            and patches
            else None
        )
        can_resume = (
            status in {
                AgentRunStatus.FAILED,
                AgentRunStatus.CANCELLED,
            }
            and state.get("error_code") in RESUMABLE_ERROR_CODES
            and state.get("request") is not None
            and state.get("working_page") is not None
        )
        return AgentRunResult(
            status=status,
            base_revision=state["base_revision"],
            run_id=state.get("run_id"),
            plan=state.get("plan"),
            patch=patches[0] if len(patches) == 1 else None,
            patches=patches,
            change_set=change_set,
            diff=(
                state.get("final_diff")
                if status == AgentRunStatus.AWAITING_CONFIRMATION
                else None
            ),
            candidate_revision=(
                page_revision(working_page)
                if working_page is not None
                and status == AgentRunStatus.AWAITING_CONFIRMATION
                else None
            ),
            validation_issues=validation_issues,
            repair_attempts=state.get("repair_attempts", 0),
            replan_count=state.get("replan_count", 0),
            state_version=state.get("state_version", 0),
            total_tool_rounds=state.get("total_tool_rounds", 0),
            token_usage=summarize_model_usage(calls),
            model_calls=calls,
            task_progress=state.get("task_progress", []),
            reviews=state.get("reviews", []),
            trace=state.get("trace", []),
            assets=(
                state["context"].assets
                if state.get("context")
                else []
            ),
            id_mappings=state.get("id_mappings", {}),
            error=state.get("error"),
            error_code=state.get("error_code"),
            can_resume=can_resume,
            change_risk=(
                state.get("change_risk") or AgentChangeRisk()
            ),
        )


def _log_trace_step(
    run_id: str | None,
    step: AgentTraceStep,
) -> None:
    logger.info(
        "agent_trace run_id=%s node=%s agent=%s status=%s task_id=%s message=%s",
        run_id or "-",
        step.node,
        step.agent or "-",
        step.status,
        step.task_id or "-",
        step.message,
    )


def _deadline_check(seconds: float) -> ControlCheck:
    deadline = time.monotonic() + max(1.0, seconds)
    return lambda: time.monotonic() >= deadline


def _emit_with_sink(
    sink: AuditSink | None,
    event_type: str,
    *,
    status: str,
    summary: str,
    stage: str | None = None,
    task_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    if sink is None:
        return
    with capture_audit(sink):
        emit_audit_event(
            event_type,
            status=status,
            summary=summary,
            stage=stage,
            task_id=task_id,
            payload=payload,
        )


def _audit_trace(
    sink: AuditSink | None,
    step: AgentTraceStep,
) -> None:
    _emit_with_sink(
        sink,
        "graph_step",
        status="error" if step.status == "error" else "completed",
        summary=step.message,
        stage=step.node,
        task_id=step.task_id,
        payload={
            "node": step.node,
            "agent": step.agent,
            "traceStatus": step.status,
        },
    )


def _runtime_failed_state(
    state: AgentGraphState,
    error: AgentTimeoutError,
) -> AgentGraphState:
    return {
        **state,
        "status": "failed",
        "error": str(error),
        "error_code": error.code,
        "state_version": state.get("state_version", 0) + 1,
    }
