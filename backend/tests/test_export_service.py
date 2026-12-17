import io
import os
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path

from app.schemas.page import PageDocument
from app.schemas.component import CustomComponentManifest
from app.schemas.integration import (
    ApiOperationSpec,
    ScriptModuleRuntimeView,
)
from app.schemas.workspace import DesignTokenAsset
from app.services.component_registry import load_example_page
from app.services.export_service import ProjectExportService


def test_export_is_deterministic_and_contains_runtime_files() -> None:
    page = PageDocument.model_validate(load_example_page())
    tokens = [
        DesignTokenAsset(
            id="color.primary",
            label="品牌主色",
            value="#2455e6",
        )
    ]
    service = ProjectExportService()

    files = service.build_files(page, tokens)
    first = service.build_zip(page, tokens)
    second = service.build_zip(page, tokens)

    assert first == second
    assert {
        "package.json",
        "vite.config.ts",
        "src/App.vue",
        "src/page.json",
        "src/design-tokens.json",
        "src/runtime/usePageRuntime.ts",
        "src/components/PageRenderer.vue",
        "contracts/components.json",
    } <= set(files)
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert "src/App.vue" in archive.namelist()


def test_exported_vue_project_builds_with_vite() -> None:
    page = PageDocument.model_validate(load_example_page())
    service = ProjectExportService()
    custom_manifest = CustomComponentManifest(
        id="custom.export-badge",
        version="1.0.0",
        name="ExportBadge",
        title="导出徽章",
        entry_file="index.vue",
    )
    files = service.build_files(
        page,
        [],
        [
            (
                custom_manifest,
                [
                    {
                        "path": "index.vue",
                        "content": (
                            "<template>"
                            "<span class=\"export-badge\">Export</span>"
                            "</template>"
                        ),
                    }
                ],
            )
        ],
        script_modules=[
            ScriptModuleRuntimeView(
                id="script.export-test",
                version="1.0.0",
                title="导出脚本",
                compiled_source="exports.run = async (input) => input;",
            )
        ],
        api_operations=[
            ApiOperationSpec(
                id="api.export-test",
                version="1.0.0",
                title="导出接口",
                method="GET",
                path="/api/export-test",
            )
        ],
    )
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    fixture_name = f".export-build-{uuid.uuid4().hex[:8]}"
    target = frontend / fixture_name
    try:
        for relative, content in files.items():
            path = target / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        env = dict(os.environ)
        bins = str(frontend / "node_modules" / ".bin")
        env["PATH"] = bins + os.pathsep + env.get("PATH", "")
        result = subprocess.run(
            ["npm.cmd", "run", "build"],
            cwd=target,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        assert result.returncode == 0, (
            f"Export build failed:\n{result.stdout}\n{result.stderr}"
        )
        assert (target / "dist" / "index.html").is_file()
        assert (target / "dist" / "script-sandbox.html").is_file()
        assert (target / "src" / "custom-components.ts").is_file()
    finally:
        shutil.rmtree(target, ignore_errors=True)
