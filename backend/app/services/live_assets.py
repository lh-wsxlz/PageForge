from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.services.component_registry import (
    load_component_manifests,
    load_component_presets,
)
from app.schemas.integration import (
    ApiOperationView,
    ScriptModuleRuntimeView,
    ScriptModuleSummary,
)
from app.schemas.module import ReusableModuleAsset, ReusableModuleSummary
from app.workspace_repository import WorkspaceRepository


_repository: WorkspaceRepository | None = None


@dataclass(frozen=True)
class RuntimeAssetCatalog:
    components: dict[str, dict[str, Any]]
    component_versions: dict[tuple[str, str], dict[str, Any]]
    presets: dict[str, dict[str, Any]]
    modules: dict[tuple[str, str], dict[str, Any]]
    script_versions: set[tuple[str, str]]
    api_versions: set[tuple[str, str]]


def configure_asset_repository(
    repository: WorkspaceRepository | None,
) -> WorkspaceRepository | None:
    global _repository
    previous = _repository
    _repository = repository
    return previous


def runtime_tokens(
    repository: WorkspaceRepository | None = None,
) -> list[dict[str, Any]]:
    repo = repository or _repository
    if repo is None:
        return []
    _, _, tokens = repo.workspace("page_welcome")
    return [
        {
            "id": token.id,
            "label": token.label,
            "category": token.category,
            "value": token.value,
            "version": token.version,
            "cssVariable": _css_reference(token.id),
        }
        for token in tokens
    ]


def runtime_components(
    repository: WorkspaceRepository | None = None,
) -> dict[str, dict[str, Any]]:
    repo = repository or _repository
    components = dict(load_component_manifests())
    if repo is not None:
        for item in repo.latest_components():
            components[item.component_id] = dict(item.manifest)
    return components


def runtime_component_versions(
    repository: WorkspaceRepository | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Return manifests addressable by the exact component version.

    Existing pages keep their pinned version after a component is updated or
    archived. The catalog still uses only the latest active manifest.
    """

    repo = repository or _repository
    versions: dict[tuple[str, str], dict[str, Any]] = {}
    for manifest in load_component_manifests().values():
        versions[(manifest["id"], manifest["version"])] = dict(manifest)
    if repo is not None:
        for item in repo.list_component_versions(include_archived=True):
            manifest = dict(item.manifest)
            versions[(item.component_id, item.version)] = manifest
    return versions


def runtime_component_source(
    component_id: str,
    version: str | None = None,
    repository: WorkspaceRepository | None = None,
) -> dict[str, Any] | None:
    repo = repository or _repository
    if repo is None or not component_id.startswith("custom."):
        return None
    resolved_version = version
    if not resolved_version:
        latest = next(
            (
                item
                for item in repo.latest_components()
                if item.component_id == component_id
            ),
            None,
        )
        if latest is None:
            return None
        resolved_version = latest.version
    item = repo.get_component_version(
        component_id,
        resolved_version,
        include_archived=True,
    )
    if item is None:
        return None
    files = repo.component_files(component_id, resolved_version)
    return {
        "id": component_id,
        "version": resolved_version,
        "entryFile": item.manifest.get("entryFile", "index.vue"),
        "manifest": item.manifest,
        "files": files,
        "sourceChars": sum(len(file["content"]) for file in files),
    }


def search_runtime_components(
    query: str = "",
    repository: WorkspaceRepository | None = None,
) -> list[dict[str, Any]]:
    components = list(runtime_components(repository).values())
    normalized = query.strip().casefold()
    if not normalized:
        return components
    terms = normalized.split()
    return [
        component
        for component in components
        if str(component["title"]).casefold() in normalized
        or all(
            term
            in " ".join(
                [
                    component["id"],
                    component["name"],
                    component["title"],
                    component["description"],
                    component["category"],
                ]
            ).casefold()
            for term in terms
        )
    ]


def runtime_presets(
    repository: WorkspaceRepository | None = None,
) -> list[dict[str, Any]]:
    repo = repository or _repository
    builtin = load_component_presets()
    if repo is None:
        return list(builtin.values())

    _, snapshot, _ = repo.workspace("page_welcome")
    overrides = {
        preset.id: preset.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        )
        for preset in snapshot.custom_presets
    }
    result = [
        overrides.get(preset_id, preset)
        for preset_id, preset in builtin.items()
    ]
    result.extend(
        preset
        for preset_id, preset in overrides.items()
        if preset_id not in builtin
    )
    return result


def search_runtime_presets(
    query: str = "",
    repository: WorkspaceRepository | None = None,
) -> list[dict[str, Any]]:
    presets = runtime_presets(repository)
    normalized = query.strip().casefold()
    if not normalized:
        return presets
    terms = normalized.split()
    return [
        preset
        for preset in presets
        if normalized in str(preset["title"]).casefold()
        or all(
            term
            in " ".join(
                [
                    preset["id"],
                    preset["title"],
                    preset["description"],
                    *preset.get("tags", []),
                    *preset.get("useCases", []),
                ]
            ).casefold()
            for term in terms
        )
    ]


def get_runtime_preset(
    preset_id: str,
    repository: WorkspaceRepository | None = None,
) -> dict[str, Any] | None:
    return next(
        (
            preset
            for preset in runtime_presets(repository)
            if preset["id"] == preset_id
        ),
        None,
    )


def runtime_modules(
    repository: WorkspaceRepository | None = None,
    *,
    include_disabled: bool = False,
) -> list[ReusableModuleAsset]:
    repo = repository or _repository
    if repo is None:
        return []
    return repo.list_reusable_modules(include_disabled=include_disabled)


def runtime_module_summaries(
    repository: WorkspaceRepository | None = None,
    *,
    include_disabled: bool = False,
) -> list[ReusableModuleSummary]:
    repo = repository or _repository
    if repo is None:
        return []
    return repo.list_reusable_module_summaries(
        include_disabled=include_disabled
    )


def search_runtime_modules(
    query: str = "",
    repository: WorkspaceRepository | None = None,
) -> list[ReusableModuleSummary]:
    modules = runtime_module_summaries(repository)
    normalized = query.strip().casefold()
    if not normalized:
        return modules
    terms = normalized.split()
    return [
        module
        for module in modules
        if normalized in module.title.casefold()
        or all(
            term
            in " ".join(
                [
                    module.id,
                    module.title,
                    module.description,
                    module.category,
                    *module.tags,
                ]
            ).casefold()
            for term in terms
        )
    ]


def get_runtime_module(
    module_id: str,
    version: str | None = None,
    repository: WorkspaceRepository | None = None,
    *,
    include_disabled: bool = False,
) -> ReusableModuleAsset | None:
    repo = repository or _repository
    if repo is None:
        return None
    return repo.get_reusable_module(
        module_id,
        version,
        include_disabled=include_disabled,
    )


def runtime_script_modules() -> list[ScriptModuleRuntimeView]:
    repo = _repository
    if repo is None:
        return []
    return repo.list_script_runtime_views()


def latest_script_summaries() -> list[ScriptModuleSummary]:
    repo = _repository
    if repo is None:
        return []
    return [
        ScriptModuleSummary(
            id=item.id,
            version=item.version,
            title=item.title,
            description=item.description,
            created_at=item.created_at,
        )
        for item in repo.latest_script_modules()
    ]


def runtime_api_operations() -> list[ApiOperationView]:
    repo = _repository
    if repo is None:
        return []
    return repo.list_api_operation_views()


def runtime_asset_catalog(
    repository: WorkspaceRepository | None = None,
) -> RuntimeAssetCatalog:
    repo = repository or _repository
    components = runtime_components(repo)
    component_versions = runtime_component_versions(repo)
    presets = {
        str(item["id"]): item
        for item in runtime_presets(repo)
    }
    modules = {
        (item.id, item.version): item.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        )
        for item in runtime_modules(repo)
    }
    scripts = (
        repo.list_script_runtime_views()
        if repo is not None
        else []
    )
    api_operations = (
        repo.list_api_operation_views()
        if repo is not None
        else []
    )
    return RuntimeAssetCatalog(
        components=components,
        component_versions=component_versions,
        presets=presets,
        modules=modules,
        script_versions={
            (item.id, item.version)
            for item in scripts
        },
        api_versions={
            (item.id, item.version)
            for item in api_operations
        },
    )


def latest_api_operations() -> list[ApiOperationView]:
    repo = _repository
    if repo is None:
        return []
    return repo.latest_api_operations()


def _css_reference(token_id: str) -> str:
    sanitized = re.sub(r"[^a-zA-Z0-9_-]", "-", token_id)
    return f"var(--pf-{sanitized})"
