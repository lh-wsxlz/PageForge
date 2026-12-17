import json

import httpx
import pytest

import app.agent.chat_model as chat_model
from app.agent.graph import AgentRunService
from app.agent.chat_model import (
    ChatModelAdapter,
    _safe_error_message,
    create_agent_model,
)
from app.agent.models import (
    AgentCancelledError,
    AgentInterruptedError,
    AgentModelError,
)
from app.agent.usage import capture_model_usage, model_call_scope
from app.schemas.agent import (
    AgentContext,
    AgentPlan,
    AgentRequest,
    AgentRunResult,
    AgentRunStatus,
    AgentTaskExecution,
    AgentTaskSpec,
)
from app.schemas.page import PageDocument
from app.services.component_registry import EXAMPLE_PAGE_PATH
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision


class ScriptedCompletions:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, payload):
        self.requests.append(payload)
        if not self.responses:
            raise AssertionError("Unexpected model request.")
        return self.responses.pop(0)


def tool_call(name, arguments, call_id, usage=None):
    response = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                }
            }
        ]
    }
    if usage is not None:
        response["usage"] = usage
    return response


def load_context() -> AgentContext:
    page = PageDocument.model_validate(
        json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    )
    revision = page_revision(page)
    return AgentContext(
        page=page,
        instruction="用现有组件做一个登录页面",
        base_revision=revision,
        page_tree=[],
    )


def test_chat_adapter_uses_component_tools_and_submits_plan():
    context = load_context()
    completions = ScriptedCompletions(
        [
            tool_call(
                "search_components",
                {"query": "button"},
                "search-1",
            ),
            tool_call(
                "submit_plan",
                {
                    "intent": "createLoginPage",
                    "summary": "使用现有表单和布局组件生成登录页。",
                },
                "plan-1",
            ),
        ]
    )
    model = ChatModelAdapter("test-model", completions)

    plan = model.plan(context)

    assert plan.intent == "createLoginPage"
    assert len(completions.requests) == 2
    tool_result = next(
        message
        for message in reversed(completions.requests[1]["messages"])
        if message["role"] == "tool"
    )
    assert tool_result["role"] == "tool"
    assert "action.button" in tool_result["content"]


def test_chat_adapter_records_token_usage_for_each_model_request():
    context = load_context()
    completions = ScriptedCompletions(
        [
            tool_call(
                "search_components",
                {"query": "button"},
                "search-1",
                usage={
                    "prompt_tokens": 120,
                    "completion_tokens": 18,
                    "total_tokens": 138,
                },
            ),
            tool_call(
                "submit_plan",
                {
                    "intent": "createLoginPage",
                    "summary": "使用现有组件生成登录页。",
                },
                "plan-1",
                usage={
                    "prompt_tokens": 140,
                    "completion_tokens": 24,
                    "total_tokens": 164,
                },
            ),
        ]
    )
    model = ChatModelAdapter("test-model", completions)

    with capture_model_usage() as usage:
        with model_call_scope(stage="plan_tasks"):
            plan = model.plan(context)

    assert plan.intent == "createLoginPage"
    assert [call.sequence for call in usage.calls] == [1, 2]
    assert [call.round_index for call in usage.calls] == [1, 2]
    assert [call.stage for call in usage.calls] == ["plan_tasks", "plan_tasks"]
    assert [call.total_tokens for call in usage.calls] == [138, 164]
    assert usage.calls[0].model == "test-model"
    assert usage.calls[0].agent == "planner"


def test_chat_adapter_records_failed_call_without_inventing_usage():
    context = load_context()

    def reject_request(payload):
        raise AgentModelError("quota exhausted")

    model = ChatModelAdapter("test-model", reject_request)

    with capture_model_usage() as usage:
        with pytest.raises(AgentModelError, match="quota exhausted"):
            model.plan(context)

    assert len(usage.calls) == 1
    call = usage.calls[0]
    assert call.status == "failed"
    assert call.input_tokens is None
    assert call.output_tokens is None
    assert call.total_tokens is None


def test_chat_adapter_submits_valid_page_patch_through_graph_contract():
    context = load_context()
    patch_payload = {
        "patchVersion": 1,
        "baseRevision": context.base_revision,
        "summary": "将页面改名为登录中心。",
        "operations": [
            {
                "op": "setPageName",
                "name": "登录中心",
            }
        ],
        "warnings": [],
    }
    completions = ScriptedCompletions(
        [
            tool_call(
                "get_style_catalog",
                {},
                "style-1",
            ),
            tool_call(
                "submit_page_patch",
                patch_payload,
                "patch-1",
            ),
        ]
    )
    model = ChatModelAdapter("test-model", completions)

    generated = model.generate_patch(
        context,
        AgentPlan(intent="renamePage", summary="将页面改名。"),
    )

    assert generated.base_revision == context.base_revision
    assert generated.operations[0].op == "setPageName"
    assert len(completions.requests) == 2
    style_result = next(
        message
        for message in reversed(completions.requests[1]["messages"])
        if message["role"] == "tool"
    )
    assert "structuredStyleSchema" in (
        style_result["content"]
    )


def test_chat_adapter_forces_submission_after_research_round_limit():
    context = load_context()
    completions = ScriptedCompletions(
        [
            tool_call(
                "search_components",
                {"query": "button"},
                "search-1",
            ),
            tool_call(
                "submit_plan",
                {
                    "intent": "createLoginPage",
                    "summary": "使用现有组件生成登录页。",
                },
                "plan-1",
            ),
        ]
    )
    model = ChatModelAdapter(
        "test-model",
        completions,
        max_tool_rounds=1,
    )

    plan = model.plan(context)

    assert plan.intent == "createLoginPage"
    final_request = completions.requests[-1]
    assert final_request["tool_choice"] == {
        "type": "function",
        "function": {"name": "submit_plan"},
    }
    assert [
        tool["function"]["name"]
        for tool in final_request["tools"]
    ] == ["submit_plan"]


def test_chat_adapter_executor_reads_working_page_and_submits_task_patch():
    context = load_context()
    task = AgentTaskSpec(
        id="rename-page",
        title="修改页面名称",
        objective="把页面改名为登录中心。",
        acceptance_criteria=["页面名称为登录中心"],
    )
    plan = AgentPlan(
        intent="renamePage",
        summary="改名",
        tasks=[task],
    )
    patch_payload = {
        "patchVersion": 1,
        "baseRevision": context.base_revision,
        "summary": "将页面改名为登录中心。",
        "operations": [
            {"op": "setPageName", "name": "登录中心"}
        ],
    }
    completions = ScriptedCompletions(
        [
            tool_call("get_page_summary", {}, "summary-1"),
            tool_call(
                "submit_task_execution",
                {
                    "taskId": task.id,
                    "status": "completed",
                    "summary": "已改名",
                    "patch": patch_payload,
                },
                "execution-1",
            ),
        ]
    )
    model = ChatModelAdapter("test-model", completions)

    execution = model.execute_task(
        context,
        plan,
        task,
        context.page,
    )

    assert execution.task_id == task.id
    assert execution.patch is not None
    assert execution.patch.operations[0].op == "setPageName"
    assert execution.tool_rounds == 2
    tool_result = next(
        message
        for message in reversed(completions.requests[1]["messages"])
        if message["role"] == "tool"
    )
    assert "nodeCount" in tool_result["content"]


def test_chat_adapter_reviewer_is_read_only_and_submits_decision():
    context = load_context()
    task = AgentTaskSpec(
        id="rename-page",
        title="修改页面名称",
        objective="改名",
        acceptance_criteria=["页面名称正确"],
    )
    plan = AgentPlan(
        intent="renamePage",
        summary="改名",
        tasks=[task],
    )
    patch = context.page.model_copy()
    executions = AgentTaskExecution(
        task_id=task.id,
        summary="已改名",
    )
    completions = ScriptedCompletions(
        [
            tool_call(
                "submit_review_decision",
                {
                    "decision": "pass",
                    "summary": "满足验收条件。",
                },
                "review-1",
            )
        ]
    )
    model = ChatModelAdapter("test-model", completions)

    decision = model.review_task(
        context,
        plan,
        task,
        context.page,
        executions,
        patch,
        None,
        [],
        1,
    )

    assert decision.decision == "pass"
    request = completions.requests[0]
    assert [
        tool["function"]["name"] for tool in request["tools"]
    ] == ["submit_review_decision"]


def test_agent_stream_persists_each_model_call_across_trace_yields():
    context = load_context()
    task_id = "rename-page"
    completions = ScriptedCompletions(
        [
            tool_call(
                "submit_plan",
                {
                    "intent": "renamePage",
                    "summary": "将页面改名为订单中心。",
                    "tasks": [
                        {
                            "id": task_id,
                            "title": "修改页面名称",
                            "objective": "将页面改名为订单中心。",
                            "acceptanceCriteria": ["页面名称为订单中心"],
                        }
                    ],
                },
                "plan-1",
                usage={
                    "prompt_tokens": 100,
                    "completion_tokens": 20,
                    "total_tokens": 120,
                },
            ),
            tool_call(
                "submit_task_execution",
                {
                    "taskId": task_id,
                    "status": "completed",
                    "summary": "已修改页面名称。",
                    "patch": {
                        "patchVersion": 1,
                        "baseRevision": context.base_revision,
                        "summary": "将页面改名为订单中心。",
                        "operations": [
                            {
                                "op": "setPageName",
                                "name": "订单中心",
                            }
                        ],
                        "warnings": [],
                    },
                },
                "execution-1",
                usage={
                    "prompt_tokens": 200,
                    "completion_tokens": 30,
                    "total_tokens": 230,
                },
            ),
            tool_call(
                "submit_review_decision",
                {
                    "decision": "pass",
                    "summary": "已满足改名验收条件。",
                },
                "review-1",
                usage={
                    "prompt_tokens": 50,
                    "completion_tokens": 10,
                    "total_tokens": 60,
                },
            ),
        ]
    )
    model = ChatModelAdapter("test-model", completions)
    checkpoints = []

    events = list(
        AgentRunService(model).stream(
            AgentRequest(
                page=context.page,
                instruction="把页面改名为订单中心",
            ),
            checkpoint_hook=checkpoints.append,
        )
    )
    result = next(
        data
        for event, data in events
        if event == "result"
    )

    assert isinstance(result, AgentRunResult)
    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert [call.stage for call in result.model_calls] == [
        "plan_tasks",
        "execute_task",
        "review_task",
    ]
    assert [call.attempt for call in result.model_calls] == [None, 1, 1]
    assert result.model_calls[1].task_id == task_id
    assert [call.total_tokens for call in result.model_calls] == [
        120,
        230,
        60,
    ]
    assert result.token_usage.model_calls == 3
    assert result.token_usage.reported_calls == 3
    assert result.token_usage.total_tokens == 410
    assert checkpoints[-1].model_calls == result.model_calls
    assert checkpoints[-1].token_usage.total_tokens == 410


def test_chat_adapter_checks_cancellation_between_tool_rounds():
    context = load_context()
    task = AgentTaskSpec(
        id="inspect",
        title="读取页面",
        objective="读取页面信息。",
        kind="read_only",
    )
    plan = AgentPlan(intent="inspect", summary="读取", tasks=[task])
    state = {"rounds": 0, "checks": 0}

    def complete(payload):
        state["rounds"] += 1
        if state["rounds"] == 1:
            return tool_call(
                "search_components",
                {"query": "button"},
                "search-1",
            )
        raise AssertionError("Cancellation must stop before the next model call.")

    def cancel_check():
        state["checks"] += 1
        return state["checks"] >= 3

    model = ChatModelAdapter("test-model", complete)

    with pytest.raises(AgentCancelledError):
        model.execute_task(
            context,
            plan,
            task,
            context.page,
            cancel_check=cancel_check,
        )
    assert state["rounds"] == 1


def test_chat_adapter_checks_control_inbox_between_tool_rounds():
    context = load_context()
    task = AgentTaskSpec(
        id="inspect",
        title="读取页面",
        objective="读取页面信息。",
        kind="read_only",
    )
    plan = AgentPlan(intent="inspect", summary="读取", tasks=[task])
    state = {"rounds": 0, "checks": 0}

    def complete(payload):
        state["rounds"] += 1
        return tool_call(
            "search_components",
            {"query": "button"},
            "search-1",
        )

    def interrupt_check():
        state["checks"] += 1
        return state["checks"] >= 3

    model = ChatModelAdapter("test-model", complete)

    with pytest.raises(AgentInterruptedError):
        model.execute_task(
            context,
            plan,
            task,
            context.page,
            interrupt_check=interrupt_check,
        )
    assert state["rounds"] == 1


def test_create_agent_model_defaults_to_fake(monkeypatch):
    for name in (
        "AGENT_MODEL_PROVIDER",
        "AGENT_MODEL_NAME",
        "OPENAI_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)

    model = create_agent_model()

    assert model.name == "fake-v1"


def test_create_agent_model_requires_model_name(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL_PROVIDER", "openai-compatible")
    monkeypatch.delenv("AGENT_MODEL_NAME", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)

    with pytest.raises(ValueError, match="AGENT_MODEL_NAME"):
        create_agent_model()


def test_create_agent_model_reads_standard_openai_environment(monkeypatch):
    captured = {}

    class CapturingClient:
        def __init__(self, base_url, api_key, timeout_seconds):
            captured["base_url"] = base_url
            captured["api_key"] = api_key
            captured["timeout_seconds"] = timeout_seconds

        def complete(self, payload):
            raise AssertionError("The configuration test must not call the API.")

    for name in (
        "AGENT_MODEL_PROVIDER",
        "AGENT_MODEL_NAME",
        "AGENT_MODEL_BASE_URL",
        "AGENT_MODEL_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_MODEL", "deepseek-v4.1-flash")
    monkeypatch.setenv(
        "OPENAI_BASE_URL",
        "https://ws-13a0yao6265rtqe9.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        chat_model,
        "HttpChatCompletionClient",
        CapturingClient,
    )

    model = create_agent_model()

    assert model.name == "chat:deepseek-v4.1-flash"
    assert captured["base_url"] == (
        "https://ws-13a0yao6265rtqe9.cn-beijing.maas.aliyuncs.com/"
        "compatible-mode/v1"
    )
    assert captured["api_key"] == "test-key"


def test_provider_error_message_is_preserved_without_response_body_dump():
    response = httpx.Response(
        403,
        json={
            "error": {
                "code": "insufficient_quota",
                "message": "Free quota exhausted.",
                "secret": "must-not-surface",
            }
        },
    )

    message = _safe_error_message(response)

    assert "insufficient_quota" in message
    assert "Free quota exhausted." in message
    assert "must-not-surface" not in message


def test_chat_adapter_generates_structured_script_draft() -> None:
    completions = ScriptedCompletions(
        [
            tool_call(
                "submit_script_module",
                {
                    "id": "script.login-validation",
                    "summary": "创建登录校验脚本",
                    "title": "登录校验",
                    "description": "校验输入。",
                    "source": (
                        "export async function run(input: "
                        "Record<string, unknown>): Promise<unknown> { "
                        "return { ok: Boolean(input.username) }; }"
                    ),
                },
                "script-draft-1",
            )
        ]
    )
    model = ChatModelAdapter("test-model", completions)

    draft = model.generate_script("校验登录输入")

    assert draft.id == "script.login-validation"
    assert draft.base_version is None
    assert "export async function run" in draft.source
    assert completions.requests[0]["tool_choice"] == {
        "type": "function",
        "function": {"name": "submit_script_module"},
    }
