from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, inspect


BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.database import (  # noqa: E402
    AgentRunRecord,
    PageRecord,
    PageVersionRecord,
)
from app.main import (  # noqa: E402
    database,
    memory_service,
    run_state_store,
    workspace_repository,
)
from app.schemas.page import PageDocument  # noqa: E402
from app.schemas.workspace import (  # noqa: E402
    ComponentPresetAsset,
    DesignTokenAsset,
    PresetAssetSnapshot,
)
from app.services.component_registry import load_example_page  # noqa: E402


def main() -> int:
    suffix = uuid4().hex[:8]
    page_id = f"page_mysql_verify_{suffix}"
    component_id = f"custom.mysql-verify-{suffix}"
    run_id = f"run_mysql_verify_{suffix}"
    memory_project = f"project_mysql_verify_{suffix}"
    _, original_presets, original_tokens = workspace_repository.workspace(
        "page_welcome"
    )
    memory_id: int | None = None
    assets_changed = False

    try:
        page = PageDocument.model_validate(load_example_page())
        page.id = page_id
        page.name = "MySQL 验证"
        first = workspace_repository.save_page(page, label="首次保存")
        page.name = "MySQL 验证更新"
        second = workspace_repository.save_page(page, label="页面改名")
        versions = workspace_repository.list_versions(page_id)
        rolled = workspace_repository.rollback_page(
            page_id,
            versions[-1].id,
        )
        loaded = workspace_repository.get_page(page_id)

        workspace_repository.save_component_version(
            component_id,
            "1.0.0",
            {
                "id": component_id,
                "version": "1.0.0",
                "name": "MysqlVerify",
                "title": "验证组件",
                "description": "",
                "category": "custom",
                "acceptsChildren": False,
                "events": [],
                "props": [],
            },
            source_code="<template><div>verify</div></template>",
            compiled=True,
            files=[
                {
                    "path": "index.vue",
                    "content": "<template><div>verify</div></template>",
                }
            ],
        )
        component_files = workspace_repository.component_files(
            component_id,
            "1.0.0",
        )
        components = workspace_repository.latest_components()

        request_data = {
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "MySQL 运行验证",
        }
        workspace_repository.save_run(
            run_id,
            page_id,
            "MySQL 运行验证",
            "awaiting_confirmation",
            request_data,
            result={"status": "awaiting_confirmation"},
        )
        saved_run = workspace_repository.get_run(run_id)

        verify_preset = ComponentPresetAsset(
            id=f"preset.mysql-verify-{suffix}",
            version="1.0.0",
            component_id="content.card",
            component_version="1.0.0",
            title="MySQL 验证预设",
        )
        verify_token = DesignTokenAsset(
            id=f"color.mysql-verify-{suffix}",
            label="MySQL 验证色",
            value="#123456",
        )
        workspace_repository.sync_presets(
            PresetAssetSnapshot(
                custom_presets=[
                    *original_presets.custom_presets,
                    verify_preset,
                ],
                hidden_preset_ids=original_presets.hidden_preset_ids,
            )
        )
        workspace_repository.sync_tokens([*original_tokens, verify_token])
        assets_changed = True
        _, saved_presets, saved_tokens = workspace_repository.workspace(
            "page_welcome"
        )

        memory = memory_service.remember(
            memory_project,
            "preference",
            "MySQL 记忆验证",
        )
        memory_id = memory.id
        found_memory = memory_service.search(
            memory_project,
            "MySQL 记忆验证",
        )

        tables = sorted(inspect(database.engine).get_table_names())
        print("database", database.engine.url.get_backend_name())
        print("tables", len(tables), ",".join(tables))
        print(
            "page_versions",
            first.version,
            second.version,
            rolled[1].version,
            loaded.name if loaded else None,
        )
        print(
            "component_files",
            len(component_files),
            any(item.component_id == component_id for item in components),
        )
        print(
            "run_record",
            saved_run["status"] if saved_run else None,
            saved_run["instruction"] if saved_run else None,
        )
        print(
            "assets",
            any(
                item.id == verify_preset.id
                for item in saved_presets.custom_presets
            ),
            any(item.id == verify_token.id for item in saved_tokens),
        )
        print(
            "memory",
            len(found_memory),
            found_memory[0].content if found_memory else None,
        )
        print("redis_store", type(run_state_store).__name__)
    finally:
        if assets_changed:
            workspace_repository.sync_presets(original_presets)
            workspace_repository.sync_tokens(original_tokens)
        workspace_repository.delete_component(component_id)
        if memory_id is not None:
            memory_service.delete(memory_id)
        with database.sessions() as session:
            session.execute(
                delete(PageVersionRecord).where(
                    PageVersionRecord.page_id == page_id
                )
            )
            session.execute(
                delete(PageRecord).where(PageRecord.id == page_id)
            )
            session.execute(
                delete(AgentRunRecord).where(
                    AgentRunRecord.id == run_id
                )
            )
            session.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
