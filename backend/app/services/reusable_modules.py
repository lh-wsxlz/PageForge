from __future__ import annotations

import hashlib
import json
from collections import Counter
from copy import deepcopy
from uuid import uuid4

from app.schemas.module import (
    ReusableModuleCandidate,
    ReusableModuleDefinition,
)
from app.schemas.page import BehaviorSpec, ComponentNode, PageDocument
from app.schemas.patch import PatchDiff
from app.services.component_registry import load_component_manifests


def _walk_with_parent(
    node: ComponentNode,
    parent: ComponentNode | None = None,
) -> list[tuple[ComponentNode, ComponentNode | None]]:
    items = [(node, parent)]
    for child in node.children:
        items.extend(_walk_with_parent(child, node))
    return items


def _find_node(
    root: ComponentNode,
    node_id: str,
) -> ComponentNode | None:
    for node, _ in _walk_with_parent(root):
        if node.id == node_id:
            return node
    return None


def _replace_node_ids(value: object, id_map: dict[str, str]) -> object:
    if isinstance(value, str):
        return id_map.get(value, value)
    if isinstance(value, list):
        return [_replace_node_ids(item, id_map) for item in value]
    if isinstance(value, dict):
        return {
            key: _replace_node_ids(item, id_map)
            for key, item in value.items()
        }
    return value


def _localized_definition(
    page: PageDocument,
    root: ComponentNode,
) -> tuple[ReusableModuleDefinition, list[str]]:
    nodes = [node for node, _ in _walk_with_parent(root)]
    id_map = {
        node.id: f"m{index}"
        for index, node in enumerate(nodes)
    }

    def clone(node: ComponentNode) -> ComponentNode:
        copied = node.model_copy(deep=True)
        copied.id = id_map[node.id]
        copied.children = [clone(child) for child in node.children]
        return copied

    bindings: dict[str, str] = {}
    for key, expression in page.behaviors.bindings.items():
        node_id, separator, prop = key.partition(".")
        if separator and node_id in id_map:
            bindings[f"{id_map[node_id]}.{prop}"] = expression

    events = {}
    for key, actions in page.behaviors.events.items():
        node_id, separator, event_name = key.partition(".")
        if separator and node_id in id_map:
            events[f"{id_map[node_id]}.{event_name}"] = [
                action.model_copy(
                    update={
                        "params": _replace_node_ids(
                            action.params,
                            id_map,
                        )
                    }
                )
                for action in deepcopy(actions)
            ]

    return (
        ReusableModuleDefinition(
            root=clone(root),
            behaviors=BehaviorSpec(bindings=bindings, events=events),
        ),
        [node.id for node in nodes],
    )


def _definition_digest(definition: ReusableModuleDefinition) -> str:
    payload = definition.model_dump(
        mode="json",
        by_alias=True,
        exclude_none=True,
    )
    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _component_labels() -> dict[str, str]:
    labels = {
        component_id: str(manifest.get("title") or component_id)
        for component_id, manifest in load_component_manifests().items()
    }
    return labels


def _component_title(component_id: str, labels: dict[str, str]) -> str:
    if component_id in labels:
        return labels[component_id]
    suffix = component_id.rsplit(".", maxsplit=1)[-1]
    return suffix.replace("-", " ").replace("_", " ").strip() or component_id


def _candidate_title(
    root: ComponentNode,
    components: Counter[str],
    instruction: str,
    labels: dict[str, str],
) -> str:
    if root.display_name and root.display_name.strip():
        return root.display_name.strip()[:120]

    combined = " ".join(
        [
            instruction,
            json.dumps(root.props, ensure_ascii=False),
        ]
    ).casefold()
    has_input = any(
        component_id.startswith("form.input")
        for component_id in components
    )
    has_button = any(
        component_id.startswith("action.button")
        for component_id in components
    )
    if has_input and has_button:
        if "登录" in combined or "login" in combined:
            return "登录表单"
        if "注册" in combined or "signup" in combined:
            return "注册表单"
        return "表单模块"
    if any(item.startswith("data.table") for item in components):
        return "数据表格模块"
    root_title = _component_title(root.component_id, labels)
    return f"{root_title}模块"


def _candidate_category(components: Counter[str]) -> str:
    if any(
        component_id.startswith(("form.", "action."))
        for component_id in components
    ):
        return "form"
    if any(component_id.startswith("data.") for component_id in components):
        return "data"
    if any(component_id.startswith("layout.") for component_id in components):
        return "layout"
    return "content"


def _candidate_tags(
    title: str,
    components: Counter[str],
    instruction: str,
    labels: dict[str, str],
) -> list[str]:
    tags: list[str] = [title]
    for component_id in list(components)[:5]:
        label = _component_title(component_id, labels)
        if label not in tags:
            tags.append(label)
    normalized = instruction.casefold()
    for keyword in (
        "登录",
        "注册",
        "搜索",
        "筛选",
        "表单",
        "卡片",
        "表格",
        "看板",
        "工作台",
        "游戏",
    ):
        if keyword in normalized and keyword not in tags:
            tags.append(keyword)
    return tags[:12]


def _breakdown(
    components: Counter[str],
    labels: dict[str, str],
) -> str:
    ordered = sorted(
        components.items(),
        key=lambda item: (-item[1], item[0]),
    )
    parts = [
        (
            f"{_component_title(component_id, labels)}"
            + (f" ×{count}" if count > 1 else "")
        )
        for component_id, count in ordered[:6]
    ]
    return "、".join(parts)


def extract_reuse_candidates(
    before: PageDocument,
    after: PageDocument,
    diff: PatchDiff,
    instruction: str,
) -> list[ReusableModuleCandidate]:
    added_ids = {item.id for item in diff.added_nodes}
    if len(added_ids) < 2:
        return []

    parents = {
        node.id: parent.id if parent else None
        for node, parent in _walk_with_parent(after.root)
    }
    added_roots = [
        node_id
        for node_id in added_ids
        if parents.get(node_id) not in added_ids
        and node_id != after.root.id
    ]
    if not added_roots:
        return []

    labels = _component_labels()
    ranked: list[tuple[int, ComponentNode]] = []
    for node_id in added_roots:
        node = _find_node(after.root, node_id)
        if node is None:
            continue
        subtree = [item for item, _ in _walk_with_parent(node)]
        if len(subtree) < 2:
            continue
        ranked.append((len(subtree), node))
    ranked.sort(key=lambda item: (-item[0], item[1].id))

    candidates: list[ReusableModuleCandidate] = []
    for _, root in ranked[:2]:
        definition, source_ids = _localized_definition(after, root)
        components = Counter(
            node.component_id
            for node, _ in _walk_with_parent(definition.root)
        )
        digest = _definition_digest(definition)
        category = _candidate_category(components)
        title = _candidate_title(
            definition.root,
            components,
            instruction,
            labels,
        )
        description = (
            f"包含 {_breakdown(components, labels)}，"
            "可在其他页面中按精确版本复用。"
        )
        estimated_tokens = max(
            20,
            round(
                len(
                    json.dumps(
                        definition.model_dump(
                            mode="json",
                            by_alias=True,
                            exclude_none=True,
                        ),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                )
                / 3.2
            ),
        )
        candidates.append(
            ReusableModuleCandidate(
                candidate_id=f"candidate_{digest[:12]}",
                module_id=f"module.{category}.{digest[:10]}",
                version="1.0.0",
                title=title,
                description=description,
                category=category,
                tags=_candidate_tags(
                    title,
                    components,
                    instruction,
                    labels,
                ),
                root=definition.root,
                behaviors=definition.behaviors,
                node_count=len(source_ids),
                estimated_tokens=estimated_tokens,
                source_node_ids=source_ids,
            )
        )
    return candidates


def expand_module_definition(
    module: ReusableModuleDefinition,
    page: PageDocument,
) -> tuple[ComponentNode, BehaviorSpec]:
    local_nodes = [
        node for node, _ in _walk_with_parent(module.root)
    ]
    existing_ids = {
        node.id for node, _ in _walk_with_parent(page.root)
    }
    id_map: dict[str, str] = {}
    for node in local_nodes:
        short_name = node.component_id.rsplit(".", maxsplit=1)[-1]
        while True:
            generated = f"{short_name}_{uuid4().hex[:8]}"
            if generated not in existing_ids:
                existing_ids.add(generated)
                id_map[node.id] = generated
                break

    def clone(node: ComponentNode) -> ComponentNode:
        copied = node.model_copy(deep=True)
        copied.id = id_map[node.id]
        copied.children = [clone(child) for child in node.children]
        return copied

    bindings: dict[str, str] = {}
    for key, expression in module.behaviors.bindings.items():
        node_id, separator, prop = key.partition(".")
        if separator and node_id in id_map:
            bindings[f"{id_map[node_id]}.{prop}"] = expression
    events = {}
    for key, actions in module.behaviors.events.items():
        node_id, separator, event_name = key.partition(".")
        if separator and node_id in id_map:
            events[f"{id_map[node_id]}.{event_name}"] = [
                action.model_copy(
                    update={
                        "params": _replace_node_ids(
                            action.params,
                            id_map,
                        )
                    }
                )
                for action in deepcopy(actions)
            ]
    return (
        clone(module.root),
        BehaviorSpec(bindings=bindings, events=events),
    )
