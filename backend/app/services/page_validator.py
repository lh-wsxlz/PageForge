from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from pydantic import ValidationError

from app.schemas.page import (
    ActionSpec,
    ActionType,
    ComponentNode,
    PageDocument,
    ValidationIssue,
    ValidationResult,
)
from app.services.component_registry import (
    load_component_manifests,
)
from app.services.live_assets import (
    runtime_api_operations,
    runtime_component_versions,
    runtime_components,
    runtime_presets,
    runtime_script_modules,
)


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
        versioned_manifests = runtime_component_versions()
        presets = {
            preset["id"]: preset
            for preset in runtime_presets()
        }
        script_versions = {
            (item.id, item.version)
            for item in runtime_script_modules()
        }
        api_versions = {
            (item.id, item.version)
            for item in runtime_api_operations()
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

            manifest = versioned_manifests.get(
                (node.component_id, node.component_version)
            )
            if manifest is None:
                if node.component_id in manifests:
                    issues.append(
                        ValidationIssue(
                            code="unsupported_component_version",
                            path=f"{path}.componentVersion",
                            message=(
                                f"Component '{node.component_id}' has no "
                                f"registered version '{node.component_version}'."
                            ),
                        )
                    )
                    continue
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
            self._validate_actions(
                page.behaviors.events[event_key],
                path,
                script_versions,
                api_versions,
                issues,
            )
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

    def _validate_actions(
        self,
        actions: list[ActionSpec],
        path: str,
        script_versions: set[tuple[str, str]],
        api_versions: set[tuple[str, str]],
        issues: list[ValidationIssue],
    ) -> None:
        for index, action in enumerate(actions):
            self._validate_action(
                action,
                f"{path}[{index}]",
                script_versions,
                api_versions,
                issues,
            )

    def _validate_action(
        self,
        action: ActionSpec,
        path: str,
        script_versions: set[tuple[str, str]],
        api_versions: set[tuple[str, str]],
        issues: list[ValidationIssue],
    ) -> None:
        params = action.params
        if action.type == ActionType.RUN_SCRIPT:
            self._validate_module_reference(
                params,
                id_key="scriptId",
                version_key="scriptVersion",
                catalog=script_versions,
                kind="脚本",
                path=path,
                issues=issues,
            )
            return

        if action.type == ActionType.REQUEST:
            has_operation = (
                "operationId" in params or "operationVersion" in params
            )
            if has_operation:
                self._validate_module_reference(
                    params,
                    id_key="operationId",
                    version_key="operationVersion",
                    catalog=api_versions,
                    kind="接口",
                    path=path,
                    issues=issues,
                )
            elif not isinstance(params.get("mock"), dict):
                issues.append(
                    ValidationIssue(
                        code="request_target_missing",
                        path=path,
                        message=(
                            "请求动作必须引用带版本的接口，或配置旧版 mock。"
                        ),
                    )
                )
            headers = params.get("headers")
            if isinstance(headers, dict):
                forbidden = {
                    "authorization",
                    "proxy-authorization",
                    "cookie",
                    "set-cookie",
                    "host",
                }
                protected = [
                    str(name)
                    for name in headers
                    if str(name).casefold() in forbidden
                ]
                if protected:
                    issues.append(
                        ValidationIssue(
                            code="managed_header_override",
                            path=f"{path}.params.headers",
                            message=(
                                "请求动作不能覆盖由认证模式管理的请求头："
                                + "、".join(protected)
                            ),
                        )
                    )
            if "token" in params:
                token = params.get("token")
                if (
                    not isinstance(token, str)
                    or not token.strip().startswith(("$state.", "$event."))
                ):
                    issues.append(
                        ValidationIssue(
                            code="inline_secret",
                            path=f"{path}.params.token",
                            message=(
                                "Bearer Token 必须来自运行时表达式，"
                                "不能将永久密钥写入页面。"
                            ),
                        )
                    )
            return

        if action.type != ActionType.SEQUENCE:
            return
        nested = params.get("actions")
        if not isinstance(nested, list):
            issues.append(
                ValidationIssue(
                    code="invalid_sequence_actions",
                    path=f"{path}.params.actions",
                    message="顺序动作的 actions 必须是数组。",
                )
            )
            return
        for index, item in enumerate(nested):
            try:
                parsed = ActionSpec.model_validate(item)
            except ValidationError:
                issues.append(
                    ValidationIssue(
                        code="invalid_nested_action",
                        path=f"{path}.params.actions[{index}]",
                        message="嵌套动作不符合 ActionSpec。",
                    )
                )
                continue
            self._validate_action(
                parsed,
                f"{path}.params.actions[{index}]",
                script_versions,
                api_versions,
                issues,
            )

    @staticmethod
    def _validate_module_reference(
        params: dict[str, Any],
        *,
        id_key: str,
        version_key: str,
        catalog: set[tuple[str, str]],
        kind: str,
        path: str,
        issues: list[ValidationIssue],
    ) -> None:
        module_id = params.get(id_key)
        version = params.get(version_key)
        if not isinstance(module_id, str) or not module_id.strip():
            issues.append(
                ValidationIssue(
                    code="module_id_missing",
                    path=f"{path}.params.{id_key}",
                    message=f"{kind}动作缺少模块 ID。",
                )
            )
            return
        if not isinstance(version, str) or not version.strip():
            issues.append(
                ValidationIssue(
                    code="module_version_missing",
                    path=f"{path}.params.{version_key}",
                    message=f"{kind}动作必须固定引用精确版本。",
                )
            )
            return
        if (module_id.strip(), version.strip()) not in catalog:
            issues.append(
                ValidationIssue(
                    code="unknown_module_version",
                    path=f"{path}.params.{id_key}",
                    message=(
                        f"{kind} '{module_id.strip()}' 的版本 "
                        f"'{version.strip()}' 不存在。"
                    ),
                )
            )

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

