import json

from fastapi.testclient import TestClient

from app.database import Database
from app.main import app
from app.schemas.page import PageDocument
from app.schemas.workspace import (
    ComponentPresetAsset,
    DesignTokenAsset,
    PresetAssetSnapshot,
)
from app.services.component_registry import load_example_page
from app.workspace_repository import WorkspaceRepository


def make_repository() -> WorkspaceRepository:
    repository = WorkspaceRepository(Database("sqlite:///:memory:"))
    repository.ensure_default_workspace(load_example_page())
    return repository


def test_sqlalchemy_repository_saves_versions_and_rolls_back() -> None:
    repository = make_repository()
    page = PageDocument.model_validate(load_example_page())
    original_name = page.name

    unchanged = repository.save_page(page)
    page.name = "订单中心"
    saved = repository.save_page(page, label="页面改名")
    versions = repository.list_versions(page.id)

    assert unchanged.created_version is False
    assert saved.version == 2
    assert saved.created_version is True
    assert [item.version for item in versions[:2]] == [2, 1]

    rolled_back = repository.rollback_page(page.id, versions[-1].id)

    assert rolled_back is not None
    restored, result = rolled_back
    assert result.version == 3
    assert restored.name == original_name
    assert repository.get_page(page.id).name == "PageForge 工作台"


def test_sqlalchemy_repository_syncs_presets_tokens_and_components() -> None:
    repository = make_repository()
    preset = ComponentPresetAsset(
        id="preset.custom.login",
        version="1.0.0",
        component_id="content.card",
        component_version="1.0.0",
        title="登录卡片",
        props={"title": "欢迎回来"},
    )
    snapshot = PresetAssetSnapshot(
        custom_presets=[preset],
        hidden_preset_ids=["preset.action.secondary-button"],
    )
    token = DesignTokenAsset(
        id="color.primary",
        label="主色",
        value="#2455e6",
    )

    repository.sync_presets(snapshot)
    repository.sync_tokens([token])
    repository.save_component_version(
        "custom.login-card",
        "1.0.0",
        {"id": "custom.login-card", "version": "1.0.0"},
        compiled=True,
    )
    _, stored_presets, stored_tokens = repository.workspace("page_welcome")
    components = repository.list_component_versions()

    assert stored_presets.custom_presets[0].id == preset.id
    assert stored_presets.hidden_preset_ids == [
        "preset.action.secondary-button"
    ]
    assert stored_tokens == [token]
    assert components[0].component_id == "custom.login-card"
    assert components[0].compiled is True


def test_workspace_api_saves_page_and_lists_versions() -> None:
    client = TestClient(app)
    page = PageDocument.model_validate(
        json.loads(json.dumps(load_example_page()))
    )
    page.id = "page_api_persistence"
    page.name = "API 持久化"

    saved = client.post(
        "/api/pages/save",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "label": "首次保存",
        },
    )
    versions = client.get(f"/api/pages/{page.id}/versions")
    workspace = client.get("/api/workspace")

    assert saved.status_code == 200
    assert saved.json()["version"] == 1
    assert versions.status_code == 200
    assert versions.json()["items"][0]["label"] == "首次保存"
    assert workspace.status_code == 200
    assert workspace.json()["page"]["id"] == "page_welcome"
