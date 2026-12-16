from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.schemas.page import (
    ComponentNode,
    PageDocument,
    ValidationIssue,
    ValidationResult,
)
from app.services.component_registry import (
    load_component_manifests,
)
from app.services.live_assets import runtime_components, runtime_presets


def walk_nodes(node: ComponentNode, path: str = "root") -> Iterator[tuple[str, ComponentNode]]:
    yield path, node
    for index, child in enumerate(node.children):
        yield from walk_nodes(child, f"{path}.children[{index}]")


class PageValidator:
    def __init__(self) -> None:
        self._static_manifests = load_component_manifests()

    def validate(self, page: PageDocument) -> ValidationResult:
        issues: list[ValidationIssue] = []
        nodes: dict[str, ComponentNode] = {}
        manifests = runtime_components()
        presets = {
            preset["id"]: preset
            for preset in runtime_presets()
        }

        if page.target != "vue3":
            issues.append(
                ValidationIssue(
                    code="unsupported_target",
                    path="target",
                    message="Only the vue3 target is supported.",
                )
            )

        if page.root.component_id != "layout.page":
            issues.append(
                ValidationIssue(
                    code="invalid_root",
                    path="root",
                    message="The page root component must be layout.page.",
                )
            )

        for path, node in walk_nodes(page.root):
            if node.id in nodes:
                issues.append(
                    ValidationIssue(
                        code="duplicate_node_id",
                        path=f"{path}.id",
                        message=f"Node id '{node.id}' is already used in this page.",
                    )
                )
            else:
                nodes[node.id] = node

            manifest = manifests.get(node.component_id)
            if manifest is None:
                issues.append(
                    ValidationIssue(
                        code="unknown_component",
                        path=f"{path}.componentId",
                        message=(
                            f"Component '{node.component_id}' is not registered."
                        ),
                    )
                )
                continue

            if node.component_version != manifest["version"]:
                issues.append(
                    ValidationIssue(
                        code="unsupported_component_version",
                        path=f"{path}.componentVersion",
                        message=(
                            f"Component '{node.component_id}' requires version "
                            f"'{manifest['version']}', received "
                            f"'{node.component_version}'."
                        ),
                    )
                )

            if node.children and not manifest["acceptsChildren"]:
                issues.append(
                    ValidationIssue(
                        code="children_not_allowed",
                        path=f"{path}.children",
                        message=(
                            f"Component '{node.component_id}' does not accept "
                            "children."
                        ),
                    )
                )

            self._validate_props(node, path, manifest, issues)
            self._validate_preset(node, path, presets, issues)

        for binding_key in page.behaviors.bindings:
            node_id, separator, prop_name = binding_key.partition(".")
            path = f"behaviors.bindings['{binding_key}']"
            if not separator or not node_id or not prop_name:
                issues.append(
                    ValidationIssue(
                        code="invalid_binding_key",
                        path=path,
                        message=(
                            "Binding keys must use the "
                            "'<nodeId>.<propName>' format."
                        ),
                    )
                )
                continue

            node = nodes.get(node_id)
            if node is None:
                issues.append(
                    ValidationIssue(
                        code="binding_node_missing",
                        path=path,
                        message=f"Binding node '{node_id}' does not exist.",
                    )
                )
                continue

            manifest = manifests.get(node.component_id, {})
            prop_names = {
                prop["name"] for prop in manifest.get("props", [])
            }
            if prop_name not in prop_names:
                issues.append(
                    ValidationIssue(
                        code="unsupported_binding_prop",
                        path=path,
                        message=(
                            f"Component '{node.component_id}' does not expose "
                            f"the '{prop_name}' property."
                        ),
                    )
                )

        for event_key in page.behaviors.events:
            node_id, separator, event_name = event_key.partition(".")
            path = f"behaviors.events['{event_key}']"
            if not separator or not node_id or not event_name:
                issues.append(
                    ValidationIssue(
                        code="invalid_event_key",
                        path=path,
                        message="Event keys must use the '<nodeId>.<eventName>' format.",
                    )
                )
                continue

            node = nodes.get(node_id)
            if node is None:
                issues.append(
                    ValidationIssue(
                        code="event_node_missing",
                        path=path,
                        message=f"Event target node '{node_id}' does not exist.",
                    )
                )
                continue

            manifest = manifests.get(node.component_id, {})
            if event_name not in manifest.get("events", []):
                issues.append(
                    ValidationIssue(
                        code="unsupported_event",
                        path=path,
                        message=(
                            f"Component '{node.component_id}' does not expose "
                            f"the '{event_name}' event."
                        ),
                    )
                )

        return ValidationResult(valid=not issues, issues=issues)

    def _validate_props(
        self,
        node: ComponentNode,
        path: str,
        manifest: dict[str, Any],
        issues: list[ValidationIssue],
    ) -> None:
        definitions = {
            prop["name"]: prop
            for prop in manifest.get("props", [])
        }
        for prop_name, value in node.props.items():
            definition = definitions.get(prop_name)
            if definition is None:
                issues.append(
                    ValidationIssue(
                        code="unsupported_prop",
                        path=f"{path}.props.{prop_name}",
                        message=(
                            f"Component '{node.component_id}' does not expose "
                            f"the '{prop_name}' property."
                        ),
                    )
                )
                continue

            prop_type = definition["type"]
            valid = True
            if prop_type == "boolean":
                valid = isinstance(value, bool)
            elif prop_type == "number":
                valid = isinstance(value, (int, float)) and not isinstance(
                    value, bool
                )
            elif prop_type in {"string", "textarea", "color"}:
                valid = isinstance(value, str)
            elif prop_type == "select":
                valid = value in definition.get("options", [])

            if not valid:
                issues.append(
                    ValidationIssue(
                        code="invalid_prop_value",
                        path=f"{path}.props.{prop_name}",
                        message=(
                            f"Property '{prop_name}' has an invalid value for "
                            f"type '{prop_type}'."
                        ),
                    )
                )

    def _validate_preset(
        self,
        node: ComponentNode,
        path: str,
        presets: dict[str, dict[str, Any]],
        issues: list[ValidationIssue],
    ) -> None:
        if not node.preset_id and not node.preset_version:
            return
        if not node.preset_id or not node.preset_version:
            issues.append(
                ValidationIssue(
                    code="incomplete_preset_reference",
                    path=f"{path}.presetId",
                    message=(
                        "presetId and presetVersion must be provided together."
                    ),
                )
            )
            return

        preset = presets.get(node.preset_id)
        if preset is None:
            if node.preset_id.startswith("preset.custom."):
                return
            issues.append(
                ValidationIssue(
                    code="unknown_component_preset",
                    path=f"{path}.presetId",
                    message=f"Component preset '{node.preset_id}' is not registered.",
                )
            )
            return

        if preset["version"] != node.preset_version:
            issues.append(
                ValidationIssue(
                    code="unsupported_preset_version",
                    path=f"{path}.presetVersion",
                    message=(
                        f"Component preset '{node.preset_id}' requires version "
                        f"'{preset['version']}', received "
                        f"'{node.preset_version}'."
                    ),
                )
            )

        if (
            preset["componentId"] != node.component_id
            or preset["componentVersion"] != node.component_version
        ):
            issues.append(
                ValidationIssue(
                    code="preset_component_mismatch",
                    path=f"{path}.presetId",
                    message=(
                        f"Preset '{node.preset_id}' targets component "
                        f"'{preset['componentId']}' version "
                        f"'{preset['componentVersion']}'."
                    ),
                )
            )

