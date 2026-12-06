from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


class ContractModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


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
    component: str = Field(min_length=1)
    props: dict[str, Any] = Field(default_factory=dict)
    style: dict[str, Any] = Field(default_factory=dict)
    when: ConditionSpec | None = None
    repeat: RepeatSpec | None = None
    transition: str | None = None
    children: list[ComponentNode] = Field(default_factory=list)


class ActionType(StrEnum):
    SET_STATE = "setState"
    REQUEST = "request"
    NAVIGATE = "navigate"
    SHOW_TOAST = "showToast"
    OPEN_MODAL = "openModal"
    SEQUENCE = "sequence"


class ActionSpec(ContractModel):
    type: ActionType
    params: dict[str, Any] = Field(default_factory=dict)


class BehaviorSpec(ContractModel):
    bindings: dict[str, str] = Field(default_factory=dict)
    events: dict[str, list[ActionSpec]] = Field(default_factory=dict)


class PageDocument(ContractModel):
    schema_version: int = 1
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

