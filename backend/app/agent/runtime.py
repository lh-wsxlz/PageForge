from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar


TimeoutCheck = Callable[[], bool]
_timeout_check: ContextVar[TimeoutCheck | None] = ContextVar(
    "agent_timeout_check",
    default=None,
)


@contextmanager
def runtime_timeout_guard(check: TimeoutCheck) -> Iterator[None]:
    token = _timeout_check.set(check)
    try:
        yield
    finally:
        _timeout_check.reset(token)


def runtime_timed_out() -> bool:
    check = _timeout_check.get()
    return bool(check and check())


def raise_if_runtime_timed_out() -> None:
    if runtime_timed_out():
        from app.agent.models import AgentTimeoutError

        raise AgentTimeoutError("本次 Agent 运行已达到总超时时间。")
