import json

from app.agent.graph import AgentRunService
from app.agent.models import FakeAgentModel
from app.schemas.agent import (
    AgentClarificationRequest,
    AgentMemorySummary,
    AgentPlan,
    AgentReviewDecision,
    AgentRequest,
    AgentRunStatus,
    AgentTaskExecution,
    AgentTaskSpec,
)
from app.schemas.page import PageDocument
from app.schemas.patch import PagePatch
from app.services.component_registry import (
    EXAMPLE_PAGE_PATH,
    load_component_manifests,
)
from app.services.page_patch import PagePatchApplier


def load_page() -> PageDocument:
    raw = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    return PageDocument.model_validate(raw)


def invalid_patch(context) -> PagePatch:
    return PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": context.base_revision,
            "summary": "无效属性补丁",
            "operations": [
                {
                    "op": "updateNodeProps",
                    "nodeId": "search_button",
                    "props": {"unsupportedProp": True},
                }
            ],
        }
    )


class RepairOnceModel(FakeAgentModel):
    def __init__(self) -> None:
        self.calls = 0

    def generate_patch(self, context, plan):
        self.calls += 1
        if self.calls == 1:
            return invalid_patch(context)
        return super().generate_patch(context, plan)


class AlwaysInvalidModel(FakeAgentModel):
    def __init__(self) -> None:
        self.calls = 0

    def generate_patch(self, context, plan):
        self.calls += 1
        return invalid_patch(context)


class ClarificationModel(FakeAgentModel):
    def plan(self, context, cancel_check=None):
        return AgentPlan(
            intent="createLoginPage",
            summary="需要确认登录页的使用场景。",
            goal=context.instruction,
            clarification=AgentClarificationRequest(
                question="这个登录页是普通账户登录还是管理员后台登录？",
                assumptions=["默认按普通账户登录设计"],
            ),
        )


def test_fake_graph_renames_page_and_waits_for_confirmation() -> None:
    page = load_page()
    request = AgentRequest(
        page=page,
        instruction="把页面改名为订单中心",
    )

    result = AgentRunService(FakeAgentModel()).run(request)

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.repair_attempts == 0
    assert result.patch is not None
    assert result.patch.operations[0].op == "setPageName"
    assert result.diff is not None and result.diff.page_name_changed
    assert result.candidate_revision is not None
    assert result.candidate_revision != result.base_revision
    assert page.name == "PageForge 工作台"
    assert [step.node for step in result.trace] == [
        "normalize_request",
        "build_context",
        "retrieve_assets",
        "plan_tasks",
        "validate_execution_plan",
        "select_task",
        "execute_task",
        "deterministic_gate",
        "review_task",
        "apply_review_decision",
        "select_task",
        "final_validation",
    ]


def test_graph_can_pause_once_for_clarification_without_calling_executor() -> None:
    page = load_page()
    result = AgentRunService(ClarificationModel()).run(
        AgentRequest(
            page=page,
            instruction="做一个登录页面",
        )
    )

    assert result.status == AgentRunStatus.NEEDS_CLARIFICATION
    assert result.plan is not None
    assert result.plan.clarification is not None
    assert "普通账户" in result.plan.clarification.question
    assert result.patch is None
    assert [step.node for step in result.trace] == [
        "normalize_request",
        "build_context",
        "retrieve_assets",
        "plan_tasks",
        "validate_execution_plan",
    ]
    assert "开始执行前需要确认一个问题" in result.trace[-1].message


def test_clarification_is_disabled_after_user_answer() -> None:
    page = load_page()
    result = AgentRunService(ClarificationModel()).run(
        AgentRequest(
            page=page,
            instruction=(
                "原始需求：做一个登录页面。"
                "澄清回答：普通账户登录。请直接执行。"
            ),
            allow_clarification=False,
        )
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.plan is not None
    assert result.plan.clarification is None


def test_fake_graph_adds_button_using_retrieved_component() -> None:
    page = load_page()
    request = AgentRequest(
        page=page,
        instruction="在搜索区域添加一个按钮",
        selected_node_id="search_row",
    )

    result = AgentRunService(FakeAgentModel()).run(request)

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.patch is not None
    assert result.patch.operations[0].op == "insertNode"
    assert result.diff is not None
    assert len(result.diff.added_nodes) == 1
    assert "new_button" in result.id_mappings
    assert any(asset.id == "action.button" for asset in result.assets)


def test_fake_graph_creates_login_page_from_existing_components() -> None:
    page = load_page()
    result = AgentRunService(FakeAgentModel()).run(
        AgentRequest(page=page, instruction="用现有组件做一个登录页面")
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.patch is not None
    assert result.diff is not None
    assert len(result.diff.added_nodes) >= 6
    assert len(result.patch.operations) > 10

    applied = PagePatchApplier().apply(page, result.patch)
    assert applied.applied
    assert applied.page is not None
    page_data = applied.page
    password_input = next(
        node
        for node in _flatten(page_data.root)
        if node.id == applied.id_mappings["login_password"]
    )
    login_button = next(
        node
        for node in _flatten(page_data.root)
        if node.id == applied.id_mappings["login_submit"]
    )
    assert password_input.props["type"] == "password"
    assert login_button.props["text"] == "登录"
    assert page_data.state == {
        "username": "",
        "password": "",
        "submitted": False,
    }
    assert (
        page_data.behaviors.bindings[f"{password_input.id}.value"]
        == "$state.password"
    )
    assert f"{password_input.id}.change" in page_data.behaviors.events
    assert f"{login_button.id}.click" in page_data.behaviors.events


def test_fake_graph_fails_cleanly_for_unsupported_instruction() -> None:
    result = AgentRunService(FakeAgentModel()).run(
        AgentRequest(page=load_page(), instruction="做一个复杂动画")
    )

    assert result.status == AgentRunStatus.FAILED
    assert result.patch is None
    assert result.error is not None
    assert result.trace[-1].node == "plan_tasks"


def test_graph_rejects_invalid_base_page_before_planning() -> None:
    page = load_page()
    page.behaviors.bindings["missing_node.value"] = "$state.value"

    class MustNotPlanModel(FakeAgentModel):
        def plan(self, *args, **kwargs):
            raise AssertionError("Planner must not run for an invalid base page.")

    result = AgentRunService(MustNotPlanModel()).run(
        AgentRequest(page=page, instruction="把页面改名为无效页面")
    )

    assert result.status == AgentRunStatus.FAILED
    assert [step.node for step in result.trace] == ["normalize_request"]
    assert any(
        issue.code == "binding_node_missing"
        for issue in result.validation_issues
    )
    assert "基础校验" in (result.error or "")


def test_agent_service_streams_each_graph_node_then_result(caplog) -> None:
    caplog.set_level("INFO", logger="app.agent.graph")
    events = list(
        AgentRunService(FakeAgentModel()).stream(
            AgentRequest(
                page=load_page(),
                instruction="把页面改名为流式结果",
            )
        )
    )

    traces = [
        data
        for event, data in events
        if event == "trace"
    ]
    assert [step.node for step in traces] == [
        "normalize_request",
        "build_context",
        "retrieve_assets",
        "plan_tasks",
        "validate_execution_plan",
        "select_task",
        "execute_task",
        "deterministic_gate",
        "review_task",
        "apply_review_decision",
        "select_task",
        "final_validation",
    ]
    assert events[-1][0] == "result"
    assert events[-1][1].status == AgentRunStatus.AWAITING_CONFIRMATION
    assert any(
        "agent_trace" in record.getMessage()
        and "node=normalize_request" in record.getMessage()
        for record in caplog.records
    )


def test_graph_injects_retrieved_memories_into_model_context() -> None:
    seen = []

    class MemoryAwareModel(FakeAgentModel):
        def plan(self, context):
            seen.extend(context.memories)
            return super().plan(context)

    result = AgentRunService(
        MemoryAwareModel(),
        memory_provider=lambda _: [
            AgentMemorySummary(
                id=7,
                kind="preference",
                content="以后按钮默认使用主色",
            )
        ],
    ).run(
        AgentRequest(
            page=load_page(),
            instruction="把页面改名为记忆页面",
        )
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert seen[0].id == 7
    assert seen[0].kind == "preference"


def test_graph_repairs_one_invalid_patch_then_succeeds() -> None:
    model = RepairOnceModel()
    result = AgentRunService(model).run(
        AgentRequest(
            page=load_page(),
            instruction="把页面改名为修复成功",
        )
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.repair_attempts == 1
    assert model.calls == 2
    assert result.validation_issues == []
    assert (
        sum(step.node == "execute_task" for step in result.trace) == 2
    )


def test_graph_stops_after_two_repair_attempts() -> None:
    model = AlwaysInvalidModel()
    result = AgentRunService(model).run(
        AgentRequest(
            page=load_page(),
            instruction="把页面改名为始终失败",
        )
    )

    assert result.status == AgentRunStatus.FAILED
    assert result.repair_attempts == 2
    assert model.calls == 3
    assert any(
        issue.code == "unsupported_prop"
        for issue in result.validation_issues
    )
    assert result.error is not None
    assert "最大尝试次数" in result.error


def rename_patch(context, name: str) -> PagePatch:
    return PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": context.base_revision,
            "summary": f"把页面改名为{name}",
            "operations": [{"op": "setPageName", "name": name}],
        }
    )


def button_patch(context) -> PagePatch:
    button = load_component_manifests()["action.button"]
    props = {
        prop["name"]: prop["default"]
        for prop in button["props"]
    }
    props["text"] = "继续"
    return PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": context.base_revision,
            "summary": "添加继续按钮",
            "operations": [
                {
                    "op": "insertNode",
                    "targetId": context.page.root.id,
                    "position": "inside",
                    "tempId": "next_button",
                    "node": {
                        "componentId": button["id"],
                        "componentVersion": button["version"],
                        "props": props,
                    },
                }
            ],
        }
    )


class MultiTaskModel(FakeAgentModel):
    def plan(self, context):
        return AgentPlan(
            intent="multiStep",
            summary="先改名，再添加按钮。",
            goal=context.instruction,
            tasks=[
                AgentTaskSpec(
                    id="rename",
                    title="修改页面名称",
                    objective="把页面改名为多任务页面。",
                    acceptance_criteria=["页面名称已更新"],
                ),
                AgentTaskSpec(
                    id="button",
                    title="添加按钮",
                    objective="在页面根节点添加一个继续按钮。",
                    depends_on=["rename"],
                    acceptance_criteria=["已添加一个按钮组件"],
                ),
            ],
        )

    def execute_task(
        self,
        context,
        plan,
        task,
        working_page,
        feedback=None,
        cancel_check=None,
    ):
        patch = (
            rename_patch(context, "多任务页面")
            if task.id == "rename"
            else button_patch(context)
        )
        return AgentTaskExecution(
            task_id=task.id,
            summary=f"完成 {task.title}",
            patch=patch,
        )


def test_execution_plan_runs_tasks_in_dependency_order_and_accumulates_patches() -> None:
    page = load_page()
    result = AgentRunService(MultiTaskModel()).run(
        AgentRequest(page=page, instruction="执行两个任务")
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.patch is None
    assert [patch.summary for patch in result.patches] == [
        "把页面改名为多任务页面",
        "添加继续按钮",
    ]
    assert [item.status for item in result.task_progress] == [
        "passed",
        "passed",
    ]
    assert result.diff is not None
    assert result.diff.page_name_changed
    assert len(result.diff.added_nodes) == 1
    assert (
        sum(step.node == "execute_task" for step in result.trace) == 2
    )
    assert result.state_version > 0

    candidate = page
    for patch in result.patches:
        applied = PagePatchApplier().apply(candidate, patch)
        assert applied.applied and applied.page is not None
        candidate = applied.page
    assert candidate.name == "多任务页面"


class OverPlannedModel(FakeAgentModel):
    def __init__(self) -> None:
        self.executed: list[str] = []

    def plan(self, context):
        return AgentPlan(
            intent="renamePage",
            summary="将页面名称改为“精简计划”。",
            goal=context.instruction,
            tasks=[
                AgentTaskSpec(
                    id="baseline",
                    title="记录基线",
                    objective="读取修改前页面。",
                    kind="read_only",
                ),
                AgentTaskSpec(
                    id="rename",
                    title="修改页面名称",
                    objective="修改页面名称。",
                    depends_on=["baseline"],
                    acceptance_criteria=["页面名称已更新"],
                ),
                AgentTaskSpec(
                    id="verify",
                    title="验证结果",
                    objective="检查页面。",
                    kind="verification",
                    depends_on=["rename"],
                ),
            ],
        )

    def execute_task(self, *args, **kwargs):
        task = args[2]
        self.executed.append(task.id)
        return super().execute_task(*args, **kwargs)


def test_non_mutation_plan_tasks_are_handled_by_gate_and_reviewer() -> None:
    model = OverPlannedModel()
    result = AgentRunService(model).run(
        AgentRequest(page=load_page(), instruction="把页面改名为精简计划")
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert model.executed == ["rename"]
    assert [item.status for item in result.task_progress] == [
        "skipped",
        "passed",
        "skipped",
    ]
    assert len(result.reviews) == 1
    assert len(result.patches) == 1


class ReviseOnceReviewerModel(FakeAgentModel):
    def __init__(self) -> None:
        self.review_calls = 0

    def review_task(self, *args, **kwargs):
        self.review_calls += 1
        if self.review_calls == 1:
            return AgentReviewDecision(
                decision="revise",
                summary="需要补充执行说明。",
                required_changes=["重新确认按钮文本。"],
            )
        return super().review_task(*args, **kwargs)


def test_reviewer_can_return_task_for_rework_before_commit() -> None:
    model = ReviseOnceReviewerModel()
    result = AgentRunService(model).run(
        AgentRequest(
            page=load_page(),
            instruction="把页面改名为返工页面",
        )
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert model.review_calls == 2
    assert result.repair_attempts == 1
    assert [review.decision for review in result.reviews] == [
        "revise",
        "pass",
    ]
    assert result.task_progress[0].attempts == 2
    assert result.task_progress[0].status == "passed"


class ReplanOnceModel(FakeAgentModel):
    def __init__(self) -> None:
        self.plan_calls = 0
        self.review_calls = 0

    def plan(self, context):
        self.plan_calls += 1
        if self.plan_calls == 1:
            return AgentPlan(
                intent="initial",
                summary="先修改标题。",
                goal=context.instruction,
                tasks=[
                    AgentTaskSpec(
                        id="rename",
                        title="修改标题",
                        objective="先修改页面名称。",
                    )
                ],
            )
        return AgentPlan(
            intent="replanned",
            summary="改为添加按钮。",
            goal=context.instruction,
            tasks=[
                AgentTaskSpec(
                    id="button",
                    title="添加按钮",
                    objective="添加一个继续按钮。",
                )
            ],
        )

    def execute_task(
        self,
        context,
        plan,
        task,
        working_page,
        feedback=None,
        cancel_check=None,
    ):
        patch = (
            button_patch(context)
            if task.id.endswith("button")
            else rename_patch(context, "不会提交")
        )
        return AgentTaskExecution(
            task_id=task.id,
            summary=f"执行 {task.title}",
            patch=patch,
        )

    def review_task(self, *args, **kwargs):
        self.review_calls += 1
        if self.review_calls == 1:
            return AgentReviewDecision(
                decision="replan",
                summary="原任务目标不合理，需要改为添加按钮。",
            )
        return AgentReviewDecision(
            decision="pass",
            summary="重规划后的任务通过。",
        )


def test_reviewer_can_request_replan_without_committing_candidate() -> None:
    model = ReplanOnceModel()
    result = AgentRunService(model).run(
        AgentRequest(page=load_page(), instruction="调整页面")
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert model.plan_calls == 2
    assert model.review_calls == 2
    assert result.replan_count == 1
    assert [item.task_id for item in result.task_progress] == [
        "r1-button"
    ]
    assert result.plan is not None
    assert result.plan.summary.startswith("第 1 次重规划")
    assert "replan_tasks" in [step.node for step in result.trace]
    assert result.patches[0].summary == "添加继续按钮"


def test_control_inbox_appends_instruction_and_replans_at_safe_point() -> None:
    delivered = False

    def controls():
        nonlocal delivered
        if delivered:
            return []
        delivered = True
        return [
            {
                "id": "1",
                "kind": "amend_instruction",
                "payload": {"instruction": "再添加一个按钮"},
            }
        ]

    result = AgentRunService(FakeAgentModel()).run(
        AgentRequest(
            page=load_page(),
            instruction="把页面改名为初稿",
        ),
        control_provider=controls,
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.replan_count == 1
    assert result.plan is not None
    assert any(
        task.id.startswith("r1-") for task in result.plan.tasks
    )
    assert result.diff is not None
    assert len(result.diff.added_nodes) == 1
    assert any(
        step.message.startswith("收到用户追加要求")
        for step in result.trace
    )


def test_page_changed_control_stops_run_without_committing_patch() -> None:
    delivered = False

    def controls():
        nonlocal delivered
        if delivered:
            return []
        delivered = True
        return [
            {
                "id": "1",
                "kind": "page_changed",
                "payload": {"revision": "sha256:" + "1" * 64},
            }
        ]

    result = AgentRunService(FakeAgentModel()).run(
        AgentRequest(
            page=load_page(),
            instruction="把页面改名为会被停止的页面",
        ),
        control_provider=controls,
    )

    assert result.status == AgentRunStatus.CANCELLED
    assert result.patches == []
    assert result.error is not None
    assert "手动修改" in result.error


def test_graph_commits_increasing_versioned_checkpoints() -> None:
    checkpoints = []

    result = AgentRunService(FakeAgentModel()).run(
        AgentRequest(
            page=load_page(),
            instruction="把页面改名为检查点页面",
        ),
        run_id="run_checkpoint_test",
        checkpoint_hook=checkpoints.append,
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    versions = [item.version for item in checkpoints]
    assert versions == sorted(versions)
    assert len(set(versions)) == len(versions)
    assert checkpoints[-1].run_id == "run_checkpoint_test"
    assert checkpoints[-1].status == "awaiting_confirmation"
    assert checkpoints[-1].plan is not None
    assert checkpoints[-1].accepted_patches == result.patches


def _flatten(node):
    return [node, *[item for child in node.children for item in _flatten(child)]]
