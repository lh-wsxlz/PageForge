from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


class ContractModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


SafeCssValue = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=96,
        pattern=r"^[^{};<>]*$",
    ),
]


class BackgroundStyle(ContractModel):
    color: SafeCssValue | None = None


class BorderLineStyle(StrEnum):
    SOLID = "solid"
    DASHED = "dashed"
    DOTTED = "dotted"
    DOUBLE = "double"
    NONE = "none"


class BorderStyle(ContractModel):
    width: SafeCssValue | None = None
    style: BorderLineStyle | None = None
    color: SafeCssValue | None = None
    radius: SafeCssValue | None = None
    top: SafeCssValue | None = None
    right: SafeCssValue | None = None
    bottom: SafeCssValue | None = None
    left: SafeCssValue | None = None


class ShadowPreset(StrEnum):
    NONE = "none"
    XS = "xs"
    SM = "sm"
    MD = "md"
    LG = "lg"
    XL = "xl"


class ShadowStyle(ContractModel):
    preset: ShadowPreset | None = None
    x: SafeCssValue | None = None
    y: SafeCssValue | None = None
    blur: SafeCssValue | None = None
    spread: SafeCssValue | None = None
    color: SafeCssValue | None = None
    inset: bool = False


class SpacingEdges(ContractModel):
    top: SafeCssValue | None = None
    right: SafeCssValue | None = None
    bottom: SafeCssValue | None = None
    left: SafeCssValue | None = None


class SpacingStyle(ContractModel):
    margin: SpacingEdges | None = None
    padding: SpacingEdges | None = None
    gap: SafeCssValue | None = None


class TypographyStyle(ContractModel):
    color: SafeCssValue | None = None
    font_family: SafeCssValue | None = None
    font_size: SafeCssValue | None = None
    font_weight: int | str | None = None
    line_height: SafeCssValue | None = None
    letter_spacing: SafeCssValue | None = None
    align: Literal["left", "center", "right", "justify"] | None = None


class SizeStyle(ContractModel):
    width: SafeCssValue | None = None
    min_width: SafeCssValue | None = None
    max_width: SafeCssValue | None = None
    height: SafeCssValue | None = None
    min_height: SafeCssValue | None = None
    max_height: SafeCssValue | None = None
    aspect_ratio: SafeCssValue | None = None


class LayoutStyle(ContractModel):
    display: Literal["block", "flex", "grid", "inline", "inline-flex"] | None = None
    direction: Literal["row", "column"] | None = None
    align: Literal["start", "center", "end", "stretch"] | None = None
    justify: Literal[
        "start",
        "center",
        "end",
        "between",
        "around",
        "evenly",
    ] | None = None
    flex: SafeCssValue | None = None
    grow: int | None = Field(default=None, ge=0, le=100)
    shrink: int | None = Field(default=None, ge=0, le=100)
    basis: SafeCssValue | None = None
    wrap: Literal["nowrap", "wrap", "wrap-reverse"] | None = None
    grid_columns: SafeCssValue | None = None
    position: Literal["static", "relative", "absolute", "sticky"] | None = None
    top: SafeCssValue | None = None
    right: SafeCssValue | None = None
    bottom: SafeCssValue | None = None
    left: SafeCssValue | None = None
    z_index: int | None = Field(default=None, ge=-100, le=1000)
    overflow: Literal["visible", "hidden", "auto", "scroll"] | None = None


class AnimationPreset(StrEnum):
    NONE = "none"
    FADE = "fade"
    SLIDE = "slide"
    SCALE = "scale"


class AnimationStyle(ContractModel):
    preset: AnimationPreset = AnimationPreset.NONE
    duration_ms: int = Field(default=180, ge=0, le=10000)
    delay_ms: int = Field(default=0, ge=0, le=10000)
    easing: Literal[
        "linear",
        "ease",
        "ease-in",
        "ease-out",
        "ease-in-out",
    ] = "ease-out"
    iteration_count: int | Literal["infinite"] = 1


class StructuredStyle(ContractModel):
    background: BackgroundStyle | None = None
    border: BorderStyle | None = None
    shadow: ShadowStyle | None = None
    spacing: SpacingStyle | None = None
    typography: TypographyStyle | None = None
    size: SizeStyle | None = None
    layout: LayoutStyle | None = None
    opacity: float | None = Field(default=None, ge=0, le=1)
    animation: AnimationStyle | None = None


class DeferredCodeSpec(ContractModel):
    language: Literal["css", "vue", "javascript"]
    source: Literal[""] = ""
    enabled: Literal[False] = False


class ConditionSpec(ContractModel):
    operator: str
    left: str
    right: Any = None


class RepeatSpec(ContractModel):
    source: str
    item_name: str = "item"
    index_name: str = "index"


class ComponentNode(ContractModel):
    id: str = Field(min_length=1)
    component_id: str = Field(min_length=1)
    component_version: str = Field(min_length=1)
    preset_id: str | None = None
    preset_version: str | None = None
    display_name: str | None = Field(default=None, max_length=80)
    props: dict[str, Any] = Field(default_factory=dict)
    style: StructuredStyle = Field(default_factory=StructuredStyle)
    extensions: list[DeferredCodeSpec] = Field(default_factory=list)
    when: ConditionSpec | None = None
    repeat: RepeatSpec | None = None
    children: list[ComponentNode] = Field(default_factory=list)


class ActionType(StrEnum):
    SET_STATE = "setState"
    REQUEST = "request"
    RUN_SCRIPT = "runScript"
    NAVIGATE = "navigate"
    SHOW_TOAST = "showToast"
    OPEN_MODAL = "openModal"
    SEQUENCE = "sequence"
    CONDITION = "condition"


class ActionSpec(ContractModel):
    type: ActionType
    params: dict[str, Any] = Field(default_factory=dict)


class BehaviorSpec(ContractModel):
    bindings: dict[str, str] = Field(default_factory=dict)
    events: dict[str, list[ActionSpec]] = Field(default_factory=dict)


class PageDocument(ContractModel):
    schema_version: Literal[2] = 2
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    target: str = "vue3"
    state: dict[str, Any] = Field(default_factory=dict)
    root: ComponentNode
    behaviors: BehaviorSpec = Field(default_factory=BehaviorSpec)


class ValidationIssue(ContractModel):
    code: str
    path: str
    message: str


class ValidationResult(ContractModel):
    valid: bool
    issues: list[ValidationIssue]

