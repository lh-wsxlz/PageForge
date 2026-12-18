from app.database import Database
from app.schemas.workspace import (
    ComponentPresetAsset,
    DesignTokenAsset,
    PresetAssetSnapshot,
)
from app.services.component_registry import load_example_page
from app.services.live_assets import (
    get_runtime_preset,
    runtime_component_source,
    runtime_tokens,
    search_runtime_presets,
)
from app.workspace_repository import WorkspaceRepository


def test_live_assets_keep_default_presets_and_merge_database_assets() -> None:
    repository = WorkspaceRepository(Database("sqlite:///:memory:"))
    repository.ensure_default_workspace(load_example_page())
    repository.sync_presets(
        PresetAssetSnapshot(
            custom_presets=[
                ComponentPresetAsset(
                    id="preset.custom.login",
                    version="1.0.0",
                    component_id="content.card",
                    component_version="1.0.0",
                    title="登录卡片",
                    description="带欢迎语的登录容器",
                    tags=["登录"],
                    props={"title": "欢迎回来"},
                )
            ],
            hidden_preset_ids=["preset.action.secondary-button"],
        )
    )
    repository.sync_tokens(
        [
            DesignTokenAsset(
                id="color.primary",
                label="品牌主色",
                value="#2455e6",
            )
        ]
    )

    presets = search_runtime_presets("", repository)
    login = get_runtime_preset("preset.custom.login", repository)
    tokens = runtime_tokens(repository)

    assert any(
        item["id"] == "preset.action.secondary-button"
        for item in presets
    )
    assert login is not None and login["title"] == "登录卡片"
    assert tokens[0]["cssVariable"] == "var(--pf-color-primary)"


def test_runtime_component_source_reads_exact_custom_version() -> None:
    repository = WorkspaceRepository(Database("sqlite:///:memory:"))
    source = (
        "<script setup lang=\"ts\">\n"
        "const label = 'source-visible'\n"
        "</script>\n<template><div>{{ label }}</div></template>"
    )
    repository.save_component_version(
        "custom.source-test",
        "1.0.0",
        {
            "id": "custom.source-test",
            "version": "1.0.0",
            "name": "SourceTest",
            "title": "源码测试",
            "description": "",
            "category": "custom",
            "acceptsChildren": False,
            "events": [],
            "props": [],
            "entryFile": "index.vue",
        },
        source_code=source,
        compiled=True,
        files=[{"path": "index.vue", "content": source}],
    )

    detail = runtime_component_source(
        "custom.source-test",
        "1.0.0",
        repository,
    )

    assert detail is not None
    assert detail["id"] == "custom.source-test"
    assert detail["version"] == "1.0.0"
    assert detail["entryFile"] == "index.vue"
    assert detail["files"] == [
        {"path": "index.vue", "content": source}
    ]
    assert detail["sourceChars"] == len(source)
