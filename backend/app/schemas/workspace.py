from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.integration import ApiOperationView, ScriptModuleRuntimeView
from app.schemas.page import ContractModel, PageDocument, StructuredStyle


DEFAULT_PROJECT_ID = "project_default"


class ComponentPresetAsset(ContractModel):
    id: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=40)
    component_id: str = Field(min_length=1, max_length=120)
    component_version: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=120)
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    use_cases: list[str] = Field(default_factory=list)
    props: dict[str, Any] = Field(default_factory=dict)
    style: StructuredStyle = Field(default_factory=StructuredStyle)


class DesignTokenAsset(ContractModel):
    id: str = Field(min_length=1, max_length=120)
    label: str = Field(min_length=1, max_length=120)
    category: str = Field(default="color", max_length=40)
    value: str = Field(min_length=1, max_length=300)
    version: int = Field(default=1, ge=1)


class PresetAssetSnapshot(ContractModel):
    custom_presets: list[ComponentPresetAsset] = Field(default_factory=list)
    hidden_preset_ids: list[str] = Field(default_factory=list)


class PresetSyncRequest(PresetAssetSnapshot):
    pass


class DesignTokenSyncRequest(ContractModel):
    tokens: list[DesignTokenAsset] = Field(default_factory=list)


class WorkspaceResponse(ContractModel):
    project_id: str
    page: PageDocument
    page_version: int
    page_revision: str
    custom_presets: list[ComponentPresetAsset] = Field(default_factory=list)
    hidden_preset_ids: list[str] = Field(default_factory=list)
    design_tokens: list[DesignTokenAsset] = Field(default_factory=list)
    script_modules: list[ScriptModuleRuntimeView] = Field(default_factory=list)
    api_operations: list[ApiOperationView] = Field(default_factory=list)


class PageSaveRequest(ContractModel):
    page: PageDocument
    label: str = Field(default="保存页面", max_length=160)
    create_version: bool = True


class ProjectExportRequest(ContractModel):
    page: PageDocument


class ExportCheck(ContractModel):
    code: str
    status: Literal["passed", "failed", "skipped"]
    message: str


class ExportVerificationResult(ContractModel):
    valid: bool
    build_checked: bool
    duration_ms: int = Field(default=0, ge=0)
    checks: list[ExportCheck] = Field(default_factory=list)


class PageSaveResult(ContractModel):
    page_id: str
    revision: str
    version: int
    created_version: bool


class PageVersionItem(ContractModel):
    id: int
    version: int
    revision: str
    label: str
    created_at: datetime


class PageVersionList(ContractModel):
    page_id: str
    items: list[PageVersionItem] = Field(default_factory=list)


class PageRollbackRequest(ContractModel):
    version_id: int


class ComponentVersionItem(ContractModel):
    component_id: str
    version: str
    manifest: dict[str, Any]
    compiled: bool
    created_at: datetime
