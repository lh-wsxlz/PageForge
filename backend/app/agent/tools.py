from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.schemas.agent import AgentContext
from app.schemas.page import ComponentNode, StructuredStyle
from app.schemas.patch import PagePatch
from app.services.live_assets import (
    get_runtime_preset,
    runtime_components,
    runtime_tokens,
    search_runtime_components,
    search_runtime_presets,
)
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision


STYLE_CATALOG_RULES = [
    "Use structured style fields; do not emit raw CSS.",
    "Colors accept CSS color strings such as #ffffff or rgb(20 30 40 / 0.8).",
    "Sizes accept safe CSS values such as 320px, 100%, 48rem, or calc(100% - 32px).",
    "Shadow presets: none, xs, sm, md, lg, xl.",
    "Animation presets: none, fade, slide, scale.",
    "Instance style overrides do not change the component definition or preset.",
]


def tool_definition(
    name: str,
    description: str,
    parameters: dict[str, Any],
) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": parameters,
        },
    }


def asset_tool_definitions() -> list[dict[str, Any]]:
    return [
        tool_definition(
            "search_components",
            "Optional fallback search for registered components. Use the preloaded asset catalog first.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "maxLength": 200},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_component_manifest",
            "Optional fallback for one component manifest. Use the preloaded asset catalog first.",
            {
                "type": "object",
                "properties": {
                    "componentId": {"type": "string"},
                },
                "required": ["componentId"],
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "search_component_presets",
            "Optional fallback search for reusable presets. Use the preloaded asset catalog first.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "maxLength": 200},
                    "componentId": {"type": "string"},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_component_preset",
            "Optional fallback for one preset. Use the preloaded asset catalog first.",
            {
                "type": "object",
                "properties": {
                    "presetId": {"type": "string"},
                },
                "required": ["presetId"],
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_style_catalog",
            "Optional fallback for style details not present in the preloaded style rules.",
            {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "list_custom_components",
            "List user-created custom components available to the current page.",
            {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
    ]


def page_tool_definitions() -> list[dict[str, Any]]:
    return [
        tool_definition(
            "get_page_summary",
            "Read the current working page's revision, node count, state keys, and component usage.",
            {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_node_subtree",
            "Read one node and a bounded number of descendant levels from the working page.",
            {
                "type": "object",
                "properties": {
                    "nodeId": {"type": "string", "minLength": 1},
                    "depth": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 4,
                    },
                },
                "required": ["nodeId"],
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_page_behaviors",
            "Read the current working page's state bindings and event actions.",
            {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_page_source_view",
            "Read the full structured Page IR used to generate application code.",
            {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_design_tokens",
            "Read the project's design token names, values, and CSS variable references.",
            {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "get_current_diff",
            "Read the accumulated page diff between the run's original page and working copy.",
            {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        ),
        tool_definition(
            "validate_page_patch",
            "Validate a proposed patch against the current working page without applying it.",
            PagePatch.model_json_schema(by_alias=True),
        ),
    ]


PLANNER_TOOL_NAMES = frozenset(
    {
        "search_components",
        "get_component_manifest",
        "search_component_presets",
        "get_component_preset",
        "get_style_catalog",
        "list_custom_components",
        "get_design_tokens",
    }
)

EXECUTOR_TOOL_NAMES = frozenset(
    {
        *PLANNER_TOOL_NAMES,
        *{
            "get_page_summary",
            "get_node_subtree",
            "get_page_behaviors",
            "get_page_source_view",
            "get_current_diff",
        },
    }
)


def tools_for_names(names: frozenset[str]) -> list[dict[str, Any]]:
    definitions = {
        item["function"]["name"]: item
        for item in [
            *asset_tool_definitions(),
            *page_tool_definitions(),
        ]
    }
    return [definitions[name] for name in sorted(names) if name in definitions]


def run_agent_tool(
    name: str,
    arguments: dict[str, Any],
    context: AgentContext,
    allowed_names: frozenset[str],
) -> dict[str, Any]:
    if name not in allowed_names:
        return {"ok": False, "error": f"Tool is not allowed for this role: {name}"}
    try:
        if name == "search_components":
            query = str(arguments.get("query", ""))
            return {
                "ok": True,
                "items": search_runtime_components(query),
            }

        if name == "get_component_manifest":
            component_id = str(arguments.get("componentId", ""))
            manifest = runtime_components().get(component_id)
            return (
                {"ok": True, "item": manifest}
                if manifest
                else {
                    "ok": False,
                    "error": f"Unknown component: {component_id}",
                }
            )

        if name == "search_component_presets":
            query = str(arguments.get("query", ""))
            component_id = str(arguments.get("componentId", ""))
            items = search_runtime_presets(query)
            if component_id:
                items = [
                    item
                    for item in items
                    if item["componentId"] == component_id
                ]
            return {"ok": True, "items": items}

        if name == "get_component_preset":
            preset_id = str(arguments.get("presetId", ""))
            preset = get_runtime_preset(preset_id)
            return (
                {"ok": True, "item": preset}
                if preset
                else {
                    "ok": False,
                    "error": f"Unknown preset: {preset_id}",
                }
            )

        if name == "get_style_catalog":
            return {
                "ok": True,
                "structuredStyleSchema": StructuredStyle.model_json_schema(
                    by_alias=True
                ),
                "rules": STYLE_CATALOG_RULES,
                "designTokens": runtime_tokens(),
            }

        if name == "list_custom_components":
            return {
                "ok": True,
                "items": [
                    {
                        "id": component["id"],
                        "version": component["version"],
                        "title": component["title"],
                        "description": component["description"],
                    }
                    for component in runtime_components().values()
                    if str(component["id"]).startswith("custom.")
                ],
            }

        if name == "get_design_tokens":
            return {"ok": True, "items": runtime_tokens()}

        if name == "get_page_summary":
            nodes = list(_walk(context.page.root))
            component_counts: dict[str, int] = {}
            for node in nodes:
                component_counts[node.component_id] = (
                    component_counts.get(node.component_id, 0) + 1
                )
            return {
                "ok": True,
                "item": {
                    "id": context.page.id,
                    "name": context.page.name,
                    "target": context.page.target,
                    "revision": page_revision(context.page),
                    "nodeCount": len(nodes),
                    "stateKeys": sorted(context.page.state),
                    "root": _node_summary(context.page.root),
                    "componentCounts": component_counts,
                },
            }

        if name == "get_node_subtree":
            node_id = str(arguments.get("nodeId", ""))
            depth = max(0, min(4, int(arguments.get("depth", 2))))
            node = _find_node(context.page.root, node_id)
            if node is None:
                return {
                    "ok": False,
                    "error": f"Unknown page node: {node_id}",
                }
            return {"ok": True, "item": _node_dump(node, depth)}

        if name == "get_page_behaviors":
            return {
                "ok": True,
                "item": context.page.behaviors.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ),
            }

        if name == "get_page_source_view":
            return {
                "ok": True,
                "item": context.page.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ),
            }

        if name == "get_current_diff":
            if context.original_page is None:
                return {
                    "ok": False,
                    "error": "Original page is unavailable for this run.",
                }
            return {
                "ok": True,
                "item": PagePatchApplier()
                .diff(context.original_page, context.page)
                .model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ),
            }

        if name == "validate_page_patch":
            patch = PagePatch.model_validate(arguments)
            result = PagePatchApplier().apply(context.page, patch)
            return {
                "ok": result.applied,
                "result": result.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude={"page"},
                    exclude_none=True,
                ),
            }

        return {"ok": False, "error": f"Unknown tool: {name}"}
    except ValidationError as error:
        return {
            "ok": False,
            "error": "Tool input schema validation failed.",
            "details": error.errors(
                include_url=False,
                include_context=False,
            )[:8],
        }
    except (TypeError, ValueError) as error:
        return {"ok": False, "error": str(error)}


def _walk(node: ComponentNode) -> list[ComponentNode]:
    return [node, *[item for child in node.children for item in _walk(child)]]


def _find_node(node: ComponentNode, node_id: str) -> ComponentNode | None:
    if node.id == node_id:
        return node
    for child in node.children:
        found = _find_node(child, node_id)
        if found is not None:
            return found
    return None


def _node_summary(node: ComponentNode) -> dict[str, Any]:
    return {
        "id": node.id,
        "componentId": node.component_id,
        "displayName": node.display_name,
        "childCount": len(node.children),
    }


def _node_dump(node: ComponentNode, depth: int) -> dict[str, Any]:
    data = node.model_dump(
        mode="json",
        by_alias=True,
        exclude={"children"},
        exclude_none=True,
    )
    if depth <= 0:
        data["childCount"] = len(node.children)
        return data
    data["children"] = [
        _node_dump(child, depth - 1) for child in node.children
    ]
    return data
