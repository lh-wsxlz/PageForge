from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

from app.schemas.page import (
    ComponentNode,
    PageDocument,
    StructuredStyle,
    ValidationIssue,
)
from app.schemas.module import ReusableModuleAsset
from app.schemas.patch import (
    ChangedNode,
    ClearPageBehaviorsOperation,
    ClearPageContentOperation,
    InsertModuleOperation,
    InsertNodeOperation,
    MoveNodeOperation,
    MovedNodeChange,
    NodeChange,
    NodeDraft,
    PagePatch,
    PatchApplyResult,
    PatchDiff,
    RemoveNodeOperation,
    SetBindingOperation,
    SetComponentVersionOperation,
    SetConditionOperation,
    SetEventOperation,
    SetNodeDisplayNameOperation,
    SetPageNameOperation,
    SetPageStateOperation,
    SetRepeatOperation,
    UpdateNodePropsOperation,
    UpdateNodeStyleOperation,
)
from app.services.live_assets import (
    RuntimeAssetCatalog,
    runtime_asset_catalog,
)
from app.services.page_revision import page_revision
from app.services.page_validator import PageValidator
from app.services.reusable_modules import expand_module_definition


class PatchOperationError(Exception):
    def __init__(self, code: str, path: str, message: str) -> None:
        super().__init__(message)
        self.issue = ValidationIssue(code=code, path=path, message=message)


def _location(
    node: ComponentNode,
    target_id: str,
    parent: ComponentNode | None = None,
    index: int = 0,
) -> tuple[ComponentNode, ComponentNode | None, int] | None:
    if node.id == target_id:
        return node, parent, index
    for child_index, child in enumerate(node.children):
        found = _location(child, target_id, node, child_index)
        if found:
            return found
    return None


def _contains(node: ComponentNode, target_id: str) -> bool:
    return node.id == target_id or any(
        _contains(child, target_id) for child in node.children
    )


def _walk(
    node: ComponentNode,
    parent: ComponentNode | None = None,
    index: int = 0,
) -> list[tuple[ComponentNode, ComponentNode | None, int]]:
    items = [(node, parent, index)]
    for child_index, child in enumerate(node.children):
        items.extend(_walk(child, node, child_index))
    return items


def _deep_merge(
    target: dict[str, object],
    patch: dict[str, object],
) -> dict[str, object]:
    result = deepcopy(target)
    for key, value in patch.items():
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = _deep_merge(current, value)
        else:
            result[key] = deepcopy(value)
    return result


class PagePatchApplier:
    def __init__(self) -> None:
        self._validator = PageValidator()

    def apply(
        self,
        page: PageDocument,
        patch: PagePatch,
        catalog: RuntimeAssetCatalog | None = None,
    ) -> PatchApplyResult:
        assets = catalog or runtime_asset_catalog()
        manifests = assets.components
        previous_revision = page_revision(page)
        if patch.base_revision != previous_revision:
            return self._failed(
                previous_revision,
                "stale_revision",
                "patch.baseRevision",
                "The page changed after the patch was generated.",
            )

        candidate = page.model_copy(deep=True)
        aliases: dict[str, str] = {}
        id_mappings: dict[str, str] = {}

        try:
            for index, operation in enumerate(patch.operations):
                self._apply_operation(
                    candidate,
                    operation,
                    aliases,
                    id_mappings,
                    f"operations[{index}]",
                    assets,
                )
        except PatchOperationError as error:
            return self._failed(previous_revision, issue=error.issue)

        validation = self._validator.validate(candidate, assets)
        if not validation.valid:
            return PatchApplyResult(
                applied=False,
                previous_revision=previous_revision,
                issues=validation.issues,
            )

        revision = page_revision(candidate)
        return PatchApplyResult(
            applied=True,
            previous_revision=previous_revision,
            revision=revision,
            page=candidate,
            diff=self._diff(page, candidate),
            id_mappings=id_mappings,
        )

    def diff(
        self,
        before: PageDocument,
        after: PageDocument,
    ) -> PatchDiff:
        return self._diff(before, after)

    def _apply_operation(
        self,
        page: PageDocument,
        operation: object,
        aliases: dict[str, str],
        id_mappings: dict[str, str],
        path: str,
        assets: RuntimeAssetCatalog,
    ) -> None:
        manifests = assets.components
        if isinstance(operation, InsertNodeOperation):
            self._insert_node(
                page,
                operation,
                aliases,
                id_mappings,
                path,
                manifests,
            )
        elif isinstance(operation, InsertModuleOperation):
            self._insert_module(
                page,
                operation,
                aliases,
                id_mappings,
                path,
                assets,
            )
        elif isinstance(operation, RemoveNodeOperation):
            node_id = self._resolve(operation.node_id, aliases)
            if node_id == page.root.id:
                self._error("root_removal_not_allowed", f"{path}.nodeId")
            location = _location(page.root, node_id)
            if location is None or location[1] is None:
                self._error("node_not_found", f"{path}.nodeId")
            assert location is not None and location[1] is not None
            self._remove_node_behaviors(page, location[0])
            del location[1].children[location[2]]
        elif isinstance(operation, ClearPageContentOperation):
            page.root.children.clear()
            page.state.clear()
            page.behaviors.bindings.clear()
            page.behaviors.events.clear()
        elif isinstance(operation, MoveNodeOperation):
            self._move_node(page, operation, aliases, path, manifests)
        elif isinstance(operation, UpdateNodePropsOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            node.props.update(deepcopy(operation.props))
        elif isinstance(operation, UpdateNodeStyleOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            current = node.style.model_dump(by_alias=True)
            patched = operation.style.model_dump(
                by_alias=True,
                exclude_unset=True,
            )
            node.style = StructuredStyle.model_validate(
                _deep_merge(current, patched)
            )
        elif isinstance(operation, SetNodeDisplayNameOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            node.display_name = operation.display_name
        elif isinstance(operation, SetComponentVersionOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            node.component_version = operation.component_version
        elif isinstance(operation, SetBindingOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            key = f"{node.id}.{operation.prop}"
            if operation.expression is None:
                page.behaviors.bindings.pop(key, None)
            else:
                page.behaviors.bindings[key] = operation.expression
        elif isinstance(operation, SetEventOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            key = f"{node.id}.{operation.event}"
            if operation.actions:
                page.behaviors.events[key] = deepcopy(operation.actions)
            else:
                page.behaviors.events.pop(key, None)
        elif isinstance(operation, SetConditionOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            node.when = deepcopy(operation.value)
        elif isinstance(operation, SetRepeatOperation):
            node = self._node(page, operation.node_id, aliases, f"{path}.nodeId")
            node.repeat = deepcopy(operation.value)
        elif isinstance(operation, SetPageStateOperation):
            if operation.replace:
                page.state = deepcopy(operation.state)
            else:
                page.state.update(deepcopy(operation.state))
        elif isinstance(operation, ClearPageBehaviorsOperation):
            page.behaviors.bindings.clear()
            page.behaviors.events.clear()
        elif isinstance(operation, SetPageNameOperation):
            page.name = operation.name
        else:
            self._error("unsupported_operation", path)

    @staticmethod
    def _remove_node_behaviors(
        page: PageDocument,
        node: ComponentNode,
    ) -> None:
        removed_ids = {item[0].id for item in _walk(node)}
        for key in list(page.behaviors.bindings):
            if key.partition(".")[0] in removed_ids:
                del page.behaviors.bindings[key]
        for key in list(page.behaviors.events):
            if key.partition(".")[0] in removed_ids:
                del page.behaviors.events[key]

    def _insert_node(
        self,
        page: PageDocument,
        operation: InsertNodeOperation,
        aliases: dict[str, str],
        id_mappings: dict[str, str],
        path: str,
        manifests: dict[str, dict[str, Any]],
    ) -> None:
        temp_key = self._alias_key(operation.temp_id)
        if temp_key in aliases or _location(page.root, temp_key):
            self._error("duplicate_temp_id", f"{path}.tempId")

        target_id = self._resolve(operation.target_id, aliases)
        target = self._node(page, target_id, aliases, f"{path}.targetId")
        if operation.position == "inside":
            manifest = manifests.get(target.component_id)
            if manifest is None:
                self._error("unknown_component", f"{path}.targetId")
            assert manifest is not None
            if not manifest["acceptsChildren"]:
                self._error(
                    "target_does_not_accept_children",
                    f"{path}.targetId",
                )
        else:
            location = _location(page.root, target_id)
            if location is None or location[1] is None:
                self._error("invalid_insert_target", f"{path}.targetId")

        if operation.node.component_id == "layout.page":
            self._error(
                "root_component_not_insertable",
                f"{path}.node.componentId",
            )
        if operation.node.component_id not in manifests:
            self._error("unknown_component", f"{path}.node.componentId")
        active_manifest = manifests[operation.node.component_id]
        if operation.node.component_version != active_manifest["version"]:
            self._error(
                "unsupported_component_version",
                f"{path}.node.componentVersion",
                (
                    f"New nodes must use active component version "
                    f"'{active_manifest['version']}'."
                ),
            )

        node = self._node_from_draft(page, operation.node)
        target_location = _location(page.root, target_id)
        assert target_location is not None
        if operation.position == "inside":
            target.children.append(node)
        else:
            parent = target_location[1]
            assert parent is not None
            index = (
                target_location[2]
                if operation.position == "before"
                else target_location[2] + 1
            )
            parent.children.insert(index, node)
        aliases[temp_key] = node.id
        id_mappings[operation.temp_id] = node.id

    def _insert_module(
        self,
        page: PageDocument,
        operation: InsertModuleOperation,
        aliases: dict[str, str],
        id_mappings: dict[str, str],
        path: str,
        assets: RuntimeAssetCatalog,
    ) -> None:
        temp_key = self._alias_key(operation.temp_id)
        if temp_key in aliases or _location(page.root, temp_key):
            self._error("duplicate_temp_id", f"{path}.tempId")

        module_data = assets.modules.get(
            (operation.module_id, operation.module_version)
        )
        if module_data is None:
            self._error(
                "unknown_module",
                f"{path}.moduleId",
                (
                    "Reusable module is not available at the requested "
                    f"exact version: {operation.module_id}@"
                    f"{operation.module_version}."
                ),
            )
        assert module_data is not None
        module = ReusableModuleAsset.model_validate(module_data)
        if not module.enabled:
            self._error(
                "module_disabled",
                f"{path}.moduleId",
                "Reusable module is disabled.",
            )
        if module.root.component_id == "layout.page":
            self._error(
                "root_component_not_insertable",
                f"{path}.moduleId",
            )

        target_id = self._resolve(operation.target_id, aliases)
        target = self._node(
            page,
            target_id,
            aliases,
            f"{path}.targetId",
        )
        if operation.position == "inside":
            manifest = assets.components.get(target.component_id)
            if manifest is None or not manifest["acceptsChildren"]:
                self._error(
                    "target_does_not_accept_children",
                    f"{path}.targetId",
                )
        else:
            location = _location(page.root, target_id)
            if location is None or location[1] is None:
                self._error("invalid_insert_target", f"{path}.targetId")

        for node, _, _ in _walk(module.root):
            if (
                node.component_id,
                node.component_version,
            ) not in assets.component_versions:
                self._error(
                    "unknown_component",
                    f"{path}.moduleId",
                    (
                        "Reusable module references an unavailable "
                        f"component version: {node.component_id}@"
                        f"{node.component_version}."
                    ),
                )

        expanded, behaviors = expand_module_definition(module, page)
        target_location = _location(page.root, target_id)
        assert target_location is not None
        if operation.position == "inside":
            target.children.append(expanded)
        else:
            parent = target_location[1]
            assert parent is not None
            insert_index = (
                target_location[2]
                if operation.position == "before"
                else target_location[2] + 1
            )
            parent.children.insert(insert_index, expanded)

        page.behaviors.bindings.update(behaviors.bindings)
        page.behaviors.events.update(behaviors.events)
        aliases[temp_key] = expanded.id
        id_mappings[operation.temp_id] = expanded.id

    def _move_node(
        self,
        page: PageDocument,
        operation: MoveNodeOperation,
        aliases: dict[str, str],
        path: str,
        manifests: dict[str, dict[str, Any]],
    ) -> None:
        node_id = self._resolve(operation.node_id, aliases)
        target_id = self._resolve(operation.target_id, aliases)
        if node_id == page.root.id:
            self._error("root_move_not_allowed", f"{path}.nodeId")
        if node_id == target_id:
            self._error("self_move_not_allowed", f"{path}.targetId")

        source = _location(page.root, node_id)
        target = _location(page.root, target_id)
        if source is None or source[1] is None:
            self._error("node_not_found", f"{path}.nodeId")
        if target is None:
            self._error("node_not_found", f"{path}.targetId")
        assert source is not None and source[1] is not None
        assert target is not None
        if _contains(source[0], target_id):
            self._error("move_into_descendant", f"{path}.targetId")

        if operation.position == "inside":
            manifest = manifests.get(target[0].component_id)
            if manifest is None or not manifest["acceptsChildren"]:
                self._error("target_does_not_accept_children", f"{path}.targetId")
        elif target[1] is None:
            self._error("invalid_move_target", f"{path}.targetId")

        source_parent = source[1]
        same_parent = source_parent is target[1]
        source_node = source[0]
        del source_parent.children[source[2]]

        if operation.position == "inside":
            target[0].children.append(source_node)
            return

        parent = target[1]
        assert parent is not None
        insert_index = target[2]
        if same_parent and source[2] < target[2]:
            insert_index -= 1
        if operation.position == "after":
            insert_index += 1
        parent.children.insert(insert_index, source_node)

    def _node_from_draft(
        self,
        page: PageDocument,
        draft: NodeDraft,
    ) -> ComponentNode:
        existing_ids = {item[0].id for item in _walk(page.root)}
        short_name = draft.component_id.rsplit(".", maxsplit=1)[-1]
        while True:
            node_id = f"{short_name}_{uuid4().hex[:8]}"
            if node_id not in existing_ids:
                break
        return ComponentNode(
            id=node_id,
            component_id=draft.component_id,
            component_version=draft.component_version,
            preset_id=draft.preset_id,
            preset_version=draft.preset_version,
            display_name=draft.display_name,
            props=deepcopy(draft.props),
            style=draft.style.model_copy(deep=True),
            extensions=deepcopy(draft.extensions),
            when=draft.when.model_copy(deep=True) if draft.when else None,
            repeat=draft.repeat.model_copy(deep=True) if draft.repeat else None,
        )

    def _node(
        self,
        page: PageDocument,
        node_id: str,
        aliases: dict[str, str],
        path: str,
    ) -> ComponentNode:
        resolved = self._resolve(node_id, aliases)
        location = _location(page.root, resolved)
        if location is None:
            self._error("node_not_found", path)
        assert location is not None
        return location[0]

    @staticmethod
    def _alias_key(token: str) -> str:
        return token[1:] if token.startswith("$") else token

    def _resolve(self, token: str, aliases: dict[str, str]) -> str:
        return aliases.get(self._alias_key(token), token)

    def _error(self, code: str, path: str, message: str | None = None) -> None:
        raise PatchOperationError(
            code,
            path,
            message or code.replace("_", " ").capitalize() + ".",
        )

    def _failed(
        self,
        previous_revision: str,
        code: str | None = None,
        path: str = "",
        message: str = "",
        issue: ValidationIssue | None = None,
    ) -> PatchApplyResult:
        issue = issue or ValidationIssue(
            code=code or "patch_failed",
            path=path,
            message=message,
        )
        return PatchApplyResult(
            applied=False,
            previous_revision=previous_revision,
            issues=[issue],
        )

    def _diff(
        self,
        before: PageDocument,
        after: PageDocument,
    ) -> PatchDiff:
        before_nodes = {
            node.id: (node, parent, index)
            for node, parent, index in _walk(before.root)
        }
        after_nodes = {
            node.id: (node, parent, index)
            for node, parent, index in _walk(after.root)
        }
        before_ids = set(before_nodes)
        after_ids = set(after_nodes)

        added = [
            NodeChange(
                id=node.id,
                component_id=node.component_id,
                display_name=node.display_name,
            )
            for node_id, (node, _, _) in after_nodes.items()
            if node_id not in before_ids
        ]
        removed = [
            NodeChange(
                id=node.id,
                component_id=node.component_id,
                display_name=node.display_name,
            )
            for node_id, (node, _, _) in before_nodes.items()
            if node_id not in after_ids
        ]
        moved: list[MovedNodeChange] = []
        changed: list[ChangedNode] = []

        node_fields = (
            "component_id",
            "component_version",
            "preset_id",
            "preset_version",
            "display_name",
            "props",
            "style",
            "extensions",
            "when",
            "repeat",
        )
        for node_id in before_ids & after_ids:
            before_node, before_parent, before_index = before_nodes[node_id]
            after_node, after_parent, after_index = after_nodes[node_id]
            if (
                before_parent.id if before_parent else None
            ) != (
                after_parent.id if after_parent else None
            ) or before_index != after_index:
                moved.append(
                    MovedNodeChange(
                        id=node_id,
                        from_parent_id=before_parent.id if before_parent else None,
                        from_index=before_index,
                        to_parent_id=after_parent.id if after_parent else None,
                        to_index=after_index,
                    )
                )

            before_data = before_node.model_dump()
            after_data = after_node.model_dump()
            fields = [
                field
                for field in node_fields
                if before_data[field] != after_data[field]
            ]
            if fields:
                changed.append(ChangedNode(id=node_id, fields=fields))

        binding_keys = set(before.behaviors.bindings) | set(
            after.behaviors.bindings
        )
        event_keys = set(before.behaviors.events) | set(after.behaviors.events)
        return PatchDiff(
            added_nodes=added,
            removed_nodes=removed,
            moved_nodes=moved,
            changed_nodes=changed,
            bindings_changed=sorted(
                key
                for key in binding_keys
                if before.behaviors.bindings.get(key)
                != after.behaviors.bindings.get(key)
            ),
            events_changed=sorted(
                key
                for key in event_keys
                if before.behaviors.events.get(key)
                != after.behaviors.events.get(key)
            ),
            state_changed=before.state != after.state,
            page_name_changed=before.name != after.name,
        )
