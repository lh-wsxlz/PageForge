import json

from fastapi.testclient import TestClient

from app.database import Database
from app.main import app
from app.schemas.integration import (
    ApiOperationSpec,
    ScriptModuleRuntimeView,
)
from app.schemas.page import (
    ActionSpec,
    ActionType,
    PageDocument,
)
from app.services import live_assets
from app.services.component_registry import load_example_page
from app.services.export_service import ProjectExportService
from app.services.integration_references import (
    collect_page_integration_refs,
)
from app.services.page_validator import PageValidator
from app.services.script_compiler import ScriptCompilerService
from app.workspace_repository import WorkspaceRepository


SCRIPT_SOURCE = """export async function run(
  input: Record<string, unknown>,
): Promise<unknown> {
  return { ok: Boolean(input.value), value: input.value };
}
"""


def make_repository() -> WorkspaceRepository:
    repository = WorkspaceRepository(Database("sqlite:///:memory:"))
    repository.ensure_default_workspace(load_example_page())
    return repository


def test_script_compiler_returns_runtime_code_without_executing_it() -> None:
    compiler = ScriptCompilerService()
    result = compiler.compile(SCRIPT_SOURCE)

    assert result.valid
    assert result.compiled_source is not None
    assert "exports.run" in result.compiled_source
    blocked = compiler.compile(
        "export async function run() { return fetch('/secret'); }"
    )
    assert not blocked.valid
    assert any("网络" in issue for issue in blocked.issues)


def test_page_references_require_exact_immutable_module_versions(
    monkeypatch,
) -> None:
    repository = make_repository()
    monkeypatch.setattr(live_assets, "_repository", repository)
    compiled = ScriptCompilerService().compile(SCRIPT_SOURCE).compiled_source
    assert compiled is not None
    repository.save_script_module_version(
        script_id="script.login-validation",
        version="1.0.0",
        summary="v1",
        title="登录校验",
        description="校验账号和密码。",
        source=SCRIPT_SOURCE,
        compiled_source=compiled,
    )
    repository.save_script_module_version(
        script_id="script.login-validation",
        version="1.0.1",
        summary="v2",
        title="登录校验",
        description="第二版。",
        source=SCRIPT_SOURCE,
        compiled_source=compiled,
    )
    page = PageDocument.model_validate(load_example_page())
    event_key = next(iter(page.behaviors.events))
    page.behaviors.events[event_key] = [
        ActionSpec(
            type=ActionType.RUN_SCRIPT,
            params={
                "scriptId": "script.login-validation",
                "scriptVersion": "1.0.0",
                "input": {"value": "$state.query"},
                "resultPath": "validation",
            },
        )
    ]

    assert PageValidator().validate(page).valid
    scripts, api_operations = collect_page_integration_refs(page)
    assert scripts == {("script.login-validation", "1.0.0")}
    assert api_operations == set()

    page.behaviors.events[event_key][0].params["scriptVersion"] = "9.9.9"
    invalid = PageValidator().validate(page)
    assert not invalid.valid
    assert any(
        issue.code == "unknown_module_version"
        for issue in invalid.issues
    )


def test_referenced_module_cannot_be_deleted_and_export_uses_pinned_version(
    monkeypatch,
) -> None:
    repository = make_repository()
    monkeypatch.setattr(live_assets, "_repository", repository)
    compiled = ScriptCompilerService().compile(SCRIPT_SOURCE).compiled_source
    assert compiled is not None
    repository.save_script_module_version(
        script_id="script.login-validation",
        version="1.0.0",
        summary="v1",
        title="登录校验",
        description="校验账号和密码。",
        source=SCRIPT_SOURCE,
        compiled_source=compiled,
    )
    operation = ApiOperationSpec(
        id="api.login",
        version="1.0.0",
        title="登录",
        method="POST",
        path="/api/auth/login",
    )
    repository.save_api_operation_version(
        operation_id=operation.id,
        version=operation.version,
        summary="创建登录接口",
        definition=operation.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
    )
    page = PageDocument.model_validate(load_example_page())
    event_key = next(iter(page.behaviors.events))
    page.behaviors.events[event_key] = [
        ActionSpec(
            type=ActionType.RUN_SCRIPT,
            params={
                "scriptId": "script.login-validation",
                "scriptVersion": "1.0.0",
                "input": {},
            },
        ),
        ActionSpec(
            type=ActionType.REQUEST,
            params={
                "operationId": "api.login",
                "operationVersion": "1.0.0",
                "body": {"username": "$state.username"},
                "resultPath": "session",
            },
        ),
    ]
    repository.save_page(page, label="引用集成模块")

    deleted, references = repository.delete_integration_module(
        "script.login-validation",
        "script",
    )
    assert not deleted
    assert any("script.login-validation@1.0.0" in item for item in references)

    files = ProjectExportService().build_files(
        page,
        [],
        script_modules=[
            ScriptModuleRuntimeView(
                id="script.login-validation",
                version="1.0.0",
                title="登录校验",
                compiled_source=compiled,
            )
        ],
        api_operations=[operation],
    )
    exported_scripts = json.loads(files["src/script-modules.json"])
    exported_apis = json.loads(files["src/api-operations.json"])
    assert exported_scripts[0]["version"] == "1.0.0"
    assert "compiledSource" in exported_scripts[0]
    assert exported_apis[0]["id"] == "api.login"
    assert "public/script-sandbox.html" in files


def test_integration_api_versions_are_server_assigned_and_stale_edits_conflict() -> None:
    client = TestClient(app)
    script_id = "script.api-version-test"
    created = client.post(
        "/api/script-modules",
        json={
            "id": script_id,
            "summary": "创建测试脚本",
            "title": "测试脚本",
            "description": "版本测试",
            "source": SCRIPT_SOURCE,
        },
    )
    assert created.status_code == 200
    assert created.json()["version"] == "1.0.0"

    updated = client.post(
        "/api/script-modules",
        json={
            "id": script_id,
            "baseVersion": "1.0.0",
            "summary": "更新测试脚本",
            "title": "测试脚本",
            "description": "版本测试 v2",
            "source": SCRIPT_SOURCE,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == "1.0.1"

    stale = client.post(
        "/api/script-modules",
        json={
            "id": script_id,
            "baseVersion": "1.0.0",
            "summary": "旧客户端覆盖",
            "title": "测试脚本",
            "description": "不应覆盖",
            "source": SCRIPT_SOURCE,
        },
    )
    assert stale.status_code == 409
    versions = client.get(f"/api/script-modules/{script_id}/versions")
    assert [item["version"] for item in versions.json()] == [
        "1.0.1",
        "1.0.0",
    ]
    assert client.delete(f"/api/script-modules/{script_id}").status_code == 200
    archived_version = client.get(
        f"/api/script-modules/{script_id}/versions/1.0.0"
    )
    assert archived_version.status_code == 200
    assert script_id not in {
        item["id"] for item in client.get("/api/script-modules").json()
    }

    operation_id = "api.version-test"
    created_api = client.post(
        "/api/api-operations",
        json={
            "id": operation_id,
            "summary": "创建登录接口",
            "title": "登录",
            "method": "POST",
            "path": "/api/auth/login",
            "authMode": "cookie",
            "headers": {"X-Client": "pageforge"},
            "timeoutMs": 5000,
            "responseMode": "json",
        },
    )
    assert created_api.status_code == 200
    updated_api = client.post(
        "/api/api-operations",
        json={
            "id": operation_id,
            "baseVersion": "1.0.0",
            "summary": "更新登录接口",
            "title": "登录",
            "method": "POST",
            "path": "/api/v2/auth/login",
            "authMode": "cookie",
            "headers": {},
            "timeoutMs": 5000,
            "responseMode": "json",
        },
    )
    assert updated_api.status_code == 200
    assert updated_api.json()["version"] == "1.0.1"
    assert client.delete(f"/api/api-operations/{operation_id}").status_code == 200


def test_agent_integration_generation_returns_unsaved_drafts() -> None:
    client = TestClient(app)

    script = client.post(
        "/api/agent/script/generate",
        json={"instruction": "校验登录表单不能为空"},
    )
    operation = client.post(
        "/api/agent/api-operation/generate",
        json={"instruction": "创建登录接口并使用 Cookie 认证"},
    )

    assert script.status_code == 200
    assert script.json()["id"] == "script.login-validation"
    assert script.json()["baseVersion"] is None
    assert "export async function run" in script.json()["source"]
    assert operation.status_code == 200
    assert operation.json()["id"] == "api.login"
    assert operation.json()["authMode"] == "cookie"
    assert operation.json()["baseVersion"] is None
