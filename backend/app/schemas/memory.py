from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.page import ContractModel
from app.schemas.workspace import DEFAULT_PROJECT_ID


MemoryKind = Literal["task_summary", "preference", "compressed"]


class MemoryCreateRequest(ContractModel):
    project_id: str = Field(default=DEFAULT_PROJECT_ID, max_length=80)
    kind: MemoryKind = "preference"
    content: str = Field(min_length=1, max_length=2000)
    importance: int = Field(default=3, ge=1, le=5)
    ttl_days: int | None = Field(default=None, ge=1, le=3650)


class MemoryView(ContractModel):
    id: int
    project_id: str
    kind: MemoryKind
    content: str
    importance: int
    hits: int
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None


class MemoryCompressionResult(ContractModel):
    compressed: int
    remaining: int
    deleted_expired: int


class MemoryCleanupResult(ContractModel):
    deleted: int
