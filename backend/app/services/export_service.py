from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from app.schemas.page import PageDocument
from app.schemas.component import CustomComponentManifest
from app.schemas.integration import (
    ApiOperationSpec,
    ScriptModuleRuntimeView,
)
from app.schemas.workspace import DesignTokenAsset


PROJECT_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_SOURCE = PROJECT_ROOT / "frontend" / "src"
FRONTEND_PUBLIC = PROJECT_ROOT / "frontend" / "public"
CONTRACTS_SOURCE = PROJECT_ROOT / "contracts"


class ProjectExportService:
    def build_files(
        self,
        page: PageDocument,
        tokens: list[DesignTokenAsset],
        custom_components: list[
            tuple[CustomComponentManifest, list[dict[str, str]]]
        ] | None = None,
        script_modules: list[ScriptModuleRuntimeView] | None = None,
        api_operations: list[ApiOperationSpec] | None = None,
    ) -> dict[str, str]:
        custom_components = custom_components or []
        script_modules = script_modules or []
        api_operations = api_operations or []
        page_data = page.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        )
        token_data = [
            token.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )
            for token in tokens
        ]
        script_data = [
            item.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )
            for item in script_modules
        ]
        api_data = [
            item.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )
            for item in api_operations
        ]
        files = {
            "index.html": _INDEX_HTML,
            "package.json": _PACKAGE_JSON,
            "tsconfig.json": _TSCONFIG,
            "vite.config.ts": _VITE_CONFIG,
            "README.md": _EXPORT_README,
            "src/main.ts": _MAIN_TS,
            "src/vite-env.d.ts": (
                FRONTEND_SOURCE / "vite-env.d.ts"
            ).read_text(encoding="utf-8"),
            "src/App.vue": self._app_vue(bool(custom_components)),
            "src/custom-components.ts": self._custom_component_registry(
                custom_components
            ),
            "src/page.json": json.dumps(
                page_data,
                ensure_ascii=False,
                indent=2,
            ),
            "src/design-tokens.json": json.dumps(
                token_data,
                ensure_ascii=False,
                indent=2,
            ),
            "src/script-modules.json": json.dumps(
                script_data,
                ensure_ascii=False,
                indent=2,
            ),
            "src/api-operations.json": json.dumps(
                api_data,
                ensure_ascii=False,
                indent=2,
            ),
        }
        source_map = {
            "types/page.ts": "src/types/page.ts",
            "types/component.ts": "src/types/component.ts",
            "runtime/expression.ts": "src/runtime/expression.ts",
            "runtime/apiRuntime.ts": "src/runtime/apiRuntime.ts",
            "runtime/scriptRuntime.ts": "src/runtime/scriptRuntime.ts",
            "runtime/usePageRuntime.ts": "src/runtime/usePageRuntime.ts",
            "behavior/actions.ts": "src/behavior/actions.ts",
            "styles/pageStyle.ts": "src/styles/pageStyle.ts",
            "registry/components.ts": "src/registry/components.ts",
            "components/NodeView.vue": "src/components/NodeView.vue",
            "components/PageRenderer.vue": "src/components/PageRenderer.vue",
            "editor/pageOperations.ts": "src/editor/pageOperations.ts",
            "styles.css": "src/styles.css",
        }
        for source, target in source_map.items():
            files[target] = (FRONTEND_SOURCE / source).read_text(
                encoding="utf-8"
            )
        files["src/styles.css"] += _EXPORT_CSS
        files["public/script-sandbox.html"] = (
            FRONTEND_PUBLIC / "script-sandbox.html"
        ).read_text(encoding="utf-8")
        files[".env.example"] = _EXPORT_ENV_EXAMPLE
        files["contracts/components.json"] = (
            CONTRACTS_SOURCE / "components.json"
        ).read_text(encoding="utf-8")
        files["contracts/actions.json"] = (
            CONTRACTS_SOURCE / "actions.json"
        ).read_text(encoding="utf-8")
        for manifest, component_files in custom_components:
            base = f"src/custom/{manifest.id}/{manifest.version}"
            manifest_data = manifest.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )
            files[f"{base}/manifest.json"] = json.dumps(
                manifest_data,
                ensure_ascii=False,
                indent=2,
            )
            for file in component_files:
                files[f"{base}/{file['path']}"] = file["content"]
        return files

    def build_zip(
        self,
        page: PageDocument,
        tokens: list[DesignTokenAsset],
        custom_components: list[
            tuple[CustomComponentManifest, list[dict[str, str]]]
        ] | None = None,
        script_modules: list[ScriptModuleRuntimeView] | None = None,
        api_operations: list[ApiOperationSpec] | None = None,
    ) -> bytes:
        files = self.build_files(
            page,
            tokens,
            custom_components,
            script_modules,
            api_operations,
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(
            buffer,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            for path in sorted(files):
                info = zipfile.ZipInfo(
                    path,
                    date_time=(2024, 1, 1, 0, 0, 0),
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, files[path].encode("utf-8"))
        return buffer.getvalue()

    def filename(self, page: PageDocument) -> str:
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", page.id).strip("-")
        return f"{safe or 'pageforge-export'}.zip"

    @staticmethod
    def _app_vue(has_custom_components: bool) -> str:
        custom_import = (
            """import {
  customComponents,
  customManifests,
} from "./custom-components";\n"""
            if has_custom_components
            else ""
        )
        custom_bindings = (
            """      :custom-components="customComponents"
      :custom-manifests="customManifests"\n"""
            if has_custom_components
            else ""
        )
        return """<script setup lang="ts">
import { ref } from "vue";

import PageRenderer from "@/components/PageRenderer.vue";
import { usePageRuntime } from "@/runtime/usePageRuntime";
import type {
  ApiOperationSpec,
  PageDocument,
  ScriptModuleRuntime,
} from "@/types/page";

__CUSTOM_IMPORT__
import apiOperationsJson from "./api-operations.json";
import pageJson from "./page.json";
import scriptModulesJson from "./script-modules.json";
import tokenJson from "./design-tokens.json";

const page = ref<PageDocument>(pageJson as unknown as PageDocument);
const apiOperations =
  apiOperationsJson as unknown as ApiOperationSpec[];
const scriptModules =
  scriptModulesJson as unknown as ScriptModuleRuntime[];
const runtime = usePageRuntime(page, {
  apiOperations,
  scriptModules,
});
const { toast, modal, dispatchEvent, closeToast, closeModal } = runtime;

function tokenVariable(tokenId: string): string {
  return `--pf-${tokenId.replace(/[^a-zA-Z0-9_-]/g, "-")}`;
}

const tokenStyle = Object.fromEntries(
  (tokenJson as Array<{ id: string; value: string }>).map((token) => [
    tokenVariable(token.id),
    token.value,
  ]),
);

function handleRuntimeEvent(
  nodeId: string,
  eventName: string,
  payload: unknown,
  scope?: Record<string, unknown>,
): void {
  void dispatchEvent(nodeId, eventName, payload, scope);
}
</script>

<template>
  <main class="export-shell" :style="tokenStyle">
    <PageRenderer
      :nodes="[page.root]"
      :runtime="runtime"
      :interactive="true"
__CUSTOM_BINDINGS__
      @runtime-event="handleRuntimeEvent"
    />

    <Transition name="runtime-toast">
      <button
        v-if="toast"
        class="runtime-toast"
        type="button"
        aria-live="polite"
        @click="closeToast"
      >
        {{ toast.message }}
      </button>
    </Transition>

    <Transition name="runtime-modal">
      <div
        v-if="modal"
        class="runtime-modal-backdrop"
        @click.self="closeModal"
      >
        <section
          class="runtime-modal"
          role="dialog"
          aria-modal="true"
          :aria-label="modal.title"
        >
          <h2>{{ modal.title }}</h2>
          <p>{{ modal.message }}</p>
          <button type="button" @click="closeModal">关闭</button>
        </section>
      </div>
    </Transition>
  </main>
</template>
""".replace("__CUSTOM_IMPORT__", custom_import).replace(
            "__CUSTOM_BINDINGS__",
            custom_bindings,
        )

    @staticmethod
    def _custom_component_registry(
        custom_components: list[
            tuple[CustomComponentManifest, list[dict[str, str]]]
        ],
    ) -> str:
        imports: list[str] = []
        components: list[str] = []
        manifests: list[str] = []
        for index, (manifest, _) in enumerate(custom_components):
            entry = manifest.entry_file.removesuffix(".vue")
            component_key = f"{manifest.id}@{manifest.version}"
            imports.append(
                f'import Component{index} from '
                f'"@/custom/{manifest.id}/{manifest.version}/{entry}.vue";'
            )
            components.append(
                f'  "{component_key}": Component{index},'
            )
            manifest_data = manifest.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )
            manifests.append(
                f'  "{component_key}": '
                f'{json.dumps(manifest_data, ensure_ascii=False)} '
                f"as unknown as ComponentManifest,"
            )
        return (
            'import type { Component } from "vue";\n'
            'import type { ComponentManifest } from "@/types/page";\n\n'
            + "\n".join(imports)
            + "\n\nexport const customComponents: Record<string, Component> = {\n"
            + "\n".join(components)
            + "\n};\n\nexport const customManifests: "
            + "Record<string, ComponentManifest> = {\n"
            + "\n".join(manifests)
            + "\n};\n"
        )


_EXPORT_CSS = """

body {
  overflow: auto;
}

#app {
  min-height: 100vh;
}

.export-shell {
  min-height: 100vh;
  padding: 24px;
  background: var(--ice);
}

.export-shell > .node--page {
  min-height: calc(100vh - 48px);
}
"""


_INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta
      http-equiv="Content-Security-Policy"
      content="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' https: http:; font-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'none'"
    />
    <meta name="description" content="PageForge exported page" />
    <title>PageForge Export</title>
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/src/main.ts"></script>
  </body>
</html>
"""


_MAIN_TS = """import { createApp } from "vue";

import App from "./App.vue";
import "./styles.css";

createApp(App).mount("#app");
"""


_PACKAGE_JSON = """{
  "name": "pageforge-export",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "vue-tsc --noEmit && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "vue": "^3.5.13"
  },
  "devDependencies": {
    "@vitejs/plugin-vue": "^5.2.1",
    "typescript": "~5.7.2",
    "vite": "^6.1.0",
    "vue-tsc": "^3.4.0"
  }
}
"""


_VITE_CONFIG = """import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
      "@contracts": fileURLToPath(new URL("./contracts", import.meta.url)),
    },
  },
});
"""


_TSCONFIG = """{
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
      "@/*": ["src/*"],
      "@contracts/*": ["contracts/*"]
    }
  },
  "include": ["src/**/*.ts", "src/**/*.d.ts", "src/**/*.vue"]
}
"""


_EXPORT_README = """# PageForge 导出页面

这是一个可独立运行的 Vue 3 + Vite 单页面工程。

```powershell
npm install
npm run dev
npm run build
```

页面结构位于 `src/page.json`，设计 Token 位于 `src/design-tokens.json`。
接口定义和脚本模块分别位于 `src/api-operations.json` 与
`src/script-modules.json`，都按页面引用的精确版本导出。

复制 `.env.example` 为 `.env`，并按部署环境设置 `VITE_PAGE_API_BASE`。
永久密钥不能写入本工程；登录凭证应由后端 Cookie 或页面运行时的临时状态提供。
"""


_EXPORT_ENV_EXAMPLE = """# API operations are requested relative to this URL.
VITE_PAGE_API_BASE=
"""
