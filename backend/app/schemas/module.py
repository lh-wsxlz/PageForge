from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.page import BehaviorSpec, ComponentNode, ContractModel


MODULE_ID_PATTERN = r"^module\.[a-z0-9][a-z0-9._-]*$"
SEMVER_PATTERN = r"^\d+\.\d+\.\d+$"


class AgentAssetSummary(ContractModel):
    id: str
    kind: str
    title: str
    description: str
    version: str | None = None


class ReusableModuleDefinition(ContractModel):
    root: ComponentNode
    behaviors: BehaviorSpec = Field(default_factory=BehaviorSpec)


class ReusableModuleCandidate(ReusableModuleDefinition):
    candidate_id: str = Field(min_length=1, max_length=80)
    module_id: str = Field(pattern=MODULE_ID_PATTERN, max_length=120)
    version: str = Field(default="1.0.0", pattern=SEMVER_PATTERN)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    category: str = Field(default="layout", max_length=40)
    tags: list[str] = Field(default_factory=list, max_length=12)
    node_count: int = Field(ge=1)
    estimated_tokens: int = Field(default=0, ge=0)
    source_node_ids: list[str] = Field(default_factory=list)


class ReusableModuleAsset(ReusableModuleDefinition):
    id: str = Field(pattern=MODULE_ID_PATTERN, max_length=120)
    version: str = Field(pattern=SEMVER_PATTERN)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    category: str = Field(default="layout", max_length=40)
    tags: list[str] = Field(default_factory=list, max_length=12)
    enabled: bool = True
    node_count: int = Field(ge=1)
    estimated_tokens: int = Field(default=0, ge=0)
    source_page_id: str | None = None
    source_run_id: str | None = None
    usage_count: int = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime


class ReusableModuleSummary(ContractModel):
    id: str
    version: str
    title: str
    description: str = ""
    category: str = "layout"
    tags: list[str] = Field(default_factory=list)
    enabled: bool = True
    node_count: int = Field(ge=1)
    estimated_tokens: int = Field(default=0, ge=0)
    usage_count: int = Field(default=0, ge=0)
    source_page_id: str | None = None
    source_run_id: str | None = None
    updated_at: datetime


class ReusableModuleUpdateRequest(ContractModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    tags: list[str] | None = Field(default=None, max_length=12)
    enabled: bool | None = None


class ReusableModuleSaveResult(ContractModel):
    module: ReusableModuleAsset
    created: bool
    message: str


class ReusableModuleList(ContractModel):
    items: list[ReusableModuleSummary] = Field(default_factory=list)
