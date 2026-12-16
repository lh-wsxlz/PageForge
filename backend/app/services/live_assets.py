from __future__ import annotations

import re
from typing import Any

from app.services.component_registry import (
    load_component_manifests,
    load_component_presets,
)
from app.workspace_repository import WorkspaceRepository


_repository: WorkspaceRepository | None = None


def configure_asset_repository(
    repository: WorkspaceRepository | None,
) -> None:
    global _repository
    _repository = repository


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
    hidden = set(snapshot.hidden_preset_ids)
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
        if preset_id not in hidden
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


def _css_reference(token_id: str) -> str:
    sanitized = re.sub(r"[^a-zA-Z0-9_-]", "-", token_id)
    return f"var(--pf-{sanitized})"
