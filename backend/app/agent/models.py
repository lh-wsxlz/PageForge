from __future__ import annotations

import re
from copy import deepcopy
from typing import Protocol

from app.schemas.agent import AgentContext, AgentPlan
from app.schemas.page import ComponentNode
from app.schemas.patch import PagePatch
from app.services.component_registry import load_component_manifests


class AgentModelError(Exception):
    pass


class AgentModel(Protocol):
    name: str

    def plan(self, context: AgentContext) -> AgentPlan: ...

    def generate_patch(
        self,
        context: AgentContext,
        plan: AgentPlan,
    ) -> PagePatch: ...


def _find_node(node: ComponentNode, node_id: str) -> ComponentNode | None:
    if node.id == node_id:
        return node
    for child in node.children:
        found = _find_node(child, node_id)
        if found:
            return found
    return None


class FakeAgentModel:
    name = "fake-v1"

    def plan(self, context: AgentContext) -> AgentPlan:
        instruction = context.instruction.casefold()
        if any(word in instruction for word in ("按钮", "button")):
            selected = (
                _find_node(context.page.root, context.selected_node_id)
                if context.selected_node_id
                else None
            ) or context.page.root
            manifest = load_component_manifests().get(selected.component_id, {})
            position = "inside" if manifest.get("acceptsChildren") else "after"
            if selected.id == context.page.root.id:
                position = "inside"
            return AgentPlan(
                intent="addButton",
                summary="在目标位置新增一个主要操作按钮。",
                target_node_id=selected.id,
                target_position=position,
            )

        if any(word in instruction for word in ("改名", "名称", "rename")):
            match = re.search(
                r"(?:改名为|命名为|名称(?:改为|改成))\s*[“\"']?([^”\"'，。]+)",
                context.instruction,
            )
            if not match:
                raise AgentModelError("请提供明确的页面名称。")
            return AgentPlan(
                intent="renamePage",
                summary=f"将页面名称改为“{match.group(1).strip()}”。",
            )

        raise AgentModelError("FakeAgentModel 只支持新增按钮和页面改名。")

    def generate_patch(
        self,
        context: AgentContext,
        plan: AgentPlan,
    ) -> PagePatch:
        if plan.intent == "renamePage":
            match = re.search(r"“(.+)”", plan.summary)
            if not match:
                raise AgentModelError("页面名称计划无效。")
            return PagePatch.model_validate(
                {
                    "patchVersion": 1,
                    "baseRevision": context.base_revision,
                    "summary": plan.summary,
                    "operations": [
                        {
                            "op": "setPageName",
                            "name": match.group(1),
                        }
                    ],
                }
            )

        if plan.intent == "addButton":
            manifests = load_component_manifests()
            button = manifests.get("action.button")
            if not button:
                raise AgentModelError("Button component is not registered.")
            props = {
                prop["name"]: deepcopy(prop["default"])
                for prop in button["props"]
            }
            props["text"] = "新按钮"
            return PagePatch.model_validate(
                {
                    "patchVersion": 1,
                    "baseRevision": context.base_revision,
                    "summary": plan.summary,
                    "operations": [
                        {
                            "op": "insertNode",
                            "targetId": plan.target_node_id,
                            "position": plan.target_position,
                            "tempId": "new_button",
                            "node": {
                                "componentId": button["id"],
                                "componentVersion": button["version"],
                                "props": props,
                            },
                        }
                    ],
                }
            )

        raise AgentModelError(f"Unsupported fake intent: {plan.intent}")
