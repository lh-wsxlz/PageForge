from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.schemas.changeset import (
    ApiResourceDraft,
    ChangeSetResourceDraft,
    ComponentResourceDraft,
    ScriptResourceDraft,
    draft_reference,
)
from app.schemas.page import (
    ComponentNode,
    PageDocument,
    ValidationIssue,
)
from app.services.code_sandbox import CodeSandboxService
from app.services.component_edits import (
    base_file_contents,
    resolve_component_file_patches,
)
from app.services.live_assets import (
    RuntimeAssetCatalog,
    runtime_component_source,
    runtime_asset_catalog,
)
from app.services.script_compiler import ScriptCompilerService


MAX_CHANGESET_RESOURCES = 3


@dataclass(frozen=True)
class CompiledResourceDraft:
    draft: ChangeSetResourceDraft
    compiled_source: str | None = None
    preview_id: str | None = None


def compile_resource_drafts(
    drafts: list[ChangeSetResourceDraft],
    *,
    sandbox: CodeSandboxService | None = None,
    compiler: ScriptCompilerService | None = None,
) -> tuple[dict[str, CompiledResourceDraft], list[ValidationIssue]]:
    issues: list[ValidationIssue] = []
    compiled: dict[str, CompiledResourceDraft] = {}
    sandbox_service = sandbox or CodeSandboxService()
    script_compiler = compiler or ScriptCompilerService()

    keys = [item.key for item in drafts]
    if len(keys) != len(set(keys)):
        issues.append(
            ValidationIssue(
                code="duplicate_resource_key",
                path="resourceDrafts",
                message="同一 ChangeSet 中的资源 key 必须唯一。",
            )
        )
    kinds = [item.kind for item in drafts]
    if len(kinds) != len(set(kinds)):
        issues.append(
            ValidationIssue(
                code="duplicate_resource_kind",
                path="resourceDrafts",
                message="首版 ChangeSet 每种资源最多允许一个草稿。",
            )
        )
    if len(drafts) > MAX_CHANGESET_RESOURCES:
        issues.append(
            ValidationIssue(
                code="too_many_resources",
                path="resourceDrafts",
                message="一次 ChangeSet 最多包含 3 个资源草稿。",
            )
        )

    for index, draft in enumerate(drafts):
        path = f"resourceDrafts[{index}]"
        if isinstance(draft, ComponentResourceDraft):
            resolved_draft = draft
            resolved_files = draft.files
            if any(file.edits for file in draft.files):
                if draft.mode != "update" or not draft.base_version:
                    issues.append(
                        ValidationIssue(
                            code="component_edit_requires_base_version",
                            path=f"{path}.baseVersion",
                            message=(
                                "局部代码编辑只能用于带 baseVersion "
                                "的已有组件更新。"
                            ),
                        )
                    )
                    continue
                detail = runtime_component_source(
                    draft.id,
                    draft.base_version,
                )
                if detail is None:
                    issues.append(
                        ValidationIssue(
                            code="component_edit_base_missing",
                            path=f"{path}.baseVersion",
                            message=(
                                f"找不到组件基版本 "
                                f"{draft.id}@{draft.base_version}。"
                            ),
                        )
                    )
                    continue
                resolved_files, edit_issues = resolve_component_file_patches(
                    draft.files,
                    base_file_contents(detail),
                )
                if edit_issues:
                    for item in edit_issues:
                        issues.append(
                            ValidationIssue(
                                code=item.code,
                                path=f"{path}.{item.path}",
                                message=item.message,
                            )
                        )
                    continue
                resolved_draft = draft.model_copy(
                    update={"files": resolved_files}
                )
            manifest = draft.manifest_for_version("0.0.0")
            validation = sandbox_service.validate(
                manifest,
                resolved_files,
            )
            if not validation.valid:
                for item in validation.issues:
                    issues.append(
                        ValidationIssue(
                            code=(
                                item.code
                                if item.code.startswith("component_")
                                else f"component_{item.code}"
                            ),
                            path=f"{path}.files.{item.path}",
                            message=item.message,
                        )
                    )
                continue
            compiled[draft.key] = CompiledResourceDraft(
                draft=resolved_draft,
                preview_id=validation.preview_id,
            )
            continue

        if isinstance(draft, ScriptResourceDraft):
            validation = script_compiler.compile(draft.source)
            if not validation.valid or validation.compiled_source is None:
                for message in validation.issues or ["脚本编译失败。"]:
                    issues.append(
                        ValidationIssue(
                            code="script_compile_failed",
                            path=f"{path}.source",
                            message=message,
                        )
                    )
                continue
            compiled[draft.key] = CompiledResourceDraft(
                draft=draft,
                compiled_source=validation.compiled_source,
            )
            continue

        compiled[draft.key] = CompiledResourceDraft(draft=draft)

    return compiled, issues


def build_overlay_catalog(
    drafts: list[ChangeSetResourceDraft],
    *,
    base: RuntimeAssetCatalog | None = None,
    assigned_versions: dict[str, str] | None = None,
) -> RuntimeAssetCatalog:
    assets = base or runtime_asset_catalog()
    components = dict(assets.components)
    component_versions = dict(assets.component_versions)
    script_versions = set(assets.script_versions)
    api_versions = set(assets.api_versions)

    for draft in drafts:
        version = (
            assigned_versions.get(draft.key)
            if assigned_versions is not None
            else None
        ) or draft_reference(draft.key)
        if isinstance(draft, ComponentResourceDraft):
            manifest = draft.manifest_for_version(
                assigned_versions.get(draft.key)
                if assigned_versions is not None
                and assigned_versions.get(draft.key) is not None
                else "0.0.0"
            )
            manifest_data = manifest.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )
            manifest_data["version"] = version
            components[draft.id] = manifest_data
            component_versions[(draft.id, version)] = manifest_data
        elif isinstance(draft, ScriptResourceDraft):
            script_versions.add((draft.id, version))
        else:
            api_versions.add((draft.id, version))

    return RuntimeAssetCatalog(
        components=components,
        component_versions=component_versions,
        presets=dict(assets.presets),
        modules=dict(assets.modules),
        script_versions=script_versions,
        api_versions=api_versions,
    )


def merge_resource_drafts(
    existing: list[ChangeSetResourceDraft],
    incoming: list[ChangeSetResourceDraft],
) -> tuple[list[ChangeSetResourceDraft], list[ValidationIssue]]:
    issues: list[ValidationIssue] = []
    merged = list(existing)
    for item in incoming:
        if any(
            current.key == item.key
            or current.kind == item.kind
            or (current.kind == item.kind and current.id == item.id)
            for current in merged
        ):
            issues.append(
                ValidationIssue(
                    code="duplicate_changeset_resource",
                    path=f"resourceDrafts.{item.key}",
                    message=(
                        "ChangeSet 中已存在相同 key、类型或资源的草稿："
                        f"{item.kind} / {item.id}。"
                    ),
                )
            )
            continue
        merged.append(item)
    if len(merged) > MAX_CHANGESET_RESOURCES:
        issues.append(
            ValidationIssue(
                code="too_many_changeset_resources",
                path="resourceDrafts",
                message="一次 ChangeSet 最多包含 3 个资源草稿。",
            )
        )
    return merged, issues


def validate_draft_usage(
    page: PageDocument,
    drafts: list[ChangeSetResourceDraft],
) -> list[ValidationIssue]:
    references = collect_draft_references(page)
    issues: list[ValidationIssue] = []
    for draft in drafts:
        expected = (draft.kind, draft.id, draft.key)
        if expected not in references:
            issues.append(
                ValidationIssue(
                    code="unused_draft_resource",
                    path=f"resourceDrafts.{draft.key}",
                    message=(
                        f"草稿资源 {draft.kind} / {draft.id} 没有被本次"
                        "页面修改引用。"
                    ),
                )
            )
    return issues


def collect_draft_references(
    page: PageDocument,
) -> set[tuple[str, str, str]]:
    references: set[tuple[str, str, str]] = set()

    def visit(node: ComponentNode) -> None:
        key = _draft_key(node.component_version)
        if key is not None:
            references.add(("component", node.component_id, key))
        for child in node.children:
            visit(child)

    visit(page.root)
    for actions in page.behaviors.events.values():
        _collect_action_references(actions, references)
    return references


def resolve_draft_references(
    page: PageDocument,
    version_map: dict[str, str],
) -> tuple[PageDocument | None, list[ValidationIssue]]:
    resolved = page.model_copy(deep=True)
    issues: list[ValidationIssue] = []

    def visit(node: ComponentNode, path: str) -> None:
        key = _draft_key(node.component_version)
        if key is not None:
            version = version_map.get(key)
            if version is None:
                issues.append(
                    ValidationIssue(
                        code="unknown_draft_reference",
                        path=f"{path}.componentVersion",
                        message=f"组件草稿引用 '{node.component_version}' 不存在。",
                    )
                )
            else:
                node.component_version = version
        for index, child in enumerate(node.children):
            visit(child, f"{path}.children[{index}]")

    visit(resolved.root, "root")
    for event_key, actions in resolved.behaviors.events.items():
        _resolve_action_list(
            actions,
            version_map,
            f"behaviors.events['{event_key}']",
            issues,
        )
    return (None if issues else resolved), issues


def _collect_action_references(
    actions: list[Any],
    references: set[tuple[str, str, str]],
) -> None:
    for action in actions:
        action_type, params = _action_parts(action)
        if params is None:
            continue
        if action_type == "runScript":
            key = _draft_key(params.get("scriptVersion"))
            if key is not None:
                references.add(
                    ("script", str(params.get("scriptId", "")), key)
                )
        elif action_type == "request":
            key = _draft_key(params.get("operationVersion"))
            if key is not None:
                references.add(
                    ("api", str(params.get("operationId", "")), key)
                )
        if action_type == "sequence":
            nested = params.get("actions")
            if isinstance(nested, list):
                _collect_action_references(nested, references)
        elif action_type == "condition":
            for branch in ("then", "else"):
                nested = params.get(branch)
                if isinstance(nested, list):
                    _collect_action_references(nested, references)


def _resolve_action_list(
    actions: list[Any],
    version_map: dict[str, str],
    path: str,
    issues: list[ValidationIssue],
) -> None:
    for index, action in enumerate(actions):
        action_path = f"{path}[{index}]"
        action_type, params = _action_parts(action)
        if params is None:
            continue
        _resolve_version_key(
            params,
            "scriptVersion",
            action_path,
            version_map,
            issues,
        )
        _resolve_version_key(
            params,
            "operationVersion",
            action_path,
            version_map,
            issues,
        )
        if action_type == "sequence":
            nested = params.get("actions")
            if isinstance(nested, list):
                _resolve_action_list(
                    nested,
                    version_map,
                    f"{action_path}.params.actions",
                    issues,
                )
        elif action_type == "condition":
            for branch in ("then", "else"):
                nested = params.get(branch)
                if isinstance(nested, list):
                    _resolve_action_list(
                        nested,
                        version_map,
                        f"{action_path}.params.{branch}",
                        issues,
                    )


def _action_parts(
    action: Any,
) -> tuple[str | None, dict[str, Any] | None]:
    if isinstance(action, dict):
        raw_type = action.get("type")
        params = action.get("params")
    else:
        raw_type = getattr(action, "type", None)
        params = getattr(action, "params", None)
    if not isinstance(params, dict):
        return None, None
    action_type = getattr(raw_type, "value", raw_type)
    return (
        str(action_type) if action_type is not None else None,
        params,
    )


def _resolve_version_key(
    params: dict[str, Any],
    key: str,
    path: str,
    version_map: dict[str, str],
    issues: list[ValidationIssue],
) -> None:
    value = params.get(key)
    draft_key = _draft_key(value)
    if draft_key is None:
        return
    version = version_map.get(draft_key)
    if version is None:
        issues.append(
            ValidationIssue(
                code="unknown_draft_reference",
                path=f"{path}.params.{key}",
                message=f"草稿引用 '{value}' 不存在。",
            )
        )
        return
    params[key] = version


def _draft_key(value: Any) -> str | None:
    if not isinstance(value, str) or not value.startswith("draft:"):
        return None
    key = value.removeprefix("draft:").strip()
    return key or None
