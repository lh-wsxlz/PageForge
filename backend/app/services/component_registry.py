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
        component["name"]: component
        for component in document["components"]
    }


@lru_cache
def load_example_page() -> dict[str, Any]:
    return json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))

