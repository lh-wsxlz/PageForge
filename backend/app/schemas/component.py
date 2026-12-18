from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.page import ContractModel


class ComponentPropDefinition(ContractModel):
    name: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=120)
    type: Literal[
        "string",
        "textarea",
        "number",
        "boolean",
        "color",
        "select",
        "json",
    ] = "string"
    default: Any = None
    options: list[str] | None = None


class CustomComponentManifest(ContractModel):
    id: str = Field(pattern=r"^custom\.[a-z0-9][a-z0-9._-]*$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    name: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    category: str = Field(default="custom", max_length=40)
    accepts_children: bool = False
    events: list[str] = Field(default_factory=list)
    props: list[ComponentPropDefinition] = Field(default_factory=list)
    entry_file: str = "index.vue"


class ComponentTextEdit(ContractModel):
    find: str = Field(
        min_length=1,
        max_length=40_000,
        description=(
            "Exact existing text. Include enough context to match once."
        ),
    )
    replace: str = Field(
        default="",
        max_length=40_000,
        description="Replacement text; an empty string deletes the match.",
    )
    replace_all: bool = Field(
        default=False,
        description=(
            "Set true only when every occurrence should be replaced; "
            "otherwise more than one match is rejected."
        ),
    )


class ComponentFilePatch(ContractModel):
    path: str = Field(min_length=1, max_length=220)
    content: str | None = Field(
        default=None,
        max_length=200_000,
        description=(
            "Complete file content. Use for new files or broad rewrites; "
            "existing components should normally use edits."
        ),
    )
    edits: list[ComponentTextEdit] = Field(
        default_factory=list,
        max_length=50,
        description=(
            "Localized exact find/replace operations applied to the "
            "component version named by baseVersion."
        ),
    )

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        normalized = value.replace("\\", "/").lstrip("./")
        parts = normalized.split("/")
        if (
            not normalized
            or ".." in parts
            or any(not part for part in parts)
            or not normalized.endswith((".vue", ".css", ".ts"))
        ):
            raise ValueError(
                "Component files must be relative .vue, .css, or .ts paths."
            )
        return normalized

    @model_validator(mode="after")
    def validate_write_mode(self) -> "ComponentFilePatch":
        has_content = self.content is not None
        has_edits = bool(self.edits)
        if has_content == has_edits:
            raise ValueError(
                "A component file patch must provide either full content "
                "or one or more text edits."
            )
        return self


class CodePatchRequest(ContractModel):
    base_version: str | None = None
    summary: str = Field(min_length=1, max_length=240)
    manifest: CustomComponentManifest
    files: list[ComponentFilePatch] = Field(min_length=1, max_length=20)

    @field_validator("files")
    @classmethod
    def unique_files(cls, files: list[ComponentFilePatch]) -> list[ComponentFilePatch]:
        paths = [item.path for item in files]
        if len(paths) != len(set(paths)):
            raise ValueError("Component file paths must be unique.")
        return files


class ComponentGenerationRequest(ContractModel):
    instruction: str = Field(min_length=1, max_length=2000)
    component_id: str | None = Field(default=None, max_length=120)
    base_version: str | None = Field(default=None, max_length=40)


class CodeValidationIssue(ContractModel):
    code: str
    path: str
    message: str


class CodeValidationResult(ContractModel):
    valid: bool
    compiled: bool
    preview_id: str | None = None
    issues: list[CodeValidationIssue] = Field(default_factory=list)


class CustomComponentVersionView(ContractModel):
    component_id: str
    version: str
    manifest: CustomComponentManifest
    compiled: bool
    created_at: datetime
    preview_id: str | None = None


class CustomComponentDetail(CustomComponentVersionView):
    files: list[ComponentFilePatch] = Field(default_factory=list)


class CodePatchResult(ContractModel):
    saved: bool
    validation: CodeValidationResult
    component: CustomComponentVersionView | None = None


class ComponentDeleteResult(ContractModel):
    component_id: str
    deleted: bool
