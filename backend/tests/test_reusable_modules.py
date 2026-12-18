from app.agent.graph import AgentRunService
from app.agent.models import FakeAgentModel
from app.database import Database
from app.schemas.agent import AgentRequest
from app.schemas.module import ReusableModuleUpdateRequest
from app.schemas.module import ReusableModuleDefinition
from app.schemas.page import (
    ActionSpec,
    BehaviorSpec,
    ComponentNode,
    PageDocument,
)
from app.schemas.patch import PagePatch
from app.services.component_registry import load_example_page
from app.services.live_assets import (
    runtime_asset_catalog,
    search_runtime_modules,
)
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision
from app.services.reusable_modules import (
    expand_module_definition,
    extract_reuse_candidates,
)
from app.workspace_repository import WorkspaceRepository


def _build_login_page():
    page = PageDocument.model_validate(load_example_page())
    result = AgentRunService(FakeAgentModel()).run(
        AgentRequest(
            page=page,
            instruction="用现有组件做一个登录页面",
        )
    )
    applier = PagePatchApplier()
    working = page
    for patch in result.patches:
        applied = applier.apply(working, patch)
        assert applied.applied and applied.page is not None
        working = applied.page
    return page, working, applier.diff(page, working)


def test_successful_run_extracts_reusable_module_candidate() -> None:
    before, after, diff = _build_login_page()

    candidates = extract_reuse_candidates(
        before,
        after,
        diff,
        "用现有组件做一个登录页面",
    )

    assert candidates
    candidate = candidates[0]
    assert candidate.module_id.startswith("module.")
    assert candidate.node_count >= 2
    assert candidate.estimated_tokens > 20
    assert candidate.root.id == "m0"
    assert len(candidate.source_node_ids) == candidate.node_count


def test_saved_module_can_be_inserted_by_exact_version_and_scoped() -> None:
    before, after, diff = _build_login_page()
    candidates = extract_reuse_candidates(
        before,
        after,
        diff,
        "用现有组件做一个登录页面",
    )
    candidate = candidates[0]
    repository = WorkspaceRepository(Database("sqlite:///:memory:"))
    repository.ensure_default_workspace(load_example_page())
    module, created = repository.save_reusable_module(
        candidate,
        source_page_id=before.id,
        source_run_id="run_test",
    )
    assert created is True
    assert search_runtime_modules("登录", repository)

    page = PageDocument.model_validate(load_example_page())
    patch = PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": page_revision(page),
            "summary": "复用登录模块",
            "operations": [
                {
                    "op": "insertModule",
                    "targetId": "page_root",
                    "position": "inside",
                    "tempId": "login_module",
                    "moduleId": module.id,
                    "moduleVersion": module.version,
                }
            ],
        }
    )
    applied = PagePatchApplier().apply(
        page,
        patch,
        catalog=runtime_asset_catalog(repository),
    )

    assert applied.applied is True
    assert applied.page is not None
    assert "login_module" in applied.id_mappings
    assert applied.diff is not None
    assert len(applied.diff.added_nodes) == module.node_count
    inserted_id = applied.id_mappings["login_module"]
    assert inserted_id != module.root.id


def test_module_management_can_disable_and_delete() -> None:
    before, after, diff = _build_login_page()
    candidate = extract_reuse_candidates(
        before,
        after,
        diff,
        "用现有组件做一个登录页面",
    )[0]
    repository = WorkspaceRepository(Database("sqlite:///:memory:"))
    repository.ensure_default_workspace(load_example_page())
    module, _ = repository.save_reusable_module(candidate)

    updated = repository.update_reusable_module(
        module.id,
        ReusableModuleUpdateRequest(
            title="登录模块",
            enabled=False,
        ),
    )
    assert updated is not None
    assert updated.title == "登录模块"
    assert updated.enabled is False
    assert repository.get_reusable_module(module.id) is None
    assert (
        repository.get_reusable_module(
            module.id,
            include_disabled=True,
        )
        is not None
    )
    assert repository.delete_reusable_module(module.id) is True
    assert repository.list_reusable_modules(include_disabled=True) == []


def test_module_expansion_remaps_local_bindings_and_events() -> None:
    page = PageDocument.model_validate(load_example_page())
    module = ReusableModuleDefinition(
        root=ComponentNode(
            id="m0",
            component_id="layout.container",
            component_version="1.0.0",
            children=[
                ComponentNode(
                    id="m1",
                    component_id="form.input",
                    component_version="1.0.0",
                    props={"placeholder": "搜索"},
                )
            ],
        ),
        behaviors=BehaviorSpec(
            bindings={"m1.value": "$state.query"},
            events={
                "m1.change": [
                    ActionSpec(
                        type="setState",
                        params={
                            "path": "query",
                            "value": "$event.target.value",
                        },
                    )
                ]
            },
        ),
    )

    expanded, behaviors = expand_module_definition(module, page)

    input_id = expanded.children[0].id
    assert input_id != "m1"
    assert behaviors.bindings == {f"{input_id}.value": "$state.query"}
    assert set(behaviors.events) == {f"{input_id}.change"}
