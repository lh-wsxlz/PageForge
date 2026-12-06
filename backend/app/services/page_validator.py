from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.schemas.page import (
    ComponentNode,
    PageDocument,
    ValidationIssue,
    ValidationResult,
)
from app.services.component_registry import load_component_manifests


def walk_nodes(node: ComponentNode, path: str = "root") -> Iterator[tuple[str, ComponentNode]]:
    yield path, node
    for index, child in enumerate(node.children):
        yield from walk_nodes(child, f"{path}.children[{index}]")


class PageValidator:
    def __init__(self) -> None:
        self._manifests: dict[str, dict[str, Any]] = load_component_manifests()

    def validate(self, page: PageDocument) -> ValidationResult:
        issues: list[ValidationIssue] = []
        nodes: dict[str, ComponentNode] = {}

        if page.target != "vue3":
            issues.append(
                ValidationIssue(
                    code="unsupported_target",
                    path="target",
                    message="Only the vue3 target is supported.",
                )
            )

        if page.root.component != "Page":
            issues.append(
                ValidationIssue(
                    code="invalid_root",
                    path="root",
                    message="The page root component must be Page.",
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

            manifest = self._manifests.get(node.component)
            if manifest is None:
                issues.append(
                    ValidationIssue(
                        code="unknown_component",
                        path=f"{path}.component",
                        message=f"Component '{node.component}' is not registered.",
                    )
                )
                continue

            if node.children and not manifest["acceptsChildren"]:
                issues.append(
                    ValidationIssue(
                        code="children_not_allowed",
                        path=f"{path}.children",
                        message=f"Component '{node.component}' does not accept children.",
                    )
                )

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

            manifest = self._manifests.get(node.component, {})
            prop_names = {
                prop["name"] for prop in manifest.get("props", [])
            }
            if prop_name not in prop_names:
                issues.append(
                    ValidationIssue(
                        code="unsupported_binding_prop",
                        path=path,
                        message=(
                            f"Component '{node.component}' does not expose "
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

            manifest = self._manifests.get(node.component, {})
            if event_name not in manifest.get("events", []):
                issues.append(
                    ValidationIssue(
                        code="unsupported_event",
                        path=path,
                        message=(
                            f"Component '{node.component}' does not expose "
                            f"the '{event_name}' event."
                        ),
                    )
                )

        return ValidationResult(valid=not issues, issues=issues)

