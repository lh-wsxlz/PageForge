import json

from app.agent.graph import AgentRunService
from app.agent.models import FakeAgentModel
from app.schemas.agent import (
    AgentMemorySummary,
    AgentRequest,
    AgentRunStatus,
)
from app.schemas.page import PageDocument
from app.schemas.patch import PagePatch
from app.services.component_registry import EXAMPLE_PAGE_PATH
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
        "plan_task",
        "generate_patch",
        "validate_patch",
    ]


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
    assert result.trace[-1].node == "plan_task"


def test_agent_service_streams_each_graph_node_then_result() -> None:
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
        "plan_task",
        "generate_patch",
        "validate_patch",
    ]
    assert events[-1][0] == "result"
    assert events[-1][1].status == AgentRunStatus.AWAITING_CONFIRMATION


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
        sum(step.node == "generate_patch" for step in result.trace) == 2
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
    assert "两次自动修复" in result.error


def _flatten(node):
    return [node, *[item for child in node.children for item in _flatten(child)]]
