from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from app.schemas.page import (
    ActionSpec,
    ConditionSpec,
    ContractModel,
    DeferredCodeSpec,
    PageDocument,
    RepeatSpec,
    StructuredStyle,
    ValidationIssue,
)


class NodeDraft(ContractModel):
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


class InsertNodeOperation(ContractModel):
    op: Literal["insertNode"]
    target_id: str = Field(min_length=1)
    position: Literal["before", "inside", "after"]
    temp_id: str = Field(min_length=1, max_length=80)
    node: NodeDraft


class InsertModuleOperation(ContractModel):
    op: Literal["insertModule"]
    target_id: str = Field(min_length=1)
    position: Literal["before", "inside", "after"]
    temp_id: str = Field(min_length=1, max_length=80)
    module_id: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^module\.[a-z0-9][a-z0-9._-]*$",
    )
    module_version: str = Field(
        min_length=5,
        max_length=40,
        pattern=r"^\d+\.\d+\.\d+$",
    )


class RemoveNodeOperation(ContractModel):
    """Delete one node and its descendants.

    Dangling bindings and event actions are removed automatically.
    """

    op: Literal["removeNode"]
    node_id: str = Field(min_length=1)


class ClearPageContentOperation(ContractModel):
    """Remove all content while keeping the page shell.

    Clears every non-root node, page state value, binding, and event.
    """

    op: Literal["clearPageContent"]


class MoveNodeOperation(ContractModel):
    op: Literal["moveNode"]
    node_id: str = Field(min_length=1)
    target_id: str = Field(min_length=1)
    position: Literal["before", "inside", "after"]


class UpdateNodePropsOperation(ContractModel):
    op: Literal["updateNodeProps"]
    node_id: str = Field(min_length=1)
    props: dict[str, Any] = Field(min_length=1)


class UpdateNodeStyleOperation(ContractModel):
    op: Literal["updateNodeStyle"]
    node_id: str = Field(min_length=1)
    style: StructuredStyle


class SetNodeDisplayNameOperation(ContractModel):
    op: Literal["setNodeDisplayName"]
    node_id: str = Field(min_length=1)
    display_name: str | None = Field(default=None, max_length=80)


class SetComponentVersionOperation(ContractModel):
    op: Literal["setComponentVersion"]
    node_id: str = Field(min_length=1)
    component_version: str = Field(min_length=1)


class SetBindingOperation(ContractModel):
    op: Literal["setBinding"]
    node_id: str = Field(min_length=1)
    prop: str = Field(min_length=1)
    expression: str | None = None


class SetEventOperation(ContractModel):
    op: Literal["setEvent"]
    node_id: str = Field(min_length=1)
    event: str = Field(min_length=1)
    actions: list[ActionSpec]


class SetConditionOperation(ContractModel):
    op: Literal["setCondition"]
    node_id: str = Field(min_length=1)
    value: ConditionSpec | None


class SetRepeatOperation(ContractModel):
    op: Literal["setRepeat"]
    node_id: str = Field(min_length=1)
    value: RepeatSpec | None


class SetPageStateOperation(ContractModel):
    op: Literal["setPageState"]
    state: dict[str, Any] = Field(min_length=1)
    replace: bool = False


class ClearPageBehaviorsOperation(ContractModel):
    op: Literal["clearPageBehaviors"]


class SetPageNameOperation(ContractModel):
    op: Literal["setPageName"]
    name: str = Field(min_length=1, max_length=120)


PatchOperation = Annotated[
    InsertNodeOperation
    | InsertModuleOperation
    | RemoveNodeOperation
    | ClearPageContentOperation
    | MoveNodeOperation
    | UpdateNodePropsOperation
    | UpdateNodeStyleOperation
    | SetNodeDisplayNameOperation
    | SetComponentVersionOperation
    | SetBindingOperation
    | SetEventOperation
    | SetConditionOperation
    | SetRepeatOperation
    | SetPageStateOperation
    | ClearPageBehaviorsOperation
    | SetPageNameOperation,
    Field(discriminator="op"),
]


class PagePatch(ContractModel):
    patch_version: Literal[1] = 1
    base_revision: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    summary: str = Field(min_length=1, max_length=240)
    operations: list[PatchOperation] = Field(min_length=1, max_length=100)
    warnings: list[str] = Field(default_factory=list)


class PatchApplyRequest(ContractModel):
    page: PageDocument
    patch: PagePatch


class PageRevision(ContractModel):
    revision: str


class NodeChange(ContractModel):
    id: str
    component_id: str
    display_name: str | None = None


class MovedNodeChange(ContractModel):
    id: str
    from_parent_id: str | None = None
    from_index: int
    to_parent_id: str | None = None
    to_index: int


class ChangedNode(ContractModel):
    id: str
    fields: list[str]


class PatchDiff(ContractModel):
    added_nodes: list[NodeChange] = Field(default_factory=list)
    removed_nodes: list[NodeChange] = Field(default_factory=list)
    moved_nodes: list[MovedNodeChange] = Field(default_factory=list)
    changed_nodes: list[ChangedNode] = Field(default_factory=list)
    bindings_changed: list[str] = Field(default_factory=list)
    events_changed: list[str] = Field(default_factory=list)
    state_changed: bool = False
    page_name_changed: bool = False


class PatchApplyResult(ContractModel):
    applied: bool
    previous_revision: str
    revision: str | None = None
    issues: list[ValidationIssue] = Field(default_factory=list)
    page: PageDocument | None = None
    diff: PatchDiff | None = None
    id_mappings: dict[str, str] = Field(default_factory=dict)
