from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from app.schemas.agent import (
    AgentModelCall,
    AgentTokenUsage,
)


@dataclass
class ModelUsageCapture:
    calls: list[AgentModelCall] = field(default_factory=list)
    sequence: int = 0
    budget_start_index: int = 0


@dataclass(frozen=True)
class ModelCallScope:
    stage: str | None = None
    task_id: str | None = None
    attempt: int | None = None


_capture: ContextVar[ModelUsageCapture | None] = ContextVar(
    "agent_model_usage_capture",
    default=None,
)
_call_scope: ContextVar[ModelCallScope | None] = ContextVar(
    "agent_model_call_scope",
    default=None,
)


@contextmanager
def capture_model_usage(
    existing: ModelUsageCapture | None = None,
) -> Iterator[ModelUsageCapture]:
    capture = existing if existing is not None else ModelUsageCapture()
    token = _capture.set(capture)
    try:
        yield capture
    finally:
        _capture.reset(token)


@contextmanager
def model_call_scope(
    *,
    stage: str | None = None,
    task_id: str | None = None,
    attempt: int | None = None,
) -> Iterator[None]:
    previous = _call_scope.get()
    scope = ModelCallScope(
        stage=stage or (previous.stage if previous else None),
        task_id=task_id or (previous.task_id if previous else None),
        attempt=attempt or (previous.attempt if previous else None),
    )
    token = _call_scope.set(scope)
    try:
        yield
    finally:
        _call_scope.reset(token)


def record_model_call(
    response: dict[str, Any] | None,
    *,
    agent: str,
    model: str,
    stage: str,
    round_index: int,
    retry_index: int = 0,
    status: str = "completed",
    error_code: str | None = None,
) -> AgentModelCall | None:
    capture = _capture.get()
    if capture is None:
        return None

    scope = _call_scope.get()
    input_tokens, output_tokens, total_tokens = _response_usage(response)
    if (
        total_tokens is None
        and input_tokens is not None
        and output_tokens is not None
    ):
        total_tokens = input_tokens + output_tokens

    capture.sequence += 1
    call = AgentModelCall(
        sequence=capture.sequence,
        agent=agent,
        stage=(scope.stage if scope and scope.stage else stage),
        model=model,
        status=status,
        task_id=scope.task_id if scope else None,
        attempt=scope.attempt if scope else None,
        round_index=round_index,
        retry_index=retry_index,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        error_code=error_code,
    )
    capture.calls.append(call)
    return call


def current_model_call_scope() -> ModelCallScope | None:
    return _call_scope.get()


def summarize_model_usage(
    calls: list[AgentModelCall],
) -> AgentTokenUsage:
    return AgentTokenUsage(
        model_calls=len(calls),
        reported_calls=sum(
            1
            for call in calls
            if any(
                value is not None
                for value in (
                    call.input_tokens,
                    call.output_tokens,
                    call.total_tokens,
                )
            )
        ),
        input_tokens=_sum_available(call.input_tokens for call in calls),
        output_tokens=_sum_available(call.output_tokens for call in calls),
        total_tokens=_sum_available(call.total_tokens for call in calls),
    )


def current_model_usage() -> AgentTokenUsage:
    capture = _capture.get()
    if capture is None:
        return AgentTokenUsage()
    # A resumed run keeps cumulative accounting for the UI and audit log,
    # while each continuation gets a fresh guardrail budget segment.
    return summarize_model_usage(capture.calls[capture.budget_start_index :])


def _response_usage(
    response: dict[str, Any] | None,
) -> tuple[int | None, int | None, int | None]:
    if not isinstance(response, dict):
        return None, None, None
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None, None, None
    input_tokens = _token_value(usage, "prompt_tokens", "input_tokens")
    output_tokens = _token_value(
        usage,
        "completion_tokens",
        "output_tokens",
    )
    total_tokens = _token_value(usage, "total_tokens")
    return input_tokens, output_tokens, total_tokens


def _token_value(
    usage: dict[str, Any],
    *names: str,
) -> int | None:
    for name in names:
        value = usage.get(name)
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and value >= 0
        ):
            return value
    return None


def _sum_available(values: Iterator[int | None]) -> int | None:
    items = [value for value in values if value is not None]
    return sum(items) if items else None
