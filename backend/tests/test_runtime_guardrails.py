import json

import pytest

from app.agent.audit import capture_audit
from app.agent.chat_model import ChatModelAdapter
from app.agent.models import AgentModelError, AgentTimeoutError
from app.agent.runtime import runtime_timeout_guard
from app.agent.usage import capture_model_usage, summarize_model_usage
from app.schemas.agent import AgentContext
from app.schemas.page import PageDocument
from app.services.component_registry import EXAMPLE_PAGE_PATH
from app.services.page_revision import page_revision


def _context() -> AgentContext:
    page = PageDocument.model_validate(
        json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    )
    return AgentContext(
        page=page,
        instruction="改名",
        base_revision=page_revision(page),
        page_tree=[],
    )


def _submit_plan_response() -> dict:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "plan-1",
                            "type": "function",
                            "function": {
                                "name": "submit_plan",
                                "arguments": json.dumps(
                                    {
                                        "intent": "rename",
                                        "summary": "修改页面名称",
                                        "goal": "修改页面名称",
                                        "tasks": [],
                                    },
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    ],
                }
            }
        ],
        "usage": {
            "prompt_tokens": 50,
            "completion_tokens": 10,
            "total_tokens": 60,
        },
    }


def test_transient_model_failure_is_retried_and_audited() -> None:
    calls = 0

    def complete(payload):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise AgentModelError(
                "服务暂时不可用",
                code="model_http_503",
                retryable=True,
                retry_after=0,
            )
        return _submit_plan_response()

    adapter = ChatModelAdapter(
        "retry-model",
        complete,
        max_retries=1,
        retry_backoff_seconds=0,
    )
    audit_events: list[dict] = []
    with (
        capture_model_usage() as usage,
        capture_audit(audit_events.append),
    ):
        plan = adapter.plan(_context())

    assert plan.intent == "rename"
    assert calls == 2
    assert [call.status for call in usage.calls] == [
        "failed",
        "completed",
    ]
    assert [call.retry_index for call in usage.calls] == [0, 1]
    assert summarize_model_usage(usage.calls).total_tokens == 60
    model_events = [
        event
        for event in audit_events
        if event["event_type"] == "model_call"
    ]
    assert [event["status"] for event in model_events] == [
        "failed",
        "completed",
    ]


def test_runtime_deadline_stops_before_model_call() -> None:
    adapter = ChatModelAdapter(
        "timeout-model",
        lambda payload: pytest.fail("超时后不应再调用模型"),
    )
    with runtime_timeout_guard(lambda: True):
        with pytest.raises(AgentTimeoutError) as error:
            adapter.plan(_context())
    assert error.value.code == "run_timeout"
