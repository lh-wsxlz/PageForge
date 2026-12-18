import shutil
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main_module
from app.schemas.component import (
    CodeValidationResult,
    ComponentFilePatch,
    ComponentPropDefinition,
    CustomComponentManifest,
)
from app.services.code_sandbox import CodeSandboxService


def make_manifest(version: str = "1.0.0") -> CustomComponentManifest:
    return CustomComponentManifest(
        id="custom.login-card",
        version=version,
        name="LoginCard",
        title="登录卡片",
        description="展示标题和插槽的登录卡片。",
        props=[
            ComponentPropDefinition(
                name="title",
                label="标题",
                type="string",
                default="欢迎回来",
            )
        ],
        entry_file="index.vue",
    )


def make_files() -> list[ComponentFilePatch]:
    return [
        ComponentFilePatch(
            path="index.vue",
            content="""<template>
  <section class="login-card">
    <h2>{{ title }}</h2>
    <slot />
  </section>
</template>

<script setup lang="ts">
defineProps<{ title?: string }>();
</script>
""",
        ),
        ComponentFilePatch(
            path="style.css",
            content=""".login-card {
  padding: 24px;
  border-radius: 18px;
  background: #ffffff;
}
""",
        ),
    ]


def test_code_sandbox_compiles_component_and_exposes_isolated_preview() -> None:
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    root = (
        frontend
        / ".code-sandbox"
        / f"test-{uuid.uuid4().hex[:8]}"
    )
    service = CodeSandboxService(sandbox_root=root)
    try:
        manifest = make_manifest()
        files = make_files()
        files[0].content = files[0].content.replace(
            "</script>",
            'import "./style.css";\n</script>',
        )

        result = service.validate(manifest, files)

        assert result.valid is True
        assert result.compiled is True
        assert result.preview_id is not None
        assert service.preview_index(result.preview_id) is not None
        assert service.preview_asset(result.preview_id, "../package.json") is None
        cached = service.ensure_preview(
            manifest,
            files,
            "custom.login-card@1.0.0",
        )
        again = service.ensure_preview(
            manifest,
            files,
            "custom.login-card@1.0.0",
        )
        assert cached.valid is True
        assert cached.preview_id == again.preview_id
        assert cached.preview_id is not None
        assert service.preview_index(cached.preview_id) is not None
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_code_sandbox_rejects_network_and_non_whitelisted_imports(
    tmp_path,
) -> None:
    service = CodeSandboxService(sandbox_root=tmp_path)
    files = [
        ComponentFilePatch(
            path="index.vue",
            content=(
                '<script setup>'
                'import axios from "axios";'
                'fetch("/api/secret");'
                "</script>"
                "<template><div /></template>"
            ),
        )
    ]

    result = service.validate(make_manifest(), files)

    assert result.valid is False
    codes = {issue.code for issue in result.issues}
    assert "network_api" in codes
    assert "dependency_not_allowed" in codes


class FakeSandbox:
    def validate(self, manifest, files):
        return CodeValidationResult(
            valid=True,
            compiled=True,
            preview_id="pv_" + "a" * 32,
        )

    def ensure_preview(self, manifest, files, cache_key):
        return CodeValidationResult(
            valid=True,
            compiled=True,
            preview_id="pv_" + "b" * 32,
        )


def test_custom_component_api_manages_versions_and_deletion(monkeypatch) -> None:
    monkeypatch.setattr(
        main_module,
        "code_sandbox_service",
        FakeSandbox(),
    )
    client = TestClient(main_module.app)
    component_id = f"custom.api-{uuid.uuid4().hex[:8]}"
    manifest = make_manifest().model_dump(
        mode="json",
        by_alias=True,
        exclude_none=True,
    )
    manifest["id"] = component_id
    files = [
        {
            "path": "index.vue",
            "content": "<template><section>{{ title }}</section></template>",
        }
    ]
    payload = {
        "summary": "创建自定义卡片",
        "manifest": manifest,
        "files": files,
    }

    created = client.post(
        "/api/custom-components/versions",
        json=payload,
    )
    preview = client.get(
        (
            f"/api/custom-components/{component_id}/"
            "versions/1.0.0/preview?embedded=1"
        ),
        follow_redirects=False,
    )
    assert preview.status_code == 307
    assert preview.headers["location"] == (
        "/api/custom-components/previews/pv_"
        + "b" * 32
        + "/?embedded=1"
    )
    listed = client.get("/api/custom-components")
    detail = client.get(
        f"/api/custom-components/{component_id}/versions/1.0.0"
    )
    conflict = client.post(
        "/api/custom-components/versions",
        json={
            **payload,
            "baseVersion": "0.9.0",
            "manifest": {**manifest, "version": "1.0.1"},
        },
    )
    deleted = client.delete(
        f"/api/custom-components/{component_id}"
    )

    assert created.status_code == 200
    assert created.json()["saved"] is True
    assert any(
        item["componentId"] == component_id
        for item in listed.json()
    )
    assert detail.status_code == 200
    assert detail.json()["files"][0]["path"] == "index.vue"
    assert conflict.status_code == 409
    assert deleted.json()["deleted"] is True


def test_agent_component_endpoint_returns_unapplied_code_patch() -> None:
    client = TestClient(main_module.app)

    response = client.post(
        "/api/agent/component/generate",
        json={"instruction": "生成一个登录卡片组件"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["manifest"]["id"] == "custom.login-panel"
    assert payload["manifest"]["entryFile"] == "index.vue"
    assert len(payload["files"]) == 2
