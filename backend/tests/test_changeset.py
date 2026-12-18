import json

from fastapi.testclient import TestClient

from app.agent.graph import AgentRunService
from app.agent.models import FakeAgentModel
from app.schemas.agent import (
    AgentPlan,
    AgentRequest,
    AgentRunStatus,
    AgentTaskExecution,
    AgentTaskSpec,
)
from app.schemas.changeset import (
    ComponentResourceDraft,
    ScriptResourceDraft,
)
from app.schemas.component import (
    ComponentFilePatch,
    ComponentPropDefinition,
)
from app.schemas.page import ActionSpec, PageDocument
from app.schemas.patch import PagePatch
from app.services.changeset import (
    build_overlay_catalog,
    compile_resource_drafts,
    resolve_draft_references,
    validate_draft_usage,
)
from app.services.component_registry import EXAMPLE_PAGE_PATH
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision
from app import main as app_main
from app.workspace_repository import WorkspaceRepository


def load_page() -> PageDocument:
    raw = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    return PageDocument.model_validate(raw)


class ScriptChangeSetModel(FakeAgentModel):
    script_id = "script.changeset-check"

    def plan(self, context, cancel_check=None) -> AgentPlan:
        return AgentPlan(
            intent="changeset",
            summary="更新按钮并创建登录校验脚本。",
            goal=context.instruction,
            tasks=[
                AgentTaskSpec(
                    id="script-task",
                    title="添加脚本交互",
                    objective="创建校验脚本并绑定到查询按钮。",
                    acceptance_criteria=["按钮事件引用精确脚本版本"],
                    artifact_kinds=["page", "script"],
                )
            ],
            final_acceptance_criteria=["页面与脚本通过 ChangeSet 校验"],
        )

    def execute_task(
        self,
        context,
        plan,
        task,
        working_page,
        feedback=None,
        cancel_check=None,
        interrupt_check=None,
    ) -> AgentTaskExecution:
        patch = PagePatch.model_validate(
            {
                "patchVersion": 1,
                "baseRevision": page_revision(working_page),
                "summary": "按钮执行校验脚本",
                "operations": [
                    {
                        "op": "setEvent",
                        "nodeId": "search_button",
                        "event": "click",
                        "actions": [
                            {
                                "type": "runScript",
                                "params": {
                                    "scriptId": self.script_id,
                                    "scriptVersion": "draft:validate_script",
                                },
                            }
                        ],
                    }
                ],
            }
        )
        return AgentTaskExecution(
            task_id=task.id,
            summary="已创建脚本草稿并更新按钮事件。",
            patch=patch,
            resource_drafts=[
                ScriptResourceDraft(
                    key="validate_script",
                    id="script.changeset-check",
                    mode="create",
                    summary="生成 ChangeSet 校验脚本。",
                    title="ChangeSet 校验",
                    description="验证脚本草稿随页面统一提交。",
                    source=(
                        "export async function run(input: Record<string, unknown>) "
                        ": Promise<unknown> { return { ok: true }; }"
                    ),
                )
            ],
        )


class ScriptUpdateChangeSetModel(ScriptChangeSetModel):
    script_id = "script.changeset-update-conflict"

    def execute_task(
        self,
        context,
        plan,
        task,
        working_page,
        feedback=None,
        cancel_check=None,
        interrupt_check=None,
    ) -> AgentTaskExecution:
        execution = super().execute_task(
            context,
            plan,
            task,
            working_page,
            feedback,
            cancel_check,
            interrupt_check,
        )
        draft = execution.resource_drafts[0].model_copy(
            update={"mode": "update", "base_version": "1.0.0"}
        )
        return execution.model_copy(update={"resource_drafts": [draft]})


class NestedActionsModel(FakeAgentModel):
    def plan(self, context, cancel_check=None) -> AgentPlan:
        return AgentPlan(
            intent="nestedActions",
            summary="为查询按钮添加顺序与条件动作。",
            goal=context.instruction,
            tasks=[
                AgentTaskSpec(
                    id="nested-actions",
                    title="添加嵌套交互",
                    objective="绑定顺序条件动作并保持页面可应用。",
                    acceptance_criteria=["嵌套动作可以完成 ChangeSet 应用"],
                )
            ],
        )

    def execute_task(
        self,
        context,
        plan,
        task,
        working_page,
        feedback=None,
        cancel_check=None,
        interrupt_check=None,
    ) -> AgentTaskExecution:
        return AgentTaskExecution(
            task_id=task.id,
            summary="已添加顺序和条件动作。",
            patch=PagePatch.model_validate(
                {
                    "patchVersion": 1,
                    "baseRevision": page_revision(working_page),
                    "summary": "添加嵌套动作",
                    "operations": [
                        {
                            "op": "setEvent",
                            "nodeId": "search_button",
                            "event": "click",
                            "actions": [
                                {
                                    "type": "sequence",
                                    "params": {
                                        "actions": [
                                            {
                                                "type": "condition",
                                                "params": {
                                                    "condition": {
                                                        "left": "$state.query",
                                                        "operator": "truthy",
                                                    },
                                                    "then": [
                                                        {
                                                            "type": "showToast",
                                                            "params": {
                                                                "message": "有查询词",
                                                            },
                                                        }
                                                    ],
                                                    "else": [],
                                                },
                                            }
                                        ]
                                    },
                                }
                            ],
                        }
                    ],
                }
            ),
        )


def test_overlay_catalog_allows_exact_draft_references() -> None:
    page = load_page()
    draft = ScriptResourceDraft(
        key="demo_script",
        id="script.demo-overlay",
        mode="create",
        summary="演示脚本",
        title="演示脚本",
        source=(
            "export async function run(input: Record<string, unknown>) "
            ": Promise<unknown> { return { ok: true }; }"
        ),
    )
    catalog = build_overlay_catalog([draft])
    patch = PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": page_revision(page),
            "summary": "引用草稿脚本",
            "operations": [
                {
                    "op": "setEvent",
                    "nodeId": "search_button",
                    "event": "click",
                    "actions": [
                        {
                            "type": "runScript",
                            "params": {
                                "scriptId": draft.id,
                                "scriptVersion": "draft:demo_script",
                            },
                        }
                    ],
                }
            ],
        }
    )

    applied = PagePatchApplier().apply(page, patch, catalog)

    assert applied.applied is True
    assert applied.page is not None
    assert validate_draft_usage(applied.page, [draft]) == []
    assert validate_draft_usage(applied.page, []) == []


def test_resolve_draft_references_handles_nested_sequence_condition_actions() -> None:
    page = load_page()
    page.behaviors.events["search_button.click"] = [
        ActionSpec.model_validate({
            "type": "sequence",
            "params": {
                "actions": [
                    {
                        "type": "condition",
                        "params": {
                            "condition": {
                                "left": "$state.query",
                                "operator": "truthy",
                            },
                            "then": [
                                {
                                    "type": "runScript",
                                    "params": {
                                        "scriptId": "script.nested",
                                        "scriptVersion": "draft:nested",
                                    },
                                }
                            ],
                            "else": [
                                {
                                    "type": "setState",
                                    "params": {
                                        "mode": "set",
                                        "path": "filteredOrders",
                                        "value": "$state.orders",
                                    },
                                }
                            ],
                        },
                    }
                ]
            },
        })
    ]

    resolved, issues = resolve_draft_references(
        page,
        {"nested": "1.0.0"},
    )

    assert issues == []
    assert resolved is not None
    condition = (
        resolved.behaviors.events["search_button.click"][0]
        .params["actions"][0]
    )
    run_script = condition["params"]["then"][0]
    assert run_script["params"]["scriptVersion"] == "1.0.0"


def test_fake_model_can_demo_script_changeset_offline() -> None:
    result = AgentRunService(FakeAgentModel()).run(
        AgentRequest(
            page=load_page(),
            instruction="给查询按钮添加校验脚本",
        )
    )

    assert result.status == AgentRunStatus.AWAITING_CONFIRMATION
    assert result.change_set is not None
    assert len(result.change_set.resource_drafts) == 1
    assert result.change_set.resource_drafts[0].kind == "script"
    assert result.change_set.resource_drafts[0].id == (
        "script.query-validation"
    )


def test_component_draft_compiles_and_renders_through_overlay_catalog() -> None:
    page = load_page()
    draft = ComponentResourceDraft(
        key="test_panel",
        id="custom.changeset-panel",
        mode="create",
        summary="创建 ChangeSet 测试面板",
        name="ChangesetPanel",
        title="ChangeSet 面板",
        description="用于验证组件草稿覆盖层。",
        accepts_children=True,
        props=[
            ComponentPropDefinition(
                name="title",
                label="标题",
                type="string",
                default="面板",
            )
        ],
        files=[
            ComponentFilePatch(
                path="index.vue",
                content="""<template>
  <section>
    <h3>{{ title }}</h3>
    <slot />
  </section>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ title?: string }>(), { title: "面板" });
</script>
""",
            )
        ],
    )
    compiled, issues = compile_resource_drafts([draft])
    assert issues == []
    assert compiled["test_panel"].preview_id is not None
    catalog = build_overlay_catalog([draft])
    patch = PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": page_revision(page),
            "summary": "插入自定义组件草稿",
            "operations": [
                {
                    "op": "insertNode",
                    "targetId": page.root.id,
                    "position": "inside",
                    "tempId": "panel",
                    "node": {
                        "componentId": draft.id,
                        "componentVersion": "draft:test_panel",
                        "props": {"title": "草稿面板"},
                    },
                }
            ],
        }
    )

    applied = PagePatchApplier().apply(page, patch, catalog)

    assert applied.applied is True
    assert applied.page is not None
    assert validate_draft_usage(applied.page, [draft]) == []


def test_graph_emits_changeset_without_writing_resource_to_database(
    monkeypatch,
) -> None:
    repo: WorkspaceRepository = app_main.workspace_repository
    page = load_page().model_copy(
        update={"id": "page_changeset_graph"}
    )
    repo.save_page(page, label="ChangeSet Graph 测试")
    monkeypatch.setattr(
        app_main,
        "agent_service",
        AgentRunService(ScriptChangeSetModel()),
    )
    client = TestClient(app_main.app)

    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "给查询按钮添加脚本",
        },
    )

    assert generated.status_code == 200
    body = generated.json()
    assert body["status"] == "awaiting_confirmation"
    assert body["changeSet"]["resourceDrafts"][0]["id"] == (
        "script.changeset-check"
    )
    assert repo.get_script_module(
        "script.changeset-check",
        "1.0.0",
    ) is None

    preview = client.get(
        f"/api/agent/runs/{body['runId']}/changeset"
    )
    assert preview.status_code == 200
    assert preview.json()["resources"][0]["plannedVersion"] == "1.0.0"


def test_apply_changeset_commits_page_and_script_together(
    monkeypatch,
) -> None:
    repo: WorkspaceRepository = app_main.workspace_repository
    page = load_page().model_copy(
        update={"id": "page_changeset_apply"}
    )
    repo.save_page(page, label="ChangeSet 应用测试")
    monkeypatch.setattr(
        app_main,
        "agent_service",
        AgentRunService(ScriptChangeSetModel()),
    )
    client = TestClient(app_main.app)
    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "给查询按钮添加脚本",
        },
    )
    assert generated.status_code == 200
    run_id = generated.json()["runId"]

    applied = client.post(f"/api/agent/runs/{run_id}/apply")

    assert applied.status_code == 200
    applied_body = applied.json()
    assert applied_body["applied"] is True
    assert applied_body["resourceVersions"] == {
        "validate_script": "1.0.0"
    }
    saved_page = repo.get_page("page_changeset_apply")
    script = repo.get_script_module("script.changeset-check", "1.0.0")
    assert saved_page is not None
    assert script is not None
    assert (
        saved_page.behaviors.events["search_button.click"][0]
        .params["scriptVersion"]
        == "1.0.0"
    )
    audit = client.get(f"/api/agent/runs/{run_id}/audit")
    assert audit.status_code == 200
    assert any(
        event["eventType"] == "apply_applied"
        for event in audit.json()
    )
    assert client.post(f"/api/agent/runs/{run_id}/apply").status_code == 409


def test_apply_changeset_accepts_nested_sequence_condition_actions(
    monkeypatch,
) -> None:
    repo: WorkspaceRepository = app_main.workspace_repository
    page = load_page().model_copy(
        update={"id": "page_nested_actions_apply"}
    )
    repo.save_page(page, label="嵌套动作应用测试")
    monkeypatch.setattr(
        app_main,
        "agent_service",
        AgentRunService(NestedActionsModel()),
    )
    client = TestClient(app_main.app)
    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "给查询按钮添加条件提示",
        },
    )
    assert generated.status_code == 200
    run_id = generated.json()["runId"]

    applied = client.post(f"/api/agent/runs/{run_id}/apply")

    assert applied.status_code == 200
    assert applied.json()["applied"] is True
    saved_page = repo.get_page("page_nested_actions_apply")
    assert saved_page is not None
    event = saved_page.behaviors.events["search_button.click"][0]
    condition = event.params["actions"][0]
    assert condition["type"] == "condition"
    assert condition["params"]["then"][0]["type"] == "showToast"


def test_changeset_version_conflict_rolls_back_page_write(
    monkeypatch,
) -> None:
    repo: WorkspaceRepository = app_main.workspace_repository
    page = load_page().model_copy(
        update={"id": "page_changeset_conflict"}
    )
    repo.save_page(page, label="ChangeSet 冲突测试")
    source = (
        "export async function run(input: Record<string, unknown>) "
        ": Promise<unknown> { return { ok: true }; }"
    )
    repo.save_script_module_version(
        script_id="script.changeset-update-conflict",
        version="1.0.0",
        summary="初始脚本",
        title="ChangeSet 校验",
        description="初始版本",
        source=source,
        compiled_source=source,
    )
    monkeypatch.setattr(
        app_main,
        "agent_service",
        AgentRunService(ScriptUpdateChangeSetModel()),
    )
    client = TestClient(app_main.app)
    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "更新脚本",
        },
    )
    assert generated.status_code == 200
    run_id = generated.json()["runId"]

    repo.save_script_module_version(
        script_id="script.changeset-update-conflict",
        version="1.0.1",
        summary="并发更新",
        title="ChangeSet 校验",
        description="并发版本",
        source=source,
        compiled_source=source,
    )
    conflict = client.post(f"/api/agent/runs/{run_id}/apply")

    assert conflict.status_code == 409
    saved_page = repo.get_page("page_changeset_conflict")
    assert saved_page is not None
    assert (
        saved_page.behaviors.events["search_button.click"]
        == page.behaviors.events["search_button.click"]
    )
    assert repo.get_script_module(
        "script.changeset-update-conflict",
        "1.0.2",
    ) is None
