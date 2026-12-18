from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path, PurePosixPath

from app.schemas.workspace import ExportCheck, ExportVerificationResult
from app.services.export_service import PROJECT_ROOT


FRONTEND_ROOT = PROJECT_ROOT / "frontend"
REQUIRED_EXPORT_FILES = (
    "index.html",
    "package.json",
    "tsconfig.json",
    "vite.config.ts",
    "src/main.ts",
    "src/App.vue",
    "src/page.json",
    "src/design-tokens.json",
    "src/script-modules.json",
    "src/api-operations.json",
    "src/components/PageRenderer.vue",
    "src/runtime/usePageRuntime.ts",
    "contracts/components.json",
)
IMPORT_PATTERN = re.compile(
    r"""(?:from\s+|import\s*\(\s*|import\s+)["']([^"']+)["']"""
)
LOCAL_SUFFIXES = ("", ".ts", ".vue", ".json", ".css")


class ProjectExportVerifier:
    """Validate exported files, then run the fixed Vue template build."""

    def verify(
        self,
        files: dict[str, str],
        *,
        run_build: bool = True,
        timeout_seconds: float = 90.0,
    ) -> ExportVerificationResult:
        started = time.perf_counter()
        checks = [
            self._check_required_files(files),
            self._check_json_files(files),
            self._check_local_imports(files),
        ]
        if run_build:
            build_check = self._run_build(
                files,
                timeout_seconds=timeout_seconds,
            )
        else:
            build_check = ExportCheck(
                code="vue_build",
                status="skipped",
                message="本次仅执行导出结构检查。",
            )
        checks.append(build_check)
        structural_valid = all(
            check.status == "passed"
            for check in checks
            if check.code != "vue_build"
        )
        return ExportVerificationResult(
            valid=structural_valid and build_check.status != "failed",
            build_checked=build_check.status in {"passed", "failed"},
            duration_ms=round(
                (time.perf_counter() - started) * 1000
            ),
            checks=checks,
        )

    @staticmethod
    def _check_required_files(
        files: dict[str, str],
    ) -> ExportCheck:
        missing = [
            path
            for path in REQUIRED_EXPORT_FILES
            if not files.get(path, "").strip()
        ]
        if missing:
            return ExportCheck(
                code="required_files",
                status="failed",
                message="导出缺少关键文件：" + "、".join(missing),
            )
        return ExportCheck(
            code="required_files",
            status="passed",
            message=f"关键文件齐全，共导出 {len(files)} 个文件。",
        )

    @staticmethod
    def _check_json_files(files: dict[str, str]) -> ExportCheck:
        invalid: list[str] = []
        for path, content in files.items():
            if not path.endswith(".json"):
                continue
            try:
                json.loads(content)
            except (TypeError, ValueError):
                invalid.append(path)
        if invalid:
            return ExportCheck(
                code="json_assets",
                status="failed",
                message=(
                    "以下 JSON 无法解析："
                    + "、".join(sorted(invalid))
                ),
            )
        return ExportCheck(
            code="json_assets",
            status="passed",
            message="页面、资源及工程配置 JSON 均有效。",
        )

    @staticmethod
    def _check_local_imports(files: dict[str, str]) -> ExportCheck:
        missing: list[str] = []
        for path, content in files.items():
            if not path.startswith("src/") or not path.endswith(
                (".ts", ".vue", ".js")
            ):
                continue
            for specifier in IMPORT_PATTERN.findall(content):
                if specifier.startswith(("./", "../", "@/", "@contracts/")):
                    if not ProjectExportVerifier._resolves(
                        path,
                        specifier,
                        files,
                    ):
                        missing.append(f"{path} -> {specifier}")
                elif specifier != "vue":
                    missing.append(f"{path} -> {specifier}")
        if missing:
            return ExportCheck(
                code="local_imports",
                status="failed",
                message=(
                    "存在无法解析或不安全的导入："
                    + "；".join(missing[:8])
                ),
            )
        return ExportCheck(
            code="local_imports",
            status="passed",
            message="导出代码中的本地导入均能解析，未引入外部包。",
        )

    @staticmethod
    def _resolves(
        source_path: str,
        specifier: str,
        files: dict[str, str],
    ) -> bool:
        if specifier.startswith("@/"):
            base = PurePosixPath("src") / specifier[2:]
        elif specifier.startswith("@contracts/"):
            base = PurePosixPath("contracts") / specifier.removeprefix(
                "@contracts/"
            )
        else:
            base = PurePosixPath(source_path).parent / specifier
        normalized = _normalize_path(base)
        if normalized is None:
            return False
        candidates = [normalized + suffix for suffix in LOCAL_SUFFIXES]
        candidates.extend(
            f"{normalized}/index{suffix}"
            for suffix in (".ts", ".vue", ".js")
        )
        return any(candidate in files for candidate in candidates)

    @staticmethod
    def _run_build(
        files: dict[str, str],
        *,
        timeout_seconds: float,
    ) -> ExportCheck:
        if not FRONTEND_ROOT.is_dir():
            return ExportCheck(
                code="vue_build",
                status="skipped",
                message="找不到前端模板目录，未执行构建。",
            )
        npm = (
            shutil.which("npm.cmd")
            or shutil.which("npm")
        )
        bins = FRONTEND_ROOT / "node_modules" / ".bin"
        if npm is None or not bins.is_dir():
            return ExportCheck(
                code="vue_build",
                status="skipped",
                message="当前环境没有 npm 或前端依赖，仅完成结构校验。",
            )

        target = Path(
            tempfile.mkdtemp(
                prefix=".export-verify-",
                dir=FRONTEND_ROOT,
            )
        )
        try:
            for relative, content in files.items():
                normalized = _normalize_path(
                    PurePosixPath(relative)
                )
                if normalized is None:
                    return ExportCheck(
                        code="vue_build",
                        status="failed",
                        message=f"导出包含非法路径：{relative}",
                    )
                output = target / normalized
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")

            env = dict(os.environ)
            env["PATH"] = str(bins) + os.pathsep + env.get("PATH", "")
            env["CI"] = "1"
            env["NO_COLOR"] = "1"
            result = subprocess.run(
                [npm, "run", "build"],
                cwd=target,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
            if result.returncode == 0 and (
                target / "dist" / "index.html"
            ).is_file():
                return ExportCheck(
                    code="vue_build",
                    status="passed",
                    message="导出工程通过 vue-tsc 类型检查和 Vite 生产构建。",
                )
            output = (
                result.stderr.strip()
                or result.stdout.strip()
                or f"构建进程退出码：{result.returncode}"
            )
            return ExportCheck(
                code="vue_build",
                status="failed",
                message=f"导出工程构建失败：{output[-2000:]}",
            )
        except subprocess.TimeoutExpired:
            return ExportCheck(
                code="vue_build",
                status="failed",
                message=(
                    "导出工程构建超时，已终止临时构建进程。"
                ),
            )
        finally:
            shutil.rmtree(target, ignore_errors=True)


def _normalize_path(path: PurePosixPath) -> str | None:
    parts: list[str] = []
    for part in path.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)
