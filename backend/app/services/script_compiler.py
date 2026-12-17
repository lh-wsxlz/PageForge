from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from app.schemas.integration import ScriptCompileResult


PROJECT_ROOT = Path(__file__).resolve().parents[3]
TYPESCRIPT_ROOT = PROJECT_ROOT / "frontend" / "node_modules" / "typescript"

_BLOCKED_PATTERNS: list[tuple[str, str]] = [
    (r"\bfetch\s*\(", "脚本不能直接发起网络请求，请使用接口动作。"),
    (r"\bXMLHttpRequest\b", "脚本不能直接发起网络请求。"),
    (r"\bWebSocket\b", "脚本不能直接建立 WebSocket。"),
    (r"\bEventSource\b", "脚本不能直接建立 EventSource。"),
    (r"\bWorker\b", "脚本不能创建后台线程。"),
    (r"\b(?:Image|Audio|Video)\b", "脚本不能创建媒体或网络资源对象。"),
    (r"\bsendBeacon\s*\(", "脚本不能直接发送网络请求。"),
    (r"\beval\s*\(", "脚本不能使用 eval。"),
    (r"\bnew\s+Function\b", "脚本不能创建动态函数。"),
    (r"\bimport\s*\(", "脚本不能使用动态 import。"),
    (r"\brequire\s*\(", "脚本不能加载外部模块。"),
    (r"\bprocess\b", "脚本不能访问 Node.js process。"),
    (r"\b(?:Deno|Bun)\b", "脚本不能访问宿主运行时。"),
    (r"\bwindow\b", "脚本不能访问宿主 window。"),
    (r"\bdocument\b", "脚本不能访问宿主 document。"),
    (r"\blocation\b", "脚本不能访问宿主 location。"),
    (r"\bnavigator\b", "脚本不能访问宿主 navigator。"),
    (r"\bopen\s*\(", "脚本不能打开新窗口。"),
    (r"\blocalStorage\b", "脚本不能访问宿主存储。"),
    (r"\bsessionStorage\b", "脚本不能访问宿主存储。"),
    (r"\bglobalThis\b", "脚本不能访问宿主全局对象。"),
    (r"\b(?:top|parent)\b", "脚本不能访问父窗口。"),
]
_IMPORT_PATTERN = re.compile(
    r"""(?:from\s+|import\s+)["']([^"']+)["']"""
)
_RUN_EXPORT_PATTERN = re.compile(
    r"\bexport\s+(?:async\s+)?function\s+run\s*\("
)

_NODE_COMPILER = r"""
const fs = require("fs");
const payload = JSON.parse(fs.readFileSync(0, "utf8"));
const ts = require(payload.typescriptPath);
const result = ts.transpileModule(payload.source, {
  fileName: payload.fileName,
  reportDiagnostics: true,
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    strict: true,
    esModuleInterop: true
  }
});
const issues = (result.diagnostics || [])
  .filter((item) => item.category === ts.DiagnosticCategory.Error)
  .map((item) => ts.flattenDiagnosticMessageText(item.messageText, "\n"));
process.stdout.write(JSON.stringify({ issues, code: result.outputText }));
"""


class ScriptCompilerService:
    def __init__(self, timeout_seconds: int = 20) -> None:
        self._timeout = timeout_seconds

    def compile(self, source: str) -> ScriptCompileResult:
        issues: list[str] = []
        if not _RUN_EXPORT_PATTERN.search(source):
            issues.append(
                "脚本必须导出 run 函数，例如 export async function run(input) {}。"
            )
        for pattern, message in _BLOCKED_PATTERNS:
            if re.search(pattern, source, flags=re.IGNORECASE):
                issues.append(message)
        if _IMPORT_PATTERN.search(source):
            issues.append("脚本模块必须自包含，不能 import 其他模块。")
        if issues:
            return ScriptCompileResult(valid=False, issues=issues)

        node = shutil.which("node")
        if node is None:
            return ScriptCompileResult(
                valid=False,
                issues=["本机未找到 Node.js，无法校验脚本语法。"],
            )
        if not (TYPESCRIPT_ROOT / "package.json").is_file():
            return ScriptCompileResult(
                valid=False,
                issues=["前端 TypeScript 依赖不存在，无法校验脚本语法。"],
            )

        try:
            result = subprocess.run(
                [node, "-e", _NODE_COMPILER],
                input=json.dumps(
                    {
                        "typescriptPath": TYPESCRIPT_ROOT.as_posix(),
                        "source": source,
                        "fileName": "pageforge-module.ts",
                    }
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return ScriptCompileResult(
                valid=False,
                issues=[f"脚本编译检查失败：{str(error)[:300]}"],
            )

        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()[-800:]
            return ScriptCompileResult(
                valid=False,
                issues=[detail or "Node.js 脚本编译检查失败。"],
            )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            return ScriptCompileResult(
                valid=False,
                issues=["脚本编译服务返回了无法识别的结果。"],
            )
        diagnostics = [
            str(item)
            for item in payload.get("issues", [])
            if str(item).strip()
        ]
        if diagnostics:
            return ScriptCompileResult(
                valid=False,
                issues=diagnostics[:8],
            )
        compiled = str(payload.get("code", "")).strip()
        if not compiled:
            return ScriptCompileResult(
                valid=False,
                issues=["脚本没有生成可执行代码。"],
            )
        if not re.search(r"\bexports\.run\s*=", compiled):
            return ScriptCompileResult(
                valid=False,
                issues=["脚本必须实际导出 run 函数。"],
            )
        return ScriptCompileResult(
            valid=True,
            compiled_source=compiled,
        )
