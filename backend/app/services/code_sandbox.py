from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any

from app.schemas.component import (
    CodeValidationIssue,
    CodeValidationResult,
    ComponentFilePatch,
    CustomComponentManifest,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
DEFAULT_SANDBOX_ROOT = FRONTEND_ROOT / ".code-sandbox"
PREVIEW_CACHE_VERSION = "3"

BLOCKED_PATTERNS: list[tuple[str, str, str]] = [
    (r"\bfetch\s*\(", "network_api", "禁止调用 fetch。"),
    (r"\bXMLHttpRequest\b", "network_api", "禁止使用 XMLHttpRequest。"),
    (r"\bWebSocket\b", "network_api", "禁止使用 WebSocket。"),
    (r"\bEventSource\b", "network_api", "禁止使用 EventSource。"),
    (r"sendBeacon\s*\(", "network_api", "禁止调用 sendBeacon。"),
    (r"\beval\s*\(", "dynamic_code", "禁止使用 eval。"),
    (r"\bnew\s+Function\b", "dynamic_code", "禁止使用 Function 构造器。"),
    (r"\bimport\s*\(", "dynamic_code", "禁止动态 import。"),
    (r"\brequire\s*\(", "node_api", "禁止使用 require。"),
    (r"\bprocess\.", "node_api", "禁止访问 Node process。"),
    (r"\bchild_process\b", "node_api", "禁止访问子进程。"),
    (r"\bdocument\.cookie\b", "storage", "禁止读取 Cookie。"),
    (r"\blocalStorage\b", "storage", "禁止访问 localStorage。"),
    (r"\bsessionStorage\b", "storage", "禁止访问 sessionStorage。"),
    (r"\bwindow\.(?:parent|top)\b", "frame_escape", "禁止访问父窗口。"),
    (r"\bv-html\b", "unsafe_template", "禁止使用 v-html。"),
    (r"javascript\s*:", "unsafe_url", "禁止使用 javascript URL。"),
    (r"https?://", "external_url", "组件源码中禁止硬编码外部 URL。"),
]

IMPORT_PATTERN = re.compile(
    r"""(?:from\s+|import\s+)["']([^"']+)["']"""
)


class CodeSandboxService:
    def __init__(
        self,
        sandbox_root: Path | None = None,
        timeout_seconds: int = 90,
    ) -> None:
        configured = os.getenv("CODE_SANDBOX_ROOT", "").strip()
        self._root = (
            sandbox_root
            or (Path(configured) if configured else DEFAULT_SANDBOX_ROOT)
        )
        self._timeout = timeout_seconds
        self._preview_lock = threading.Lock()

    def ensure_preview(
        self,
        manifest: CustomComponentManifest,
        files: list[ComponentFilePatch],
        cache_key: str,
    ) -> CodeValidationResult:
        """Build a stable cached preview for an immutable component version."""

        digest = hashlib.sha256(
            f"{PREVIEW_CACHE_VERSION}:{cache_key}".encode("utf-8")
        ).hexdigest()[:32]
        preview_id = f"pv_{digest}"
        if self.preview_index(preview_id) is not None:
            return CodeValidationResult(
                valid=True,
                compiled=True,
                preview_id=preview_id,
            )
        with self._preview_lock:
            if self.preview_index(preview_id) is not None:
                return CodeValidationResult(
                    valid=True,
                    compiled=True,
                    preview_id=preview_id,
                )
            return self.validate(
                manifest,
                files,
                preview_id=preview_id,
            )

    def validate(
        self,
        manifest: CustomComponentManifest,
        files: list[ComponentFilePatch],
        preview_id: str | None = None,
    ) -> CodeValidationResult:
        issues = self._static_checks(manifest, files)
        if issues:
            return CodeValidationResult(
                valid=False,
                compiled=False,
                issues=issues,
            )

        artifact_id = preview_id or f"pv_{uuid.uuid4().hex}"
        project_dir = self._project_dir(artifact_id)
        try:
            self._write_preview_project(
                project_dir,
                manifest,
                files,
            )
            ok, output = self._run_build(project_dir)
            if not ok:
                return CodeValidationResult(
                    valid=False,
                    compiled=False,
                    preview_id=artifact_id,
                    issues=[
                        CodeValidationIssue(
                            code="build_failed",
                            path="component",
                            message=output[-1800:],
                        )
                    ],
                )
            return CodeValidationResult(
                valid=True,
                compiled=True,
                preview_id=artifact_id,
            )
        except OSError as error:
            return CodeValidationResult(
                valid=False,
                compiled=False,
                issues=[
                    CodeValidationIssue(
                        code="sandbox_error",
                        path="component",
                        message=str(error)[:500],
                    )
                ],
            )
        finally:
            if project_dir.exists() and not (
                project_dir / "dist" / "index.html"
            ).is_file():
                shutil.rmtree(project_dir, ignore_errors=True)

    def preview_index(self, preview_id: str) -> Path | None:
        path = self._dist_dir(preview_id) / "index.html"
        return path if path.is_file() else None

    def preview_asset(
        self,
        preview_id: str,
        asset_path: str,
    ) -> Path | None:
        dist = self._dist_dir(preview_id).resolve()
        candidate = (dist / asset_path).resolve()
        if (
            not candidate.is_relative_to(dist)
            or not candidate.is_file()
        ):
            return None
        return candidate

    def _project_dir(self, preview_id: str) -> Path:
        if not re.fullmatch(r"pv_[0-9a-f]{32}", preview_id):
            raise ValueError("Invalid preview id.")
        return self._root / preview_id

    def _dist_dir(self, preview_id: str) -> Path:
        if not re.fullmatch(r"pv_[0-9a-f]{32}", preview_id):
            return self._root / "invalid"
        return self._root / preview_id / "dist"

    def _static_checks(
        self,
        manifest: CustomComponentManifest,
        files: list[ComponentFilePatch],
    ) -> list[CodeValidationIssue]:
        issues: list[CodeValidationIssue] = []
        paths = {item.path for item in files}
        if manifest.entry_file not in paths:
            issues.append(
                CodeValidationIssue(
                    code="missing_entry",
                    path=manifest.entry_file,
                    message="入口组件文件不存在。",
                )
            )
        total_size = 0
        for file in files:
            total_size += len(file.content.encode("utf-8"))
            if file.path.endswith((".js", ".mjs", ".cjs", ".json")):
                issues.append(
                    CodeValidationIssue(
                        code="unsupported_extension",
                        path=file.path,
                        message="自定义组件只允许 .vue、.ts 和 .css 文件。",
                    )
                )
            for match in IMPORT_PATTERN.finditer(file.content):
                specifier = match.group(1)
                if specifier == "vue":
                    continue
                if not specifier.startswith("."):
                    issues.append(
                        CodeValidationIssue(
                            code="dependency_not_allowed",
                            path=file.path,
                            message=f"依赖 {specifier} 不在白名单中，只允许 vue。",
                        )
                    )
                    continue
                base = Path(file.path).parent
                resolved = (base / specifier).as_posix()
                normalized = Path(os.path.normpath(resolved)).as_posix()
                if normalized not in paths:
                    issues.append(
                        CodeValidationIssue(
                            code="missing_relative_import",
                            path=file.path,
                            message=f"相对依赖 {specifier} 未包含在 CodePatch 中。",
                        )
                    )
            for pattern, code, message in BLOCKED_PATTERNS:
                if re.search(pattern, file.content, flags=re.IGNORECASE):
                    issues.append(
                        CodeValidationIssue(
                            code=code,
                            path=file.path,
                            message=message,
                        )
                    )
        if total_size > 500_000:
            issues.append(
                CodeValidationIssue(
                    code="component_too_large",
                    path="component",
                    message="自定义组件源代码总大小不能超过 500KB。",
                )
            )
        return issues

    def _write_preview_project(
        self,
        project_dir: Path,
        manifest: CustomComponentManifest,
        files: list[ComponentFilePatch],
    ) -> None:
        if project_dir.exists():
            shutil.rmtree(project_dir)
        (project_dir / "src").mkdir(parents=True)
        for file in files:
            target = project_dir / "src" / "custom" / file.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(file.content, encoding="utf-8")

        package = {
            "name": "pageforge-component-preview",
            "private": True,
            "version": "1.0.0",
            "type": "module",
            "scripts": {
                "build": "vue-tsc --noEmit && vite build",
            },
            "dependencies": {"vue": "^3.5.13"},
            "devDependencies": {
                "@vitejs/plugin-vue": "^5.2.1",
                "typescript": "~5.7.2",
                "vite": "^6.1.0",
                "vue-tsc": "^3.4.0",
            },
        }
        default_props = {
            prop.name: prop.default
            for prop in manifest.props
        }
        project_dir.joinpath("package.json").write_text(
            json.dumps(package, indent=2),
            encoding="utf-8",
        )
        project_dir.joinpath("vite.config.ts").write_text(
            _PREVIEW_VITE_CONFIG,
            encoding="utf-8",
        )
        project_dir.joinpath("tsconfig.json").write_text(
            _PREVIEW_TSCONFIG,
            encoding="utf-8",
        )
        project_dir.joinpath("index.html").write_text(
            _PREVIEW_INDEX,
            encoding="utf-8",
        )
        project_dir.joinpath("src", "main.ts").write_text(
            _PREVIEW_MAIN,
            encoding="utf-8",
        )
        project_dir.joinpath("src", "preview.css").write_text(
            _PREVIEW_CSS,
            encoding="utf-8",
        )
        project_dir.joinpath("src", "App.vue").write_text(
            _preview_app(manifest.entry_file, default_props),
            encoding="utf-8",
        )

    def _run_build(self, project_dir: Path) -> tuple[bool, str]:
        node_bins = FRONTEND_ROOT / "node_modules" / ".bin"
        if not node_bins.is_dir():
            return False, "frontend/node_modules 不存在，无法执行构建校验。"

        safe_env_names = {
            "PATH",
            "SYSTEMROOT",
            "COMSPEC",
            "PATHEXT",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "WINDIR",
        }
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in safe_env_names
        }
        env["PATH"] = str(node_bins) + os.pathsep + env.get("PATH", "")
        env["NODE_ENV"] = "production"
        try:
            result = subprocess.run(
                ["npm.cmd", "run", "build"],
                cwd=project_dir,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return False, str(error)
        output = (result.stdout + "\n" + result.stderr).strip()
        return result.returncode == 0, output


def _preview_app(
    entry_file: str,
    default_props: dict[str, Any],
) -> str:
    entry = entry_file.removesuffix(".vue")
    props = json.dumps(default_props, ensure_ascii=False)
    return f"""<script setup lang="ts">
import {{
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
}} from "vue";

import Component from "@/custom/{entry}.vue";

const defaultProps = {props} as Record<string, unknown>;
const props = ref<Record<string, unknown>>({{ ...defaultProps }});
const previewQuery = new URLSearchParams(window.location.search);
const embedded = previewQuery.has("embedded");
const fill = embedded && previewQuery.has("fill");
let resizeObserver: ResizeObserver | null = null;
let sizeFrame = 0;

function isRecord(value: unknown): value is Record<string, unknown> {{
  return typeof value === "object" && value !== null &&
    !Array.isArray(value);
}}

function notifySize(): void {{
  if (!embedded) {{
    return;
  }}
  if (sizeFrame) {{
    cancelAnimationFrame(sizeFrame);
  }}
  sizeFrame = requestAnimationFrame(() => {{
    sizeFrame = 0;
    const root = document.querySelector<HTMLElement>(".preview-shell");
    const rect = root?.getBoundingClientRect();
    window.parent.postMessage(
      {{
        type: "pageforge:preview-size",
        width: Math.ceil(
          Math.max(
            document.documentElement.scrollWidth,
            document.body.scrollWidth,
            rect?.width ?? 0,
          ),
        ),
        height: Math.ceil(
          Math.max(
            document.documentElement.scrollHeight,
            rect?.height ?? 0,
          ),
        ),
      }},
      "*",
    );
  }});
}}

function onMessage(event: MessageEvent): void {{
  if (event.source !== window.parent) {{
    return;
  }}
  const data = event.data as
    | {{ type?: unknown; props?: unknown }}
    | null;
  if (data?.type === "pageforge:props" && isRecord(data.props)) {{
    props.value = {{ ...defaultProps, ...data.props }};
    void nextTick(notifySize);
  }}
}}

onMounted(() => {{
  if (embedded) {{
    document.documentElement.classList.add("is-embedded");
  }}
  if (fill) {{
    document.documentElement.classList.add("is-fill");
  }}
  window.addEventListener("message", onMessage);
  const root = document.querySelector<HTMLElement>(".preview-shell");
  if (embedded && root && typeof ResizeObserver !== "undefined") {{
    resizeObserver = new ResizeObserver(notifySize);
    resizeObserver.observe(root);
  }}
  window.parent.postMessage(
    {{ type: "pageforge:preview-ready" }},
    "*",
  );
  void nextTick(notifySize);
}});

onBeforeUnmount(() => {{
  resizeObserver?.disconnect();
  window.removeEventListener("message", onMessage);
  if (sizeFrame) {{
    cancelAnimationFrame(sizeFrame);
  }}
}});
</script>

<template>
  <main
    class="preview-shell"
    :class="{{
      'preview-shell--embedded': embedded,
      'preview-shell--fill': fill,
    }}"
  >
    <Component v-bind="props" />
  </main>
</template>
"""


_PREVIEW_INDEX = """<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta
      http-equiv="Content-Security-Policy"
      content="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'none'; font-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'"
    />
    <title>Component Preview</title>
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/src/main.ts"></script>
  </body>
</html>
"""

_PREVIEW_MAIN = """import { createApp } from "vue";

import App from "./App.vue";
import "./preview.css";

createApp(App).mount("#app");
"""

_PREVIEW_CSS = """html,
body,
#app {
  min-height: 100%;
  margin: 0;
}

body {
  background: #eef2f1;
  font-family: "Segoe UI Variable Text", "Microsoft YaHei", sans-serif;
}

.preview-shell {
  min-height: 240px;
  display: grid;
  place-items: center;
  padding: 24px;
}

html.is-embedded,
html.is-embedded body {
  min-height: 0;
  overflow: hidden;
  background: transparent;
}

html.is-embedded #app {
  min-height: 0;
}

html.is-embedded.is-fill,
html.is-embedded.is-fill body,
html.is-embedded.is-fill #app {
  width: 100%;
  height: 100%;
}

.preview-shell--embedded {
  min-height: 0;
  display: block;
  place-items: normal;
  padding: 0;
}

.preview-shell--embedded.preview-shell--fill {
  width: 100%;
  height: 100%;
  overflow: hidden;
}
"""

_PREVIEW_VITE_CONFIG = """import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  plugins: [vue()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
});
"""

_PREVIEW_TSCONFIG = """{
  "compilerOptions": {
    "target": "ES2022",
    "useDefineForClassFields": true,
    "module": "ESNext",
    "moduleResolution": "Bundler",
    "strict": true,
    "jsx": "preserve",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "esModuleInterop": true,
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "skipLibCheck": true,
    "noEmit": true,
    "baseUrl": ".",
    "paths": {
      "@/*": ["src/*"]
    }
  },
  "include": ["src/**/*.ts", "src/**/*.d.ts", "src/**/*.vue"]
}
"""
