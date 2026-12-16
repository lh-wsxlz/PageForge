from __future__ import annotations

import re
from copy import deepcopy
from typing import Protocol

from app.schemas.agent import AgentContext, AgentPlan
from app.schemas.component import (
    CodePatchRequest,
    ComponentFilePatch,
    ComponentPropDefinition,
    CustomComponentManifest,
)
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
        if any(word in instruction for word in ("登录页", "登录页面", "login page")):
            return AgentPlan(
                intent="createLoginPage",
                summary="使用现有组件创建一个可交互的登录页面演示。",
            )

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

        raise AgentModelError(
            "FakeAgentModel 只支持新增按钮、页面改名和登录页演示。"
        )

    def generate_patch(
        self,
        context: AgentContext,
        plan: AgentPlan,
    ) -> PagePatch:
        if plan.intent == "createLoginPage":
            return self._login_page_patch(context, plan)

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

    def _login_page_patch(
        self,
        context: AgentContext,
        plan: AgentPlan,
    ) -> PagePatch:
        manifests = load_component_manifests()
        required = {
            component_id: manifests.get(component_id)
            for component_id in (
                "layout.column",
                "content.card",
                "content.text",
                "form.input",
                "action.button",
            )
        }
        if any(manifest is None for manifest in required.values()):
            raise AgentModelError("Login page components are not registered.")

        def default_props(
            component_id: str,
            **overrides: object,
        ) -> dict[str, object]:
            manifest = required[component_id]
            assert manifest is not None
            props = {
                prop["name"]: deepcopy(prop["default"])
                for prop in manifest["props"]
            }
            props.update(overrides)
            return props

        operations: list[dict[str, object]] = [
            {"op": "removeNode", "nodeId": child.id}
            for child in context.page.root.children
        ]
        operations.extend(
            [
                {"op": "setPageName", "name": "登录"},
                {
                    "op": "updateNodeProps",
                    "nodeId": context.page.root.id,
                    "props": {"background": "#eef2f1"},
                },
                {
                    "op": "setPageState",
                    "replace": True,
                    "state": {
                        "username": "",
                        "password": "",
                        "submitted": False,
                    },
                },
                {"op": "clearPageBehaviors"},
                {
                    "op": "insertNode",
                    "targetId": context.page.root.id,
                    "position": "inside",
                    "tempId": "login_shell",
                    "node": {
                        "componentId": "layout.column",
                        "componentVersion": required["layout.column"]["version"],
                        "displayName": "登录居中区域",
                        "props": default_props("layout.column", gap=20),
                        "style": {
                            "size": {"minHeight": "100%"},
                            "spacing": {
                                "padding": {
                                    "top": "64px",
                                    "bottom": "64px",
                                }
                            },
                            "layout": {
                                "align": "center",
                                "justify": "center",
                            },
                        },
                    },
                },
                {
                    "op": "insertNode",
                    "targetId": "login_shell",
                    "position": "inside",
                    "tempId": "login_card",
                    "node": {
                        "componentId": "content.card",
                        "componentVersion": required["content.card"]["version"],
                        "presetId": "preset.content.info-card",
                        "presetVersion": "1.0.0",
                        "displayName": "登录卡片",
                        "props": {
                            "title": "欢迎回来",
                            "description": "登录后继续管理你的页面。",
                        },
                        "style": {
                            "size": {
                                "width": "100%",
                                "maxWidth": "440px",
                            }
                        },
                    },
                },
                {
                    "op": "insertNode",
                    "targetId": "login_card",
                    "position": "inside",
                    "tempId": "login_form",
                    "node": {
                        "componentId": "layout.column",
                        "componentVersion": required["layout.column"]["version"],
                        "displayName": "登录表单",
                        "props": default_props("layout.column", gap=12),
                    },
                },
                {
                    "op": "insertNode",
                    "targetId": "login_form",
                    "position": "inside",
                    "tempId": "login_username",
                    "node": {
                        "componentId": "form.input",
                        "componentVersion": required["form.input"]["version"],
                        "displayName": "账号输入",
                        "props": default_props(
                            "form.input",
                            type="text",
                            placeholder="邮箱或用户名",
                            value="",
                        ),
                    },
                },
                {
                    "op": "insertNode",
                    "targetId": "login_form",
                    "position": "inside",
                    "tempId": "login_password",
                    "node": {
                        "componentId": "form.input",
                        "componentVersion": required["form.input"]["version"],
                        "displayName": "密码输入",
                        "props": default_props(
                            "form.input",
                            type="password",
                            placeholder="密码",
                            value="",
                        ),
                    },
                },
                {
                    "op": "insertNode",
                    "targetId": "login_form",
                    "position": "inside",
                    "tempId": "login_hint",
                    "node": {
                        "componentId": "content.text",
                        "componentVersion": required["content.text"]["version"],
                        "props": default_props(
                            "content.text",
                            text="这是使用现有组件生成的登录页演示。",
                            variant="caption",
                        ),
                    },
                },
                {
                    "op": "insertNode",
                    "targetId": "login_form",
                    "position": "inside",
                    "tempId": "login_submit",
                    "node": {
                        "componentId": "action.button",
                        "componentVersion": required["action.button"]["version"],
                        "displayName": "登录按钮",
                        "props": default_props(
                            "action.button",
                            text="登录",
                            variant="primary",
                            disabled=False,
                        ),
                    },
                },
                {
                    "op": "setBinding",
                    "nodeId": "login_username",
                    "prop": "value",
                    "expression": "$state.username",
                },
                {
                    "op": "setEvent",
                    "nodeId": "login_username",
                    "event": "change",
                    "actions": [
                        {
                            "type": "setState",
                            "params": {
                                "path": "username",
                                "value": "$event.target.value",
                            },
                        }
                    ],
                },
                {
                    "op": "setBinding",
                    "nodeId": "login_password",
                    "prop": "value",
                    "expression": "$state.password",
                },
                {
                    "op": "setEvent",
                    "nodeId": "login_password",
                    "event": "change",
                    "actions": [
                        {
                            "type": "setState",
                            "params": {
                                "path": "password",
                                "value": "$event.target.value",
                            },
                        }
                    ],
                },
                {
                    "op": "setBinding",
                    "nodeId": "login_submit",
                    "prop": "disabled",
                    "expression": "$state.submitted",
                },
                {
                    "op": "setEvent",
                    "nodeId": "login_submit",
                    "event": "click",
                    "actions": [
                        {
                            "type": "setState",
                            "params": {
                                "path": "submitted",
                                "value": True,
                            },
                        },
                        {
                            "type": "showToast",
                            "params": {
                                "message": "登录表单已提交（演示）",
                            },
                        },
                    ],
                },
            ]
        )
        return PagePatch.model_validate(
            {
                "patchVersion": 1,
                "baseRevision": context.base_revision,
                "summary": plan.summary,
                "operations": operations,
            }
        )

    def generate_component(
        self,
        instruction: str,
        existing: CodePatchRequest | None = None,
    ) -> CodePatchRequest:
        if not any(
            word in instruction.casefold()
            for word in ("登录", "login")
        ):
            raise AgentModelError(
                "FakeAgentModel 目前只支持生成登录卡片组件。"
            )

        if existing is not None:
            component_id = existing.manifest.id
            parts = [
                int(part)
                for part in existing.manifest.version.split(".")
            ]
            parts[2] += 1
            version = ".".join(str(part) for part in parts)
            base_version = existing.manifest.version
        else:
            component_id = "custom.login-panel"
            version = "1.0.0"
            base_version = None

        manifest = CustomComponentManifest(
            id=component_id,
            version=version,
            name="LoginPanel",
            title="登录面板",
            description="可复用的受控登录卡片组件。",
            accepts_children=True,
            props=[
                ComponentPropDefinition(
                    name="title",
                    label="标题",
                    type="string",
                    default="欢迎回来",
                ),
                ComponentPropDefinition(
                    name="description",
                    label="说明",
                    type="string",
                    default="登录后继续管理你的页面。",
                ),
            ],
            entry_file="index.vue",
        )
        return CodePatchRequest(
            base_version=base_version,
            summary=f"生成或更新登录面板组件 v{version}。",
            manifest=manifest,
            files=[
                ComponentFilePatch(
                    path="index.vue",
                    content="""<template>
  <section class="login-panel">
    <header>
      <span>PAGEFORGE ACCESS</span>
      <h2>{{ title }}</h2>
      <p>{{ description }}</p>
    </header>
    <div class="login-panel__body">
      <slot />
    </div>
  </section>
</template>

<script setup lang="ts">
import "./style.css";

withDefaults(
  defineProps<{
    title?: string;
    description?: string;
  }>(),
  {
    title: "欢迎回来",
    description: "登录后继续管理你的页面。",
  },
);
</script>
""",
                ),
                ComponentFilePatch(
                    path="style.css",
                    content=""".login-panel {
  width: min(100%, 420px);
  padding: 28px;
  background: #ffffff;
  border: 1px solid #dfe5e8;
  border-radius: 18px;
  box-shadow: 0 18px 48px rgba(23, 32, 38, 0.12);
}

.login-panel header {
  display: grid;
  gap: 8px;
}

.login-panel header span {
  color: #2455e6;
  font-size: 11px;
  letter-spacing: 0.08em;
}

.login-panel h2,
.login-panel p {
  margin: 0;
}

.login-panel p {
  color: #667780;
}

.login-panel__body {
  margin-top: 22px;
}
""",
                ),
            ],
        )
