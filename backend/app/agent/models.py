from __future__ import annotations

import re
from collections.abc import Callable
from copy import deepcopy
from typing import Protocol

from app.schemas.agent import (
    AgentContext,
    AgentPlan,
    AgentReviewDecision,
    AgentTaskExecution,
    AgentTaskSpec,
)
from app.schemas.changeset import ScriptResourceDraft
from app.schemas.component import (
    CodePatchRequest,
    ComponentFilePatch,
    ComponentPropDefinition,
    CustomComponentManifest,
)
from app.schemas.integration import (
    ApiOperationSaveRequest,
    ScriptModuleSaveRequest,
)
from app.schemas.memory import (
    MemoryCompressionProposal,
    MemoryView,
)
from app.schemas.page import ComponentNode, PageDocument, ValidationIssue
from app.schemas.patch import PagePatch, PatchDiff
from app.services.component_registry import load_component_manifests
from app.services.live_assets import runtime_script_modules


class AgentModelError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str = "model_error",
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after


class AgentBudgetError(AgentModelError):
    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="budget_exhausted",
            retryable=False,
        )


class AgentTimeoutError(AgentModelError):
    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="run_timeout",
            retryable=False,
        )


class AgentCancelledError(Exception):
    pass


class AgentInterruptedError(Exception):
    pass


ControlCheck = Callable[[], bool]


class AgentModel(Protocol):
    name: str

    def plan(
        self,
        context: AgentContext,
        cancel_check: ControlCheck | None = None,
    ) -> AgentPlan: ...

    def execute_task(
        self,
        context: AgentContext,
        plan: AgentPlan,
        task: AgentTaskSpec,
        working_page: PageDocument,
        feedback: list[str] | None = None,
        cancel_check: ControlCheck | None = None,
        interrupt_check: ControlCheck | None = None,
    ) -> AgentTaskExecution: ...

    def generate_patch(
        self,
        context: AgentContext,
        plan: AgentPlan,
    ) -> PagePatch: ...

    def review_task(
        self,
        context: AgentContext,
        plan: AgentPlan,
        task: AgentTaskSpec,
        working_page: PageDocument,
        execution: AgentTaskExecution,
        candidate_page: PageDocument | None,
        diff: PatchDiff | None,
        validation_issues: list[ValidationIssue],
        attempt: int,
        feedback: list[str] | None = None,
        cancel_check: ControlCheck | None = None,
        interrupt_check: ControlCheck | None = None,
    ) -> AgentReviewDecision: ...

    def generate_script(
        self,
        instruction: str,
        existing: ScriptModuleSaveRequest | None = None,
    ) -> ScriptModuleSaveRequest: ...

    def generate_api_operation(
        self,
        instruction: str,
        existing: ApiOperationSaveRequest | None = None,
    ) -> ApiOperationSaveRequest: ...

    def compress_memories(
        self,
        candidates: list[MemoryView],
    ) -> MemoryCompressionProposal: ...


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

    def plan(
        self,
        context: AgentContext,
        cancel_check: ControlCheck | None = None,
    ) -> AgentPlan:
        instruction = context.instruction.casefold()
        if any(
            word in instruction
            for word in ("清空页面", "清空当前页面", "清空全部", "clear page")
        ):
            return AgentPlan(
                intent="clearPage",
                summary="清空当前页面的全部内容、状态、绑定和事件。",
                target_node_id=context.page.root.id,
                target_position="inside",
                goal=context.instruction,
                tasks=[
                    AgentTaskSpec(
                        id="clear-page",
                        title="清空页面内容",
                        objective=(
                            "移除页面根节点下的全部组件，并清理页面状态、"
                            "数据绑定和事件；保留页面名称和根容器。"
                        ),
                        target_node_ids=[context.page.root.id],
                        acceptance_criteria=[
                            "页面仅保留根容器",
                            "页面状态、绑定和事件均已清空",
                        ],
                    )
                ],
            )
        selected = (
            _find_node(context.page.root, context.selected_node_id)
            if context.selected_node_id
            else None
        )
        if (
            selected is not None
            and selected.id != context.page.root.id
            and any(
                word in instruction
                for word in ("删除选中", "删除组件", "删除节点", "remove node")
            )
        ):
            return AgentPlan(
                intent="removeSelected",
                summary=f"删除选中的 {selected.display_name or selected.id} 节点。",
                target_node_id=selected.id,
                goal=context.instruction,
                tasks=[
                    AgentTaskSpec(
                        id="remove-selected",
                        title="删除选中节点",
                        objective=(
                            f"删除节点 {selected.id} 及其全部子节点，"
                            "并清理关联的绑定和事件。"
                        ),
                        target_node_ids=[selected.id],
                        acceptance_criteria=[
                            f"节点 {selected.id} 不再存在于页面中",
                        ],
                    )
                ],
            )
        if any(
            word in instruction
            for word in ("校验脚本", "添加脚本", "validation script")
        ):
            return AgentPlan(
                intent="addValidationScript",
                summary="为查询按钮创建校验脚本并绑定到点击事件。",
                target_node_id="search_button",
                target_position="after",
                goal=context.instruction,
                tasks=[
                    AgentTaskSpec(
                        id="add-validation-script",
                        title="添加查询校验脚本",
                        objective=(
                            "创建受控校验脚本草稿，并让查询按钮事件引用"
                            "该草稿的精确版本。"
                        ),
                        target_node_ids=["search_button"],
                        acceptance_criteria=[
                            "页面和脚本作为同一 ChangeSet 提交",
                            "脚本草稿被按钮事件实际引用",
                        ],
                        artifact_kinds=["page", "script"],
                    )
                ],
                final_acceptance_criteria=[
                    "脚本编译通过且确认后分配精确版本"
                ],
            )

        if any(word in instruction for word in ("登录页", "登录页面", "login page")):
            return AgentPlan(
                intent="createLoginPage",
                summary="使用现有组件创建一个可交互的登录页面演示。",
                goal=context.instruction,
                tasks=[
                    AgentTaskSpec(
                        id="build-login-page",
                        title="搭建登录页面",
                        objective=(
                            "使用现有布局、卡片、输入和按钮组件搭建可交互登录页，"
                            "设置页面状态、数据绑定和提交事件。"
                        ),
                        target_node_ids=[context.page.root.id],
                        acceptance_criteria=[
                            "页面包含账号和密码输入框",
                            "登录按钮会更新页面状态并显示提示",
                        ],
                    )
                ],
                final_acceptance_criteria=[
                    "页面通过结构校验并可预览",
                    "只使用已注册的组件和合法属性",
                ],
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
                goal=context.instruction,
                tasks=[
                    AgentTaskSpec(
                        id="add-button",
                        title="添加操作按钮",
                        objective="在指定目标附近插入一个主要操作按钮。",
                        target_node_ids=[selected.id],
                        acceptance_criteria=["新增一个已注册的按钮组件"],
                    )
                ],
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
                goal=context.instruction,
                tasks=[
                    AgentTaskSpec(
                        id="rename-page",
                        title="修改页面名称",
                        objective=f"将页面名称改为“{match.group(1).strip()}”。",
                        acceptance_criteria=[
                            f"页面名称为“{match.group(1).strip()}”"
                        ],
                    )
                ],
            )

        raise AgentModelError(
            "FakeAgentModel 只支持新增按钮、页面改名、删除节点、"
            "清空页面和登录页演示。"
        )

    def execute_task(
        self,
        context: AgentContext,
        plan: AgentPlan,
        task: AgentTaskSpec,
        working_page: PageDocument,
        feedback: list[str] | None = None,
        cancel_check: ControlCheck | None = None,
        interrupt_check: ControlCheck | None = None,
    ) -> AgentTaskExecution:
        if task.kind in {"read_only", "verification"}:
            return AgentTaskExecution(
                task_id=task.id,
                summary=f"已确认任务“{task.title}”对应的页面状态。",
            )
        if plan.intent == "addValidationScript":
            return self._validation_script_execution(
                context,
                task,
                working_page,
            )
        execution_context = context.model_copy(
            update={
                "page": working_page,
                "previous_issues": [],
            }
        )
        patch = self.generate_patch(execution_context, plan)
        return AgentTaskExecution(
            task_id=task.id,
            summary=f"已完成任务“{task.title}”。",
            patch=patch,
        )

    def _validation_script_execution(
        self,
        context: AgentContext,
        task: AgentTaskSpec,
        working_page: PageDocument,
    ) -> AgentTaskExecution:
        existing = next(
            (
                item
                for item in runtime_script_modules()
                if item.id == "script.query-validation"
            ),
            None,
        )
        key = "query_validation"
        patch = PagePatch.model_validate(
            {
                "patchVersion": 1,
                "baseRevision": context.base_revision,
                "summary": "查询按钮执行校验脚本",
                "operations": [
                    {
                        "op": "setEvent",
                        "nodeId": "search_button",
                        "event": "click",
                        "actions": [
                            {
                                "type": "runScript",
                                "params": {
                                    "scriptId": "script.query-validation",
                                    "scriptVersion": f"draft:{key}",
                                },
                            }
                        ],
                    }
                ],
            }
        )
        draft = ScriptResourceDraft(
            key=key,
            id="script.query-validation",
            mode="update" if existing else "create",
            base_version=existing.version if existing else None,
            summary="生成查询条件校验脚本。",
            title="查询条件校验",
            description="校验搜索输入并返回规范化结果。",
            source="""export async function run(
  input: Record<string, unknown>,
): Promise<unknown> {
  const query = String(input.query ?? "").trim();
  return { ok: query.length > 0, query };
}
""",
        )
        return AgentTaskExecution(
            task_id=task.id,
            summary="已创建脚本草稿并更新查询按钮事件。",
            patch=patch,
            resource_drafts=[draft],
        )

    def review_task(
        self,
        context: AgentContext,
        plan: AgentPlan,
        task: AgentTaskSpec,
        working_page: PageDocument,
        execution: AgentTaskExecution,
        candidate_page: PageDocument | None,
        diff: PatchDiff | None,
        validation_issues: list[ValidationIssue],
        attempt: int,
        feedback: list[str] | None = None,
        cancel_check: ControlCheck | None = None,
        interrupt_check: ControlCheck | None = None,
    ) -> AgentReviewDecision:
        if execution.status == "blocked":
            return AgentReviewDecision(
                decision="fail" if attempt >= task.max_attempts else "revise",
                summary=execution.summary,
                required_changes=["解除阻塞原因后重新执行任务。"],
            )
        if validation_issues:
            return AgentReviewDecision(
                decision="fail" if attempt >= task.max_attempts else "revise",
                summary="候选 Patch 未通过确定性校验。",
                required_changes=[issue.message for issue in validation_issues],
                failed_criteria=[issue.code for issue in validation_issues],
            )
        if task.kind == "mutation" and execution.patch is None:
            return AgentReviewDecision(
                decision="revise",
                summary="任务要求修改页面，但没有提交 PagePatch。",
                required_changes=["提交符合页面契约的 PagePatch。"],
            )
        if task.kind == "mutation" and candidate_page is None:
            return AgentReviewDecision(
                decision="revise",
                summary="没有生成可验证的候选页面。",
                required_changes=["重新执行任务并提交有效 Patch。"],
            )
        if task.kind == "mutation" and diff is None:
            return AgentReviewDecision(
                decision="revise",
                summary="任务没有产生页面变化。",
                required_changes=["生成确实会修改页面的操作。"],
            )
        return AgentReviewDecision(
            decision="pass",
            summary=f"任务“{task.title}”满足执行要求。",
        )

    def generate_patch(
        self,
        context: AgentContext,
        plan: AgentPlan,
    ) -> PagePatch:
        if plan.intent == "clearPage":
            return PagePatch.model_validate(
                {
                    "patchVersion": 1,
                    "baseRevision": context.base_revision,
                    "summary": plan.summary,
                    "operations": [{"op": "clearPageContent"}],
                }
            )

        if plan.intent == "removeSelected":
            if not plan.target_node_id:
                raise AgentModelError("删除操作缺少目标节点。")
            return PagePatch.model_validate(
                {
                    "patchVersion": 1,
                    "baseRevision": context.base_revision,
                    "summary": plan.summary,
                    "operations": [
                        {
                            "op": "removeNode",
                            "nodeId": plan.target_node_id,
                        }
                    ],
                }
            )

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

    def generate_script(
        self,
        instruction: str,
        existing: ScriptModuleSaveRequest | None = None,
    ) -> ScriptModuleSaveRequest:
        if existing is not None:
            return existing.model_copy(
                update={"summary": f"更新脚本：{instruction[:180]}"}
            )
        source = """export async function run(
  input: Record<string, unknown>,
): Promise<unknown> {
  return {
    ok: Boolean(input.username) && Boolean(input.password),
    normalizedUsername: String(input.username ?? "").trim(),
  };
}
"""
        return ScriptModuleSaveRequest(
            id="script.login-validation",
            summary=f"生成脚本：{instruction[:180]}",
            title="登录输入校验",
            description="由离线演示模型生成的纯数据校验脚本。",
            source=source,
        )

    def generate_api_operation(
        self,
        instruction: str,
        existing: ApiOperationSaveRequest | None = None,
    ) -> ApiOperationSaveRequest:
        if existing is not None:
            return existing.model_copy(
                update={"summary": f"更新接口：{instruction[:180]}"}
            )
        is_login = any(
            word in instruction.casefold()
            for word in ("登录", "login", "认证")
        )
        return ApiOperationSaveRequest(
            id="api.login" if is_login else "api.generated-request",
            summary=f"生成接口：{instruction[:180]}",
            title="登录接口" if is_login else "示例接口",
            description="由离线演示模型生成的接口操作。",
            method="POST" if is_login else "GET",
            path="/api/auth/login" if is_login else "/api/example",
            auth_mode="cookie" if is_login else "none",
        )

    def compress_memories(
        self,
        candidates: list[MemoryView],
    ) -> MemoryCompressionProposal:
        selected = candidates[:40]
        if len(selected) < 2:
            raise AgentModelError("可压缩的任务经验不足两条。")
        fragments = [
            " ".join(item.content.split())[:160]
            for item in selected
        ]
        summary = (
            f"历史任务经验压缩（{len(selected)} 条）："
            + "；".join(fragments)
        )[:4000]
        return MemoryCompressionProposal(
            summary=summary,
            source_ids=[item.id for item in selected],
        )
