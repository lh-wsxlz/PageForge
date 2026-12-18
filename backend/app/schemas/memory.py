from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.page import ContractModel
from app.schemas.workspace import DEFAULT_PROJECT_ID


MemoryKind = Literal[
    "task_summary",
    "preference",
    "project_fact",
    "compressed",
]
MemorySource = Literal["user", "agent", "feedback"]


class MemoryCreateRequest(ContractModel):
    project_id: str = Field(default=DEFAULT_PROJECT_ID, max_length=80)
    kind: MemoryKind = "preference"
    content: str = Field(min_length=1, max_length=2000)
    importance: int = Field(default=3, ge=1, le=5)
    ttl_days: int | None = Field(default=None, ge=1, le=3650)
    source: MemorySource = "user"
    pinned: bool = False


class MemoryUpdateRequest(ContractModel):
    kind: MemoryKind | None = None
    content: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
    )
    importance: int | None = Field(default=None, ge=1, le=5)
    ttl_days: int | None = Field(default=None, ge=1, le=3650)
    pinned: bool | None = None


class MemoryView(ContractModel):
    id: int
    project_id: str
    kind: MemoryKind
    content: str
    source: MemorySource
    pinned: bool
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


class MemoryCompressionSource(ContractModel):
    id: int
    updated_at: datetime


class MemoryCompressionProposal(ContractModel):
    summary: str = Field(min_length=1, max_length=4000)
    source_ids: list[int] = Field(min_length=1, max_length=100)


class MemoryCompressionPreview(ContractModel):
    can_apply: bool = True
    summary: str = ""
    sources: list[MemoryCompressionSource] = Field(default_factory=list)
    remaining: int = 0
    candidate_count: int = 0
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    reason: str = ""


class MemoryCompressionApplyRequest(ContractModel):
    project_id: str = Field(default=DEFAULT_PROJECT_ID, max_length=80)
    summary: str = Field(min_length=1, max_length=4000)
    sources: list[MemoryCompressionSource] = Field(min_length=1, max_length=100)
