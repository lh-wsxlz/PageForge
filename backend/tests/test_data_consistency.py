from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from app.database import (
    ComponentVersionRecord,
    Database,
    IntegrationModuleRecord,
)
from app.schemas.page import ComponentNode, PageDocument
from app.services.component_references import collect_component_refs
from app.services.component_registry import load_example_page
from app.services.live_assets import (
    configure_asset_repository,
    runtime_component_versions,
    runtime_components,
)
from app.services.page_validator import PageValidator
from app.workspace_repository import WorkspaceRepository


def _db_url(tmp_path) -> str:
    return f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"


def _old_schema(url: str) -> None:
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE integration_module_versions ("
                "id INTEGER PRIMARY KEY, module_id VARCHAR(120) NOT NULL, "
                "kind VARCHAR(20) NOT NULL, version VARCHAR(40) NOT NULL, "
                "title VARCHAR(120) NOT NULL, "
                "description VARCHAR(500) NOT NULL, definition JSON NOT NULL, "
                "source TEXT, compiled_source TEXT, "
                "created_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE component_versions ("
                "id INTEGER PRIMARY KEY, component_id VARCHAR(120) NOT NULL, "
                "version VARCHAR(40) NOT NULL, manifest JSON NOT NULL, "
                "source_code TEXT, compiled BOOLEAN NOT NULL, "
                "created_at DATETIME NOT NULL)"
            )
        )
    engine.dispose()


def test_existing_tables_receive_idempotent_archived_columns(
    tmp_path,
) -> None:
    url = _db_url(tmp_path)
    _old_schema(url)

    database = Database(url)
    Database(url)

    inspector = inspect(database.engine)
    assert "archived" in {
        column["name"]
        for column in inspector.get_columns("integration_module_versions")
    }
    assert "archived" in {
        column["name"]
        for column in inspector.get_columns("component_versions")
    }
    with database.sessions() as session:
        module = IntegrationModuleRecord(
            module_id="script.test",
            kind="script",
            version="1.0.0",
            title="测试脚本",
            description="",
            definition={},
            source="",
            compiled_source="",
        )
        component = ComponentVersionRecord(
            component_id="custom.test",
            version="1.0.0",
            manifest={},
            compiled=False,
        )
        session.add_all([module, component])
        session.commit()
        assert module.archived is False
        assert component.archived is False


def test_custom_component_versions_survive_updates_and_archiving() -> None:
    database = Database("sqlite:///:memory:")
    repository = WorkspaceRepository(database)
    repository.ensure_default_workspace(load_example_page())

    def manifest(version: str) -> dict:
        return {
            "id": "custom.retained-card",
            "version": version,
            "name": "RetainedCard",
            "title": "保留版本卡片",
            "description": "",
            "category": "custom",
            "acceptsChildren": False,
            "events": [],
            "props": [],
            "entryFile": "index.vue",
        }

    repository.save_component_version(
        "custom.retained-card",
        "1.0.0",
        manifest("1.0.0"),
        compiled=True,
    )
    repository.save_component_version(
        "custom.retained-card",
        "2.0.0",
        manifest("2.0.0"),
        compiled=True,
    )
    assert repository.delete_component("custom.retained-card") is True

    page = PageDocument.model_validate(load_example_page())
    page.root.children.append(
        ComponentNode(
            id="retained_card",
            component_id="custom.retained-card",
            component_version="1.0.0",
            props={},
            children=[],
        )
    )
    assert collect_component_refs(page) >= {
        ("custom.retained-card", "1.0.0")
    }

    previous_repository = configure_asset_repository(repository)
    try:
        assert "custom.retained-card" not in runtime_components()
        assert (
            "custom.retained-card",
            "1.0.0",
        ) in runtime_component_versions()
        validation = PageValidator().validate(page)
        assert not [
            issue
            for issue in validation.issues
            if issue.code
            in {
                "unknown_component",
                "unsupported_component_version",
            }
        ]
    finally:
        configure_asset_repository(previous_repository)


def test_export_contains_only_the_exact_custom_component_version() -> None:
    from app.main import app, workspace_repository

    def manifest(version: str) -> dict:
        return {
            "id": "custom.export-version",
            "version": version,
            "name": "ExportVersion",
            "title": "导出版本测试",
            "description": "",
            "category": "custom",
            "acceptsChildren": False,
            "events": [],
            "props": [],
            "entryFile": "index.vue",
        }

    for version in ("1.0.0", "2.0.0"):
        workspace_repository.save_component_version(
            "custom.export-version",
            version,
            manifest(version),
            compiled=True,
            files=[
                {
                    "path": "index.vue",
                    "content": (
                        "<template><p>"
                        f"{version}"
                        "</p></template>"
                    ),
                }
            ],
        )

    page = PageDocument.model_validate(load_example_page())
    page.id = "page_export_custom_version"
    page.root.children.append(
        ComponentNode(
            id="export_version_node",
            component_id="custom.export-version",
            component_version="1.0.0",
            props={},
            children=[],
        )
    )
    response = TestClient(app).post(
        "/api/export",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )
        },
    )

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
    assert (
        "src/custom/custom.export-version/1.0.0/index.vue" in names
    )
    assert (
        "src/custom/custom.export-version/2.0.0/index.vue" not in names
    )
