from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any


AuditSink = Callable[[dict[str, Any]], None]
_audit_sink: ContextVar[AuditSink | None] = ContextVar(
    "agent_audit_sink",
    default=None,
)


@contextmanager
def capture_audit(sink: AuditSink | None) -> Iterator[None]:
    if sink is None:
        yield
        return
    token = _audit_sink.set(sink)
    try:
        yield
    finally:
        _audit_sink.reset(token)


def emit_audit_event(
    event_type: str,
    *,
    status: str,
    summary: str,
    stage: str | None = None,
    task_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    sink = _audit_sink.get()
    if sink is None:
        return
    sink(
        {
            "event_type": event_type,
            "status": status,
            "stage": stage,
            "task_id": task_id,
            "summary": summary[:1000],
            "payload": payload or {},
        }
    )
