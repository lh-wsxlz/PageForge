from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.schemas.page import PageDocument


IntegrationRef = tuple[str, str]


def collect_page_integration_refs(
    page: PageDocument | dict[str, Any],
) -> tuple[set[IntegrationRef], set[IntegrationRef]]:
    document = (
        page.model_dump(mode="json", by_alias=True, exclude_none=True)
        if isinstance(page, PageDocument)
        else page
    )
    scripts: set[IntegrationRef] = set()
    api_operations: set[IntegrationRef] = set()
    for action in _iter_raw_actions(document):
        action_type = action.get("type")
        params = action.get("params")
        if not isinstance(params, dict):
            continue
        if action_type == "runScript":
            ref = _module_ref(
                params.get("scriptId"),
                params.get("scriptVersion"),
            )
            if ref is not None:
                scripts.add(ref)
        elif action_type == "request":
            ref = _module_ref(
                params.get("operationId"),
                params.get("operationVersion"),
            )
            if ref is not None:
                api_operations.add(ref)
    return scripts, api_operations


def integration_reference_labels(
    page: PageDocument | dict[str, Any],
) -> list[str]:
    scripts, api_operations = collect_page_integration_refs(page)
    return [
        *(f"script:{module_id}@{version}" for module_id, version in sorted(scripts)),
        *(
            f"api:{module_id}@{version}"
            for module_id, version in sorted(api_operations)
        ),
    ]


def _iter_raw_actions(
    document: dict[str, Any],
) -> Iterator[dict[str, Any]]:
    behaviors = document.get("behaviors")
    if not isinstance(behaviors, dict):
        return
    events = behaviors.get("events")
    if not isinstance(events, dict):
        return
    for actions in events.values():
        if not isinstance(actions, list):
            continue
        yield from _walk_actions(actions)


def _walk_actions(actions: list[Any]) -> Iterator[dict[str, Any]]:
    for action in actions:
        if not isinstance(action, dict):
            continue
        yield action
        if action.get("type") != "sequence":
            continue
        params = action.get("params")
        if not isinstance(params, dict):
            continue
        nested = params.get("actions")
        if isinstance(nested, list):
            yield from _walk_actions(nested)


def _module_ref(module_id: Any, version: Any) -> IntegrationRef | None:
    if (
        isinstance(module_id, str)
        and module_id.strip()
        and isinstance(version, str)
        and version.strip()
    ):
        return module_id.strip(), version.strip()
    return None
