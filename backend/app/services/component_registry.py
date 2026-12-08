import json
from functools import lru_cache
from pathlib import Path
from typing import Any


COMPONENTS_PATH = (
    Path(__file__).resolve().parents[3] / "contracts" / "components.json"
)
EXAMPLE_PAGE_PATH = (
    Path(__file__).resolve().parents[3]
    / "contracts"
    / "examples"
    / "welcome-page.json"
)


@lru_cache
def load_component_document() -> dict[str, Any]:
    return json.loads(COMPONENTS_PATH.read_text(encoding="utf-8"))


@lru_cache
def load_component_manifests() -> dict[str, dict[str, Any]]:
    document = load_component_document()
    return {
        component["id"]: component
        for component in document["components"]
    }


@lru_cache
def load_component_manifests_by_name() -> dict[str, dict[str, Any]]:
    document = load_component_document()
    return {
        component["name"]: component
        for component in document["components"]
    }


@lru_cache
def load_component_presets() -> dict[str, dict[str, Any]]:
    document = load_component_document()
    return {
        preset["id"]: preset
        for preset in document.get("presets", [])
    }


def search_component_presets(query: str = "") -> list[dict[str, Any]]:
    normalized = query.strip().casefold()
    presets = list(load_component_presets().values())
    if not normalized:
        return presets

    terms = normalized.split()
    return [
        preset
        for preset in presets
        if normalized in str(preset["title"]).casefold()
        or all(
            term in " ".join(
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


def search_component_manifests(query: str = "") -> list[dict[str, Any]]:
    normalized = query.strip().casefold()
    components = list(load_component_manifests().values())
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


@lru_cache
def load_example_page() -> dict[str, Any]:
    return json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))

