import json

import pytest

from app.agent.chat_model import ChatModelAdapter, create_agent_model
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


def test_create_agent_model_defaults_to_fake(monkeypatch):
    monkeypatch.delenv("AGENT_MODEL_PROVIDER", raising=False)

    model = create_agent_model()

    assert model.name == "fake-v1"


def test_create_agent_model_requires_model_name(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL_PROVIDER", "openai-compatible")
    monkeypatch.delenv("AGENT_MODEL_NAME", raising=False)

    with pytest.raises(ValueError, match="AGENT_MODEL_NAME"):
        create_agent_model()
