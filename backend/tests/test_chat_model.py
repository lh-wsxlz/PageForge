import json

import httpx
import pytest

import app.agent.chat_model as chat_model
from app.agent.chat_model import (
    ChatModelAdapter,
    _safe_error_message,
    create_agent_model,
)
from app.schemas.agent import AgentContext, AgentPlan
from app.schemas.page import PageDocument
from app.services.component_registry import EXAMPLE_PAGE_PATH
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


def tool_call(name, arguments, call_id):
    return {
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
