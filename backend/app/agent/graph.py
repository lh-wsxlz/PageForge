from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agent.models import AgentModel, AgentModelError
from app.schemas.agent import (
    AgentAssetSummary,
    AgentContext,
    AgentMemorySummary,
    AgentPageNodeSummary,
    AgentPlan,
    AgentRequest,
    AgentRunResult,
    AgentRunStatus,
    AgentTraceStep,
)
from app.schemas.page import ComponentNode, ValidationIssue
from app.schemas.patch import PagePatch, PatchApplyResult
from app.services.live_assets import (
    runtime_tokens,
    search_runtime_components,
    search_runtime_presets,
)
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision


class AgentGraphState(TypedDict, total=False):
    request: AgentRequest
    base_revision: str
    context: AgentContext
    plan: AgentPlan
    patch: PagePatch
    apply_result: PatchApplyResult
    issues: list[ValidationIssue]
    repair_attempts: int
    status: str
    error: str | None
    trace: list[AgentTraceStep]


def _trace(
    state: AgentGraphState,
    node: str,
    status: str,
    message: str,
) -> list[AgentTraceStep]:
    return [
        *state.get("trace", []),
        AgentTraceStep(node=node, status=status, message=message),
    ]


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


MemoryProvider = Callable[[str], list[AgentMemorySummary]]


def build_agent_graph(
    model: AgentModel,
    memory_provider: MemoryProvider | None = None,
):
    applier = PagePatchApplier()

    def normalize_request(state: AgentGraphState) -> AgentGraphState:
        request = state["request"].model_copy(deep=True)
        request.instruction = request.instruction.strip()
        revision = page_revision(request.page)
        return {
            "request": request,
            "base_revision": revision,
            "repair_attempts": 0,
            "issues": [],
            "status": "running",
            "error": None,
            "trace": _trace(
                state,
                "normalize_request",
                "ok",
                f"已归一化请求，页面版本为 {revision}。",
            ),
        }

    def build_context(state: AgentGraphState) -> AgentGraphState:
        request = state["request"]
        node_ids = {
            item.id for item in _page_tree(request.page.root)
        }
        selected_id = (
            request.selected_node_id
            if request.selected_node_id in node_ids
            else None
        )
        context = AgentContext(
            page=request.page,
            instruction=request.instruction,
            selected_node_id=selected_id,
            base_revision=state["base_revision"],
            page_tree=_page_tree(request.page.root),
            memories=(
                memory_provider(request.instruction)[:8]
                if memory_provider
                else []
            ),
        )
        return {
            "context": context,
            "trace": _trace(
                state,
                "build_context",
                "ok",
                f"已构建 {len(context.page_tree)} 个节点的页面上下文。",
            ),
        }

    def retrieve_assets(state: AgentGraphState) -> AgentGraphState:
        context = state["context"]
        components = search_runtime_components(context.instruction)
        presets = search_runtime_presets(context.instruction)
        if not presets:
            presets = search_runtime_presets("")[:12]

        assets_by_key = {
            f"component:{component['id']}": AgentAssetSummary(
                id=component["id"],
                kind="component",
                title=component["title"],
                description=component["description"],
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
                )
                for preset in presets[:12]
            }
        )
        assets_by_key.update(
            {
                f"token:{token['id']}": AgentAssetSummary(
                    id=token["id"],
                    kind="token",
                    title=token["label"],
                    description=(
                        f"{token['category']} / {token['cssVariable']}"
                    ),
                )
                for token in runtime_tokens()
            }
        )
        assets = list(assets_by_key.values())
        updated_context = context.model_copy(update={"assets": assets})
        return {
            "context": updated_context,
            "trace": _trace(
                state,
                "retrieve_assets",
                "ok",
                f"检索到 {len(assets)} 个组件、预设或 Token。",
            ),
        }

    def plan_task(state: AgentGraphState) -> AgentGraphState:
        try:
            plan = model.plan(state["context"])
        except AgentModelError as error:
            return {
                "status": "failed",
                "error": str(error),
                "trace": _trace(
                    state,
                    "plan_task",
                    "error",
                    str(error),
                ),
            }
        return {
            "plan": plan,
            "trace": _trace(
                state,
                "plan_task",
                "ok",
                plan.summary,
            ),
        }

    def generate_patch(state: AgentGraphState) -> AgentGraphState:
        issues = state.get("issues", [])
        context = state["context"].model_copy(
            update={"previous_issues": issues}
        )
        try:
            patch = model.generate_patch(context, state["plan"])
        except AgentModelError as error:
            return {
                "status": "failed",
                "error": str(error),
                "trace": _trace(
                    state,
                    "generate_patch",
                    "error",
                    str(error),
                ),
            }

        retry = state.get("repair_attempts", 0)
        message = (
            f"已根据校验错误生成第 {retry} 次修复 Patch。"
            if retry
            else "已生成 PagePatch。"
        )
        return {
            "patch": patch,
            "trace": _trace(state, "generate_patch", "ok", message),
        }

    def validate_patch(state: AgentGraphState) -> AgentGraphState:
        result = applier.apply(state["request"].page, state["patch"])
        if result.applied:
            return {
                "apply_result": result,
                "issues": [],
                "status": AgentRunStatus.AWAITING_CONFIRMATION.value,
                "trace": _trace(
                    state,
                    "validate_patch",
                    "ok",
                    "Patch 已通过整页校验，等待用户确认。",
                ),
            }

        attempts = state.get("repair_attempts", 0)
        if attempts < 2:
            return {
                "apply_result": result,
                "issues": result.issues,
                "repair_attempts": attempts + 1,
                "status": "repairing",
                "trace": _trace(
                    state,
                    "validate_patch",
                    "error",
                    f"Patch 校验失败，准备第 {attempts + 1} 次修复。",
                ),
            }

        codes = ", ".join(issue.code for issue in result.issues)
        return {
            "apply_result": result,
            "issues": result.issues,
            "status": AgentRunStatus.FAILED.value,
            "error": f"两次自动修复后仍校验失败：{codes}",
            "trace": _trace(
                state,
                "validate_patch",
                "error",
                "已达到两次自动修复上限。",
            ),
        }

    def after_plan(state: AgentGraphState) -> str:
        return END if state.get("status") == "failed" else "generate_patch"

    def after_generate(state: AgentGraphState) -> str:
        return END if state.get("status") == "failed" else "validate_patch"

    def after_validation(state: AgentGraphState) -> str:
        return "generate_patch" if state.get("status") == "repairing" else END

    graph = StateGraph(AgentGraphState)
    graph.add_node("normalize_request", normalize_request)
    graph.add_node("build_context", build_context)
    graph.add_node("retrieve_assets", retrieve_assets)
    graph.add_node("plan_task", plan_task)
    graph.add_node("generate_patch", generate_patch)
    graph.add_node("validate_patch", validate_patch)
    graph.add_edge(START, "normalize_request")
    graph.add_edge("normalize_request", "build_context")
    graph.add_edge("build_context", "retrieve_assets")
    graph.add_edge("retrieve_assets", "plan_task")
    graph.add_conditional_edges(
        "plan_task",
        after_plan,
        ["generate_patch", END],
    )
    graph.add_conditional_edges(
        "generate_patch",
        after_generate,
        ["validate_patch", END],
    )
    graph.add_conditional_edges(
        "validate_patch",
        after_validation,
        ["generate_patch", END],
    )
    return graph.compile()


class AgentRunService:
    def __init__(
        self,
        model: AgentModel,
        memory_provider: MemoryProvider | None = None,
    ) -> None:
        self._graph = build_agent_graph(model, memory_provider)

    def run(self, request: AgentRequest) -> AgentRunResult:
        state = self._graph.invoke(
            {
                "request": request,
                "trace": [],
            }
        )
        return self._result_from_state(state)

    def stream(
        self,
        request: AgentRequest,
    ) -> Iterator[tuple[str, AgentTraceStep | AgentRunResult]]:
        state: AgentGraphState = {
            "request": request,
            "trace": [],
        }
        for chunk in self._graph.stream(state, stream_mode="updates"):
            for update in chunk.values():
                if not isinstance(update, dict):
                    continue
                state.update(update)
                trace = update.get("trace")
                if trace:
                    yield "trace", trace[-1]

        yield "result", self._result_from_state(state)

    @staticmethod
    def _result_from_state(state: AgentGraphState) -> AgentRunResult:
        apply_result = state.get("apply_result")
        status = AgentRunStatus(state.get("status", "failed"))
        return AgentRunResult(
            status=status,
            base_revision=state["base_revision"],
            plan=state.get("plan"),
            patch=state.get("patch"),
            diff=apply_result.diff if apply_result else None,
            candidate_revision=apply_result.revision if apply_result else None,
            validation_issues=apply_result.issues if apply_result else [],
            repair_attempts=state.get("repair_attempts", 0),
            trace=state.get("trace", []),
            assets=(
                state["context"].assets
                if state.get("context")
                else []
            ),
            id_mappings=(
                apply_result.id_mappings if apply_result else {}
            ),
            error=state.get("error"),
        )
