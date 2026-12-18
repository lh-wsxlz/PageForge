from __future__ import annotations

from enum import StrEnum
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.page import ContractModel, PageDocument, ValidationIssue
from app.schemas.patch import PagePatch, PatchDiff
from app.schemas.changeset import (
    AgentChangeSet,
    AgentResourceSummary,
    ChangeSetResourceDraft,
)
from app.schemas.module import AgentAssetSummary, ReusableModuleCandidate


class AgentRunStatus(StrEnum):
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    NEEDS_CLARIFICATION = "needs_clarification"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentRequest(ContractModel):
    page: PageDocument
    instruction: str = Field(min_length=1, max_length=2000)
    selected_node_id: str | None = None
    conversation_id: str | None = Field(default=None, max_length=80)
    allow_clarification: bool = True


class AgentPageNodeSummary(ContractModel):
    id: str
    component_id: str
    display_name: str | None = None
    parent_id: str | None = None
    child_count: int


class AgentMemorySummary(ContractModel):
    id: int
    kind: str
    content: str


class AgentModelCall(ContractModel):
    sequence: int = Field(ge=1)
    agent: Literal[
        "planner",
        "executor",
        "reviewer",
        "component",
        "memory",
        "unknown",
    ]
    stage: str
    model: str
    status: Literal["completed", "failed"] = "completed"
    task_id: str | None = None
    attempt: int | None = Field(default=None, ge=1)
    round_index: int = Field(default=1, ge=1)
    retry_index: int = Field(default=0, ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    error_code: str | None = None


class AgentTokenUsage(ContractModel):
    model_calls: int = Field(default=0, ge=0)
    reported_calls: int = Field(default=0, ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class AgentContext(ContractModel):
    page: PageDocument
    instruction: str
    selected_node_id: str | None = None
    base_revision: str
    page_tree: list[AgentPageNodeSummary]
    allow_clarification: bool = True
    original_page: PageDocument | None = None
    assets: list[AgentAssetSummary] = Field(default_factory=list)
    previous_issues: list[ValidationIssue] = Field(default_factory=list)
    memories: list[AgentMemorySummary] = Field(default_factory=list)
    pending_resources: list[AgentResourceSummary] = Field(
        default_factory=list
    )


class AgentTaskSpec(ContractModel):
    id: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=1, max_length=120)
    objective: str = Field(min_length=1, max_length=1000)
    kind: Literal["mutation", "read_only", "verification"] = "mutation"
    depends_on: list[str] = Field(default_factory=list)
    target_node_ids: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    max_attempts: int = Field(default=3, ge=1, le=4)
    artifact_kinds: list[
        Literal["page", "component", "script", "api"]
    ] = Field(
        default_factory=lambda: ["page"],
        max_length=4,
        description=(
            "Resources this task must create or update. Include 'page' "
            "always. Include 'component' whenever the task requires "
            "changing an existing custom component's source, rendering, "
            "styles, or behavior. Page-only is sufficient when changing "
            "only the component instance's placement or page layout. Omit "
            "component/script/api when an already published exact version "
            "is reused unchanged."
        ),
    )


class AgentClarificationRequest(ContractModel):
    question: str = Field(min_length=1, max_length=500)
    assumptions: list[str] = Field(default_factory=list, max_length=5)
    allow_default_plan: bool = True


class AgentPlan(ContractModel):
    intent: str
    summary: str
    target_node_id: str | None = None
    target_position: Literal["before", "inside", "after"] | None = None
    goal: str = ""
    assumptions: list[str] = Field(default_factory=list)
    tasks: list[AgentTaskSpec] = Field(default_factory=list)
    final_acceptance_criteria: list[str] = Field(default_factory=list)
    clarification: AgentClarificationRequest | None = None


class AgentTaskExecution(ContractModel):
    task_id: str = Field(min_length=1, max_length=60)
    status: Literal["completed", "blocked"] = "completed"
    summary: str = Field(min_length=1, max_length=500)
    patch: PagePatch | None = None
    resource_drafts: list[ChangeSetResourceDraft] = Field(
        default_factory=list,
        max_length=3,
    )
    tool_rounds: int = Field(default=0, ge=0, exclude=True)


class AgentReviewDecision(ContractModel):
    decision: Literal["pass", "revise", "replan", "fail"]
    summary: str = Field(min_length=1, max_length=500)
    required_changes: list[str] = Field(default_factory=list)
    failed_criteria: list[str] = Field(default_factory=list)


class AgentTaskReview(AgentReviewDecision):
    task_id: str = Field(min_length=1, max_length=60)
    attempt: int = Field(ge=1)


class AgentTaskProgress(ContractModel):
    task_id: str = Field(min_length=1, max_length=60)
    status: Literal[
        "pending",
        "running",
        "passed",
        "revise",
        "replanned",
        "failed",
        "skipped",
    ] = "pending"
    attempts: int = Field(default=0, ge=0)
    summaries: list[str] = Field(default_factory=list)
    patches_applied: int = Field(default=0, ge=0)
    last_review: AgentReviewDecision | None = None


class AgentTraceStep(ContractModel):
    node: str
    status: str
    message: str
    agent: str | None = None
    task_id: str | None = None


class AgentChangeRisk(ContractModel):
    level: Literal["low", "high"] = "low"
    requires_confirmation: bool = False
    reasons: list[str] = Field(default_factory=list)
    existing_node_count: int = Field(default=0, ge=0)
    removed_node_count: int = Field(default=0, ge=0)
    added_node_count: int = Field(default=0, ge=0)


class AgentRunResult(ContractModel):
    status: AgentRunStatus
    base_revision: str
    run_id: str | None = None
    conversation_id: str | None = None
    plan: AgentPlan | None = None
    patch: PagePatch | None = None
    patches: list[PagePatch] = Field(default_factory=list)
    change_set: AgentChangeSet | None = None
    diff: PatchDiff | None = None
    candidate_revision: str | None = None
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    repair_attempts: int = 0
    replan_count: int = 0
    state_version: int = 0
    total_tool_rounds: int = 0
    token_usage: AgentTokenUsage = Field(default_factory=AgentTokenUsage)
    model_calls: list[AgentModelCall] = Field(default_factory=list)
    task_progress: list[AgentTaskProgress] = Field(default_factory=list)
    reviews: list[AgentTaskReview] = Field(default_factory=list)
    trace: list[AgentTraceStep] = Field(default_factory=list)
    assets: list[AgentAssetSummary] = Field(default_factory=list)
    used_assets: list[AgentAssetSummary] = Field(default_factory=list)
    reuse_candidates: list[ReusableModuleCandidate] = Field(
        default_factory=list
    )
    id_mappings: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    error_code: str | None = None
    can_resume: bool = False
    change_risk: AgentChangeRisk = Field(
        default_factory=AgentChangeRisk
    )
    duration_ms: int | None = Field(default=None, ge=0)


class AgentRunApplyRequest(ContractModel):
    confirm_high_risk: bool = False


class AgentFeedbackRequest(ContractModel):
    run_id: str = Field(min_length=1, max_length=80)
    tags: list[
        Literal[
            "roundness",
            "color",
            "layout",
            "typography",
            "interaction",
            "code",
            "other",
        ]
    ] = Field(default_factory=list, max_length=6)
    comment: str = Field(default="", max_length=1000)
    remember: bool = True
    preference: str | None = Field(default=None, max_length=1000)


class AgentFeedbackResult(ContractModel):
    saved: bool
    memory: AgentMemorySummary | None = None
    message: str


class AgentRunCheckpoint(ContractModel):
    run_id: str | None = None
    version: int = Field(ge=0)
    status: str
    base_revision: str
    request: AgentRequest | None = None
    original_page: PageDocument | None = None
    context: AgentContext | None = None
    plan: AgentPlan | None = None
    working_page: PageDocument | None = None
    current_task_id: str | None = None
    current_feedback: list[str] = Field(default_factory=list)
    task_feedback: list[str] = Field(default_factory=list)
    current_execution: AgentTaskExecution | None = None
    candidate_page: PageDocument | None = None
    gate_diff: PatchDiff | None = None
    current_id_mappings: dict[str, str] = Field(default_factory=dict)
    current_review: AgentReviewDecision | None = None
    task_progress: list[AgentTaskProgress] = Field(default_factory=list)
    accepted_patches: list[PagePatch] = Field(default_factory=list)
    accepted_resources: list[ChangeSetResourceDraft] = Field(
        default_factory=list
    )
    reviews: list[AgentTaskReview] = Field(default_factory=list)
    id_mappings: dict[str, str] = Field(default_factory=dict)
    final_diff: PatchDiff | None = None
    replan_count: int = 0
    repair_attempts: int = 0
    total_tool_rounds: int = 0
    next_action: str = ""
    resume_node: Literal[
        "build_context",
        "retrieve_assets",
        "plan_tasks",
        "validate_execution_plan",
        "select_task",
        "execute_task",
        "deterministic_gate",
        "review_task",
        "apply_review_decision",
        "replan_tasks",
        "final_validation",
    ] | None = None
    token_usage: AgentTokenUsage = Field(default_factory=AgentTokenUsage)
    model_calls: list[AgentModelCall] = Field(default_factory=list)
    trace: list[AgentTraceStep] = Field(default_factory=list)
    error: str | None = None
    error_code: str | None = None
    change_risk: AgentChangeRisk | None = None


class AgentRunRecord(ContractModel):
    id: str
    page_id: str | None = None
    instruction: str
    status: str
    result: AgentRunResult | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class AgentConversationCreateRequest(ContractModel):
    page_id: str | None = Field(default=None, max_length=80)
    title: str = Field(default="新对话", min_length=1, max_length=160)


class AgentConversationRenameRequest(ContractModel):
    title: str = Field(min_length=1, max_length=160)


class AgentConversationMessage(ContractModel):
    id: int
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    status: str | None = None
    run_id: str | None = None
    created_at: datetime


class AgentConversationSummary(ContractModel):
    id: str
    page_id: str | None = None
    title: str
    last_message: str = ""
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class AgentConversationDetail(ContractModel):
    id: str
    page_id: str | None = None
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[AgentConversationMessage] = Field(default_factory=list)


class AgentRunEvent(ContractModel):
    event: str
    data: dict[str, Any]


class AgentRunEventList(ContractModel):
    run_id: str
    events: list[AgentRunEvent] = Field(default_factory=list)


class AgentRunCancelResult(ContractModel):
    run_id: str
    status: str


class AgentRunInstructionRequest(ContractModel):
    instruction: str = Field(min_length=1, max_length=2000)


class AgentRunControlResult(ContractModel):
    run_id: str
    status: str
    message: str = ""


class AgentRunInsight(ContractModel):
    id: str
    page_id: str | None = None
    instruction: str
    status: str
    model_calls: int = 0
    total_tokens: int | None = None
    duration_ms: int | None = None
    error: str | None = None
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime


class AgentInsights(ContractModel):
    total_runs: int = 0
    awaiting_confirmation: int = 0
    applied: int = 0
    failed: int = 0
    cancelled: int = 0
    applied_rate: float = 0
    total_model_calls: int = 0
    reported_model_calls: int = 0
    total_tokens: int | None = None
    average_tokens_per_run: float | None = None
    average_duration_ms: float | None = None
    recent_runs: list[AgentRunInsight] = Field(default_factory=list)


class AgentEvaluationReportView(ContractModel):
    id: str
    model: str
    mode: str
    report: dict[str, Any]
    created_at: datetime


class AgentEvaluationCaseSummary(ContractModel):
    id: str
    category: str
    instruction: str
