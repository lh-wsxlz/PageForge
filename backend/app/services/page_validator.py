from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from pydantic import ValidationError

from app.schemas.page import (
    ActionSpec,
    ActionType,
    ComponentNode,
    ConditionSpec,
    PageDocument,
    ValidationIssue,
    ValidationResult,
)
from app.services.component_registry import (
    load_component_manifests,
)
from app.services.live_assets import (
    RuntimeAssetCatalog,
    runtime_asset_catalog,
)


def walk_nodes(node: ComponentNode, path: str = "root") -> Iterator[tuple[str, ComponentNode]]:
    yield path, node
    for index, child in enumerate(node.children):
        yield from walk_nodes(child, f"{path}.children[{index}]")


def _valid_state_path(value: str) -> bool:
    parts = value.strip().split(".")
    return bool(parts) and all(
        part and part not in {"__proto__", "constructor", "prototype"}
        for part in parts
    )


class PageValidator:
    def __init__(self) -> None:
        self._static_manifests = load_component_manifests()

    def validate(
        self,
        page: PageDocument,
        catalog: RuntimeAssetCatalog | None = None,
    ) -> ValidationResult:
        issues: list[ValidationIssue] = []
        nodes: dict[str, ComponentNode] = {}
        assets = catalog or runtime_asset_catalog()
        manifests = assets.components
        versioned_manifests = assets.component_versions
        presets = assets.presets
        script_versions = assets.script_versions
        api_versions = assets.api_versions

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

            manifest = versioned_manifests.get(
                (node.component_id, node.component_version),
                {},
            )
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

            manifest = versioned_manifests.get(
                (node.component_id, node.component_version),
                {},
            )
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
        *,
        depth: int = 0,
    ) -> None:
        if depth > 6:
            issues.append(
                ValidationIssue(
                    code="action_nesting_too_deep",
                    path=path,
                    message="动作链最多允许嵌套 6 层。",
                )
            )
            return
        for index, action in enumerate(actions):
            self._validate_action(
                action,
                f"{path}[{index}]",
                script_versions,
                api_versions,
                issues,
                depth=depth,
            )

    def _validate_action(
        self,
        action: ActionSpec,
        path: str,
        script_versions: set[tuple[str, str]],
        api_versions: set[tuple[str, str]],
        issues: list[ValidationIssue],
        *,
        depth: int,
    ) -> None:
        params = action.params
        if action.type == ActionType.SET_STATE:
            path_value = params.get("path")
            if not isinstance(path_value, str) or not _valid_state_path(
                path_value
            ):
                issues.append(
                    ValidationIssue(
                        code="invalid_state_path",
                        path=f"{path}.params.path",
                        message="setState 必须提供合法的页面状态路径。",
                    )
                )
            mode = params.get("mode", "set")
            if not isinstance(mode, str) or mode not in {
                "set",
                "toggle",
                "increment",
                "append",
            }:
                issues.append(
                    ValidationIssue(
                        code="unsupported_state_mode",
                        path=f"{path}.params.mode",
                        message="setState 的 mode 只能是 set、toggle、increment 或 append。",
                    )
                )
            elif mode != "toggle" and "value" not in params:
                issues.append(
                    ValidationIssue(
                        code="state_value_missing",
                        path=f"{path}.params.value",
                        message="该状态更新方式必须提供 value。",
                    )
                )
            return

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
            self._validate_optional_state_paths(
                params,
                path,
                ("resultPath", "loadingPath", "errorPath"),
                issues,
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
            self._validate_optional_state_paths(
                params,
                path,
                ("resultPath", "loadingPath", "errorPath"),
                issues,
            )
            return

        if action.type == ActionType.NAVIGATE:
            target = params.get("to", params.get("path"))
            if not isinstance(target, str) or not target.strip():
                issues.append(
                    ValidationIssue(
                        code="navigate_target_missing",
                        path=f"{path}.params.to",
                        message="导航动作必须提供跳转路径。",
                    )
                )
            return

        if action.type == ActionType.SEQUENCE:
            self._validate_nested_actions(
                params.get("actions"),
                f"{path}.params.actions",
                "invalid_sequence_actions",
                "顺序动作的 actions 必须是数组。",
                script_versions,
                api_versions,
                issues,
                depth=depth + 1,
            )
            return

        if action.type != ActionType.CONDITION:
            return

        condition = params.get("condition")
        try:
            parsed_condition = ConditionSpec.model_validate(condition)
        except ValidationError:
            issues.append(
                ValidationIssue(
                    code="invalid_action_condition",
                    path=f"{path}.params.condition",
                    message="条件分支必须提供合法的 condition。",
                )
            )
        else:
            if parsed_condition.operator not in {
                "equals",
                "notEquals",
                "truthy",
                "falsy",
                "greaterThan",
                "lessThan",
            } or not parsed_condition.left.strip():
                issues.append(
                    ValidationIssue(
                        code="invalid_action_condition",
                        path=f"{path}.params.condition",
                        message="条件运算符不受支持，或缺少左侧表达式。",
                    )
                )

        self._validate_nested_actions(
            params.get("then"),
            f"{path}.params.then",
            "invalid_condition_branch",
            "条件动作的 then 必须是动作数组。",
            script_versions,
            api_versions,
            issues,
            depth=depth + 1,
        )
        if "else" in params:
            self._validate_nested_actions(
                params.get("else"),
                f"{path}.params.else",
                "invalid_condition_branch",
                "条件动作的 else 必须是动作数组。",
                script_versions,
                api_versions,
                issues,
                depth=depth + 1,
            )

    def _validate_nested_actions(
        self,
        nested: Any,
        path: str,
        missing_code: str,
        message: str,
        script_versions: set[tuple[str, str]],
        api_versions: set[tuple[str, str]],
        issues: list[ValidationIssue],
        *,
        depth: int,
    ) -> None:
        if not isinstance(nested, list):
            issues.append(
                ValidationIssue(
                    code=missing_code,
                    path=path,
                    message=message,
                )
            )
            return
        if depth > 6:
            issues.append(
                ValidationIssue(
                    code="action_nesting_too_deep",
                    path=path,
                    message="动作链最多允许嵌套 6 层。",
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
                            path=f"{path}[{index}]",
                            message="嵌套动作不符合 ActionSpec。",
                    )
                )
                continue
            self._validate_action(
                parsed,
                f"{path}[{index}]",
                script_versions,
                api_versions,
                issues,
                depth=depth,
            )

    @staticmethod
    def _validate_optional_state_paths(
        params: dict[str, Any],
        path: str,
        keys: tuple[str, ...],
        issues: list[ValidationIssue],
    ) -> None:
        for key in keys:
            value = params.get(key)
            if value is None or value == "":
                continue
            if not isinstance(value, str) or not _valid_state_path(value):
                issues.append(
                    ValidationIssue(
                        code="invalid_state_path",
                        path=f"{path}.params.{key}",
                        message=f"{key} 必须是合法的页面状态路径。",
                    )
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

