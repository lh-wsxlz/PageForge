from __future__ import annotations

from enum import StrEnum
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.page import ContractModel, PageDocument, ValidationIssue
from app.schemas.patch import PagePatch, PatchDiff


class AgentRunStatus(StrEnum):
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    FAILED = "failed"


class AgentRequest(ContractModel):
    page: PageDocument
    instruction: str = Field(min_length=1, max_length=2000)
    selected_node_id: str | None = None


class AgentPageNodeSummary(ContractModel):
    id: str
    component_id: str
    display_name: str | None = None
    parent_id: str | None = None
    child_count: int


class AgentAssetSummary(ContractModel):
    id: str
    kind: str
    title: str
    description: str


class AgentMemorySummary(ContractModel):
    id: int
    kind: str
    content: str


class AgentContext(ContractModel):
    page: PageDocument
    instruction: str
    selected_node_id: str | None = None
    base_revision: str
    page_tree: list[AgentPageNodeSummary]
    assets: list[AgentAssetSummary] = Field(default_factory=list)
    previous_issues: list[ValidationIssue] = Field(default_factory=list)
    memories: list[AgentMemorySummary] = Field(default_factory=list)


class AgentPlan(ContractModel):
    intent: str
    summary: str
    target_node_id: str | None = None
    target_position: Literal["before", "inside", "after"] | None = None


class AgentTraceStep(ContractModel):
    node: str
    status: str
    message: str


class AgentRunResult(ContractModel):
    status: AgentRunStatus
    base_revision: str
    run_id: str | None = None
    plan: AgentPlan | None = None
    patch: PagePatch | None = None
    diff: PatchDiff | None = None
    candidate_revision: str | None = None
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    repair_attempts: int = 0
    trace: list[AgentTraceStep] = Field(default_factory=list)
    assets: list[AgentAssetSummary] = Field(default_factory=list)
    id_mappings: dict[str, str] = Field(default_factory=dict)
    error: str | None = None


class AgentRunRecord(ContractModel):
    id: str
    page_id: str | None = None
    instruction: str
    status: str
    result: AgentRunResult | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class AgentRunEvent(ContractModel):
    event: str
    data: dict[str, Any]


class AgentRunEventList(ContractModel):
    run_id: str
    events: list[AgentRunEvent] = Field(default_factory=list)


class AgentRunCancelResult(ContractModel):
    run_id: str
    status: str
