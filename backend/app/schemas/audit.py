from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from app.schemas.page import ContractModel


class AgentAuditEvent(ContractModel):
    id: int
    run_id: str
    sequence: int = Field(ge=1)
    event_type: str
    status: str
    stage: str | None = None
    task_id: str | None = None
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
