from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.component import (
    ComponentFilePatch,
    ComponentPropDefinition,
    CustomComponentManifest,
)
from app.schemas.integration import (
    API_ID_PATTERN,
    SCRIPT_ID_PATTERN,
    _validate_api_path,
    _validate_public_headers,
)
from app.schemas.page import ContractModel, PageDocument, ValidationIssue
from app.schemas.patch import PagePatch, PatchDiff
from app.schemas.module import (
    AgentAssetSummary,
    ReusableModuleCandidate,
)


DRAFT_KEY_PATTERN = r"^[a-z][a-z0-9._-]{0,59}$"
SEMVER_PATTERN = r"^\d+\.\d+\.\d+$"


def draft_reference(key: str) -> str:
    return f"draft:{key}"


class ComponentResourceDraft(ContractModel):
    key: str = Field(pattern=DRAFT_KEY_PATTERN)
    kind: Literal["component"] = "component"
    id: str = Field(
        pattern=r"^custom\.[a-z0-9][a-z0-9._-]*$",
        max_length=120,
    )
    mode: Literal["create", "update"] = "create"
    base_version: str | None = Field(
        default=None,
        pattern=SEMVER_PATTERN,
    )
    summary: str = Field(min_length=1, max_length=240)
    name: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    category: str = Field(default="custom", max_length=40)
    accepts_children: bool = False
    events: list[str] = Field(default_factory=list)
    props: list[ComponentPropDefinition] = Field(default_factory=list)
    entry_file: str = "index.vue"
    files: list[ComponentFilePatch] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_mode(self) -> "ComponentResourceDraft":
        if self.mode == "create" and self.base_version is not None:
            raise ValueError("新建组件不能指定 baseVersion。")
        if self.mode == "update" and self.base_version is None:
            raise ValueError("更新组件必须指定 baseVersion。")
        return self

    def manifest_for_version(self, version: str) -> CustomComponentManifest:
        return CustomComponentManifest(
            id=self.id,
            version=version,
            name=self.name,
            title=self.title,
            description=self.description,
            category=self.category,
            accepts_children=self.accepts_children,
            events=self.events,
            props=self.props,
            entry_file=self.entry_file,
        )


class ScriptResourceDraft(ContractModel):
    key: str = Field(pattern=DRAFT_KEY_PATTERN)
    kind: Literal["script"] = "script"
    id: str = Field(pattern=SCRIPT_ID_PATTERN, max_length=120)
    mode: Literal["create", "update"] = "create"
    base_version: str | None = Field(
        default=None,
        pattern=SEMVER_PATTERN,
    )
    summary: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    source: str = Field(min_length=1, max_length=120_000)

    @model_validator(mode="after")
    def validate_mode(self) -> "ScriptResourceDraft":
        if self.mode == "create" and self.base_version is not None:
            raise ValueError("新建脚本不能指定 baseVersion。")
        if self.mode == "update" and self.base_version is None:
            raise ValueError("更新脚本必须指定 baseVersion。")
        return self


class ApiResourceDraft(ContractModel):
    key: str = Field(pattern=DRAFT_KEY_PATTERN)
    kind: Literal["api"] = "api"
    id: str = Field(pattern=API_ID_PATTERN, max_length=120)
    mode: Literal["create", "update"] = "create"
    base_version: str | None = Field(
        default=None,
        pattern=SEMVER_PATTERN,
    )
    summary: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(min_length=1, max_length=500)
    auth_mode: Literal["none", "cookie", "bearer"] = "none"
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_ms: int = Field(default=15_000, ge=500, le=60_000)
    response_mode: Literal["json", "text"] = "json"

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        return _validate_api_path(value)

    @field_validator("headers")
    @classmethod
    def validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_public_headers(value)

    @model_validator(mode="after")
    def validate_mode(self) -> "ApiResourceDraft":
        if self.mode == "create" and self.base_version is not None:
            raise ValueError("新建接口不能指定 baseVersion。")
        if self.mode == "update" and self.base_version is None:
            raise ValueError("更新接口必须指定 baseVersion。")
        return self


ChangeSetResourceDraft = Annotated[
    ComponentResourceDraft | ScriptResourceDraft | ApiResourceDraft,
    Field(discriminator="kind"),
]


class AgentResourceSummary(ContractModel):
    key: str
    kind: Literal["component", "script", "api"]
    id: str
    mode: Literal["create", "update"]
    base_version: str | None = None
    title: str
    summary: str
    reference: str
    contract: dict[str, Any] = Field(default_factory=dict)


class AgentChangeSet(ContractModel):
    change_set_version: Literal[1] = 1
    base_revision: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    summary: str = Field(min_length=1, max_length=500)
    page_patches: list[PagePatch] = Field(min_length=1, max_length=8)
    resource_drafts: list[ChangeSetResourceDraft] = Field(
        default_factory=list,
        max_length=3,
    )

    @model_validator(mode="after")
    def validate_change_set(self) -> "AgentChangeSet":
        keys = [item.key for item in self.resource_drafts]
        if len(keys) != len(set(keys)):
            raise ValueError("ChangeSet 中的资源草稿 key 必须唯一。")
        resource_refs = [(item.kind, item.id) for item in self.resource_drafts]
        if len(resource_refs) != len(set(resource_refs)):
            raise ValueError("ChangeSet 不能重复声明同一资源。")
        kinds = [item.kind for item in self.resource_drafts]
        if len(kinds) != len(set(kinds)):
            raise ValueError("首版 ChangeSet 每种资源最多声明一个草稿。")
        return self


class ChangeSetResourcePreview(ContractModel):
    key: str
    kind: Literal["component", "script", "api"]
    id: str
    mode: Literal["create", "update"]
    base_version: str | None = None
    planned_version: str | None = None
    title: str
    summary: str
    valid: bool = True
    issues: list[ValidationIssue] = Field(default_factory=list)


class AgentChangeSetPreview(ContractModel):
    run_id: str
    base_revision: str
    summary: str
    resources: list[ChangeSetResourcePreview] = Field(default_factory=list)
    page_patch_count: int = 0
    valid: bool = True
    issues: list[ValidationIssue] = Field(default_factory=list)


class ChangeSetApplyResult(ContractModel):
    applied: bool
    previous_revision: str
    revision: str | None = None
    issues: list[ValidationIssue] = Field(default_factory=list)
    page: PageDocument | None = None
    diff: PatchDiff | None = None
    id_mappings: dict[str, str] = Field(default_factory=dict)
    resource_versions: dict[str, str] = Field(default_factory=dict)
    used_assets: list[AgentAssetSummary] = Field(default_factory=list)
    reuse_candidates: list[ReusableModuleCandidate] = Field(
        default_factory=list
    )


class PreparedChangeSetResource(ContractModel):
    draft: ChangeSetResourceDraft
    compiled_source: str | None = None
    preview_id: str | None = None


class ChangeSetTransactionResult(ContractModel):
    applied: bool
    previous_revision: str
    revision: str | None = None
    page: PageDocument | None = None
    issues: list[ValidationIssue] = Field(default_factory=list)
    resource_versions: dict[str, str] = Field(default_factory=dict)
