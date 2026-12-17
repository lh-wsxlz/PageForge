import json
import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from sqlalchemy.exc import IntegrityError

from app.agent.chat_model import create_agent_model
from app.agent.graph import AgentRunService
from app.database import Database
from app.memory_service import MemoryService
from app.run_store import create_run_store
from app.schemas.agent import (
    AgentMemorySummary,
    AgentRequest,
    AgentRunCheckpoint,
    AgentRunCancelResult,
    AgentRunControlResult,
    AgentRunEvent,
    AgentRunEventList,
    AgentRunInstructionRequest,
    AgentRunRecord,
    AgentRunResult,
    AgentRunStatus,
    AgentTraceStep,
)
from app.schemas.component import (
    CodePatchRequest,
    CodePatchResult,
    ComponentDeleteResult,
    ComponentGenerationRequest,
    CustomComponentDetail,
    CustomComponentManifest,
    CustomComponentVersionView,
)
from app.schemas.integration import (
    ApiOperationGenerationRequest,
    ApiOperationSaveRequest,
    ApiOperationSpec,
    ApiOperationView,
    IntegrationDeleteResult,
    ScriptGenerationRequest,
    ScriptModuleDetail,
    ScriptModuleRuntimeView,
    ScriptModuleSaveRequest,
)
from app.schemas.page import PageDocument, ValidationResult
from app.schemas.memory import (
    MemoryCleanupResult,
    MemoryCompressionResult,
    MemoryCreateRequest,
    MemoryView,
)
from app.schemas.patch import (
    PageRevision,
    PatchApplyRequest,
    PatchApplyResult,
)
from app.schemas.workspace import (
    ComponentVersionItem,
    DesignTokenAsset,
    DesignTokenSyncRequest,
    PageRollbackRequest,
    PageSaveRequest,
    PageSaveResult,
    PageVersionList,
    PresetAssetSnapshot,
    PresetSyncRequest,
    ProjectExportRequest,
    DEFAULT_PROJECT_ID,
    WorkspaceResponse,
)
from app.services.component_registry import (
    load_component_document,
    load_component_manifests,
    load_example_page,
)
from app.services.code_sandbox import CodeSandboxService
from app.services.component_references import collect_component_refs
from app.services.live_assets import (
    configure_asset_repository,
    get_runtime_preset,
    search_runtime_presets,
)
from app.services.page_validator import PageValidator
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision
from app.services.integration_references import (
    collect_page_integration_refs,
)
from app.services.export_service import ProjectExportService
from app.services.script_compiler import ScriptCompilerService
from app.workspace_repository import WorkspaceRepository


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _database_url() -> str:
    configured = os.getenv("DATABASE_URL", "").strip()
    if configured:
        return configured
    local_path = (PROJECT_ROOT / "data" / "pageforge.db").as_posix()
    return f"sqlite:///{local_path}"

app = FastAPI(
    title="PageForge Agent API",
    version="0.1.0",
    description="Structured page generation and validation API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

validator = PageValidator()
patch_applier = PagePatchApplier()
agent_model = create_agent_model()
database = Database(_database_url())
workspace_repository = WorkspaceRepository(database)
workspace_repository.ensure_default_workspace(load_example_page())
configure_asset_repository(workspace_repository)
memory_service = MemoryService(database)
agent_service = AgentRunService(
    agent_model,
    memory_provider=lambda instruction: [
        AgentMemorySummary(
            id=item.id,
            kind=item.kind,
            content=item.content,
        )
        for item in memory_service.search(
            DEFAULT_PROJECT_ID,
            instruction,
        )
    ],
)
run_state_store = create_run_store()
export_service = ProjectExportService()
code_sandbox_service = CodeSandboxService()
script_compiler_service = ScriptCompilerService()

PREVIEW_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'none'; "
    "font-src 'self'; "
    "frame-src 'none'; "
    "object-src 'none'; "
    "base-uri 'none'"
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "agentModel": agent_model.name}


@app.get("/api/components")
def components() -> dict:
    document = load_component_document()
    custom_components = [
        dict(item.manifest)
        for item in workspace_repository.latest_components()
    ]
    return {
        **document,
        "components": [
            *document["components"],
            *custom_components,
        ],
        "presets": search_runtime_presets(""),
    }


@app.get("/api/components/{component_id}")
def component(component_id: str) -> dict:
    manifest = {
        **load_component_manifests(),
        **{
            item.component_id: dict(item.manifest)
            for item in workspace_repository.latest_components()
        },
    }.get(component_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Component not found.")
    return manifest


@app.get("/api/workspace", response_model=WorkspaceResponse)
def workspace(
    page_id: str = Query("page_welcome", alias="pageId"),
) -> WorkspaceResponse:
    try:
        page, presets, tokens = workspace_repository.workspace(page_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Page not found.") from error
    return WorkspaceResponse(
        project_id=page.project_id,
        page=PageDocument.model_validate(page.document),
        page_version=page.version,
        page_revision=page.revision,
        custom_presets=presets.custom_presets,
        hidden_preset_ids=presets.hidden_preset_ids,
        design_tokens=tokens,
        script_modules=workspace_repository.list_script_runtime_views(),
        api_operations=workspace_repository.list_api_operation_views(),
    )


@app.post("/api/pages/save", response_model=PageSaveResult)
def save_page(request: PageSaveRequest) -> PageSaveResult:
    validation = validator.validate(request.page)
    if not validation.valid:
        raise HTTPException(
            status_code=422,
            detail="；".join(issue.message for issue in validation.issues),
        )
    return workspace_repository.save_page(
        request.page,
        label=request.label,
        create_version=request.create_version,
    )


@app.get(
    "/api/script-modules",
    response_model=list[ScriptModuleDetail],
)
def script_modules() -> list[ScriptModuleDetail]:
    return workspace_repository.latest_script_modules()


@app.get(
    "/api/script-modules/{script_id}/versions",
    response_model=list[ScriptModuleDetail],
)
def script_module_versions(script_id: str) -> list[ScriptModuleDetail]:
    return workspace_repository.script_module_versions(script_id)


@app.get(
    "/api/script-modules/{script_id}/versions/{version}",
    response_model=ScriptModuleDetail,
)
def script_module_version(
    script_id: str,
    version: str,
) -> ScriptModuleDetail:
    item = workspace_repository.get_script_module(script_id, version)
    if item is None:
        raise HTTPException(
            status_code=404,
            detail="脚本模块版本不存在。",
        )
    return item


@app.post(
    "/api/script-modules",
    response_model=ScriptModuleDetail,
)
def save_script_module(
    request: ScriptModuleSaveRequest,
) -> ScriptModuleDetail:
    existing = workspace_repository.script_module_versions(request.id)
    version = _resolve_module_version(
        existing_versions=[item.version for item in existing],
        base_version=request.base_version,
        kind="脚本",
    )
    compiled = script_compiler_service.compile(request.source)
    if not compiled.valid or compiled.compiled_source is None:
        raise HTTPException(
            status_code=422,
            detail="；".join(compiled.issues) or "脚本模块校验失败。",
        )
    try:
        return workspace_repository.save_script_module_version(
            script_id=request.id,
            version=version,
            summary=request.summary,
            title=request.title,
            description=request.description,
            source=request.source,
            compiled_source=compiled.compiled_source,
        )
    except IntegrityError as error:
        raise HTTPException(
            status_code=409,
            detail="脚本模块版本已存在，请刷新后重试。",
        ) from error


@app.delete(
    "/api/script-modules/{script_id}",
    response_model=IntegrationDeleteResult,
)
def delete_script_module(script_id: str) -> IntegrationDeleteResult:
    deleted, references = workspace_repository.delete_integration_module(
        script_id,
        "script",
    )
    if references:
        raise HTTPException(
            status_code=409,
            detail=(
                "脚本仍被页面版本引用，不能删除："
                + "、".join(references[:8])
            ),
        )
    if not deleted:
        raise HTTPException(status_code=404, detail="脚本模块不存在。")
    return IntegrationDeleteResult(
        id=script_id,
        deleted=True,
        references=[],
    )


@app.get(
    "/api/api-operations",
    response_model=list[ApiOperationView],
)
def api_operations() -> list[ApiOperationView]:
    return workspace_repository.latest_api_operations()


@app.get(
    "/api/api-operations/{operation_id}/versions",
    response_model=list[ApiOperationView],
)
def api_operation_versions(operation_id: str) -> list[ApiOperationView]:
    return workspace_repository.api_operation_versions(operation_id)


@app.get(
    "/api/api-operations/{operation_id}/versions/{version}",
    response_model=ApiOperationView,
)
def api_operation_version(
    operation_id: str,
    version: str,
) -> ApiOperationView:
    item = workspace_repository.get_api_operation(operation_id, version)
    if item is None:
        raise HTTPException(
            status_code=404,
            detail="接口操作版本不存在。",
        )
    return item


@app.post(
    "/api/api-operations",
    response_model=ApiOperationView,
)
def save_api_operation(
    request: ApiOperationSaveRequest,
) -> ApiOperationView:
    existing = workspace_repository.api_operation_versions(request.id)
    version = _resolve_module_version(
        existing_versions=[item.version for item in existing],
        base_version=request.base_version,
        kind="接口",
    )
    definition = ApiOperationSpec(
        id=request.id,
        version=version,
        title=request.title,
        description=request.description,
        method=request.method,
        path=request.path,
        auth_mode=request.auth_mode,
        headers=request.headers,
        timeout_ms=request.timeout_ms,
        response_mode=request.response_mode,
    )
    try:
        return workspace_repository.save_api_operation_version(
            operation_id=request.id,
            version=version,
            summary=request.summary,
            definition=definition.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
        )
    except IntegrityError as error:
        raise HTTPException(
            status_code=409,
            detail="接口操作版本已存在，请刷新后重试。",
        ) from error


@app.delete(
    "/api/api-operations/{operation_id}",
    response_model=IntegrationDeleteResult,
)
def delete_api_operation(
    operation_id: str,
) -> IntegrationDeleteResult:
    deleted, references = workspace_repository.delete_integration_module(
        operation_id,
        "api",
    )
    if references:
        raise HTTPException(
            status_code=409,
            detail=(
                "接口仍被页面版本引用，不能删除："
                + "、".join(references[:8])
            ),
        )
    if not deleted:
        raise HTTPException(status_code=404, detail="接口操作不存在。")
    return IntegrationDeleteResult(
        id=operation_id,
        deleted=True,
        references=[],
    )


@app.post(
    "/api/agent/script/generate",
    response_model=ScriptModuleSaveRequest,
)
def generate_script_module(
    request: ScriptGenerationRequest,
) -> ScriptModuleSaveRequest:
    generate = getattr(agent_model, "generate_script", None)
    if generate is None:
        raise HTTPException(
            status_code=400,
            detail="当前模型不支持脚本生成。",
        )
    existing: ScriptModuleSaveRequest | None = None
    if request.module_id:
        versions = workspace_repository.script_module_versions(
            request.module_id
        )
        selected = next(
            (
                item
                for item in versions
                if request.base_version is None
                or item.version == request.base_version
            ),
            None,
        )
        if selected is None:
            raise HTTPException(
                status_code=404,
                detail="脚本模块版本不存在。",
            )
        existing = ScriptModuleSaveRequest(
            id=selected.id,
            base_version=selected.version,
            summary="现有脚本",
            title=selected.title,
            description=selected.description,
            source=selected.source,
        )
    elif request.base_version is not None:
        raise HTTPException(
            status_code=422,
            detail="新脚本不能指定 baseVersion。",
        )
    draft = generate(request.instruction, existing)
    if existing is not None:
        draft = draft.model_copy(
            update={
                "id": existing.id,
                "base_version": existing.version,
            }
        )
    else:
        draft = draft.model_copy(update={"base_version": None})
    return draft


@app.post(
    "/api/agent/api-operation/generate",
    response_model=ApiOperationSaveRequest,
)
def generate_api_operation(
    request: ApiOperationGenerationRequest,
) -> ApiOperationSaveRequest:
    generate = getattr(agent_model, "generate_api_operation", None)
    if generate is None:
        raise HTTPException(
            status_code=400,
            detail="当前模型不支持接口操作生成。",
        )
    existing: ApiOperationSaveRequest | None = None
    if request.module_id:
        versions = workspace_repository.api_operation_versions(
            request.module_id
        )
        selected = next(
            (
                item
                for item in versions
                if request.base_version is None
                or item.version == request.base_version
            ),
            None,
        )
        if selected is None:
            raise HTTPException(
                status_code=404,
                detail="接口操作版本不存在。",
            )
        existing = ApiOperationSaveRequest(
            id=selected.id,
            base_version=selected.version,
            summary="现有接口",
            title=selected.title,
            description=selected.description,
            method=selected.method,
            path=selected.path,
            auth_mode=selected.auth_mode,
            headers=selected.headers,
            timeout_ms=selected.timeout_ms,
            response_mode=selected.response_mode,
        )
    elif request.base_version is not None:
        raise HTTPException(
            status_code=422,
            detail="新接口不能指定 baseVersion。",
        )
    draft = generate(request.instruction, existing)
    if existing is not None:
        draft = draft.model_copy(
            update={
                "id": existing.id,
                "base_version": existing.version,
            }
        )
    else:
        draft = draft.model_copy(update={"base_version": None})
    return draft


@app.get("/api/pages/{page_id}/versions", response_model=PageVersionList)
def page_versions(page_id: str) -> PageVersionList:
    return PageVersionList(
        page_id=page_id,
        items=workspace_repository.list_versions(page_id),
    )


@app.post("/api/pages/{page_id}/rollback", response_model=PageSaveResult)
def rollback_page(
    page_id: str,
    request: PageRollbackRequest,
) -> PageSaveResult:
    result = workspace_repository.rollback_page(
        page_id,
        request.version_id,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Page version not found.")
    return result[1]


@app.get("/api/assets/presets", response_model=PresetAssetSnapshot)
def asset_presets() -> PresetAssetSnapshot:
    _, presets, _ = workspace_repository.workspace("page_welcome")
    return presets


@app.post("/api/assets/presets/sync", response_model=PresetAssetSnapshot)
def sync_asset_presets(
    request: PresetSyncRequest,
) -> PresetAssetSnapshot:
    return workspace_repository.sync_presets(request)


@app.post("/api/assets/tokens/sync", response_model=list[DesignTokenAsset])
def sync_design_tokens(
    request: DesignTokenSyncRequest,
) -> list[DesignTokenAsset]:
    return workspace_repository.sync_tokens(request.tokens)


@app.get("/api/component-versions", response_model=list[ComponentVersionItem])
def component_versions() -> list[ComponentVersionItem]:
    return workspace_repository.list_component_versions()


@app.get(
    "/api/custom-components",
    response_model=list[CustomComponentVersionView],
)
def custom_components() -> list[CustomComponentVersionView]:
    return [
        _component_view(item)
        for item in workspace_repository.latest_components()
    ]


@app.get(
    "/api/custom-components/{component_id}/versions",
    response_model=list[CustomComponentVersionView],
)
def custom_component_versions(
    component_id: str,
) -> list[CustomComponentVersionView]:
    return [
        _component_view(item)
        for item in workspace_repository.list_component_versions_for(
            component_id
        )
    ]


@app.get(
    "/api/custom-components/{component_id}/versions/{version}",
    response_model=CustomComponentDetail,
)
def custom_component_version(
    component_id: str,
    version: str,
) -> CustomComponentDetail:
    item = next(
        (
            record
            for record in workspace_repository.list_component_versions_for(
                component_id
            )
            if record.version == version
        ),
        None,
    )
    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Component version not found.",
        )
    return CustomComponentDetail(
        component_id=item.component_id,
        version=item.version,
        manifest=CustomComponentManifest.model_validate(item.manifest),
        compiled=item.compiled,
        created_at=item.created_at,
        files=workspace_repository.component_files(
            component_id,
            version,
        ),
    )


@app.post(
    "/api/custom-components/validate",
    response_model=CodePatchResult,
)
def validate_component_patch(request: CodePatchRequest) -> CodePatchResult:
    validation = code_sandbox_service.validate(
        request.manifest,
        request.files,
    )
    return CodePatchResult(saved=False, validation=validation)


@app.post(
    "/api/custom-components/versions",
    response_model=CodePatchResult,
)
def save_component_patch(request: CodePatchRequest) -> CodePatchResult:
    existing = workspace_repository.list_component_versions_for(
        request.manifest.id
    )
    if existing:
        latest = existing[0]
        if request.base_version != latest.version:
            raise HTTPException(
                status_code=409,
                detail=f"组件版本冲突，当前最新版本为 {latest.version}。",
            )
        if request.manifest.version == latest.version:
            raise HTTPException(
                status_code=409,
                detail="更新组件时必须递增 version。",
            )
    elif request.base_version is not None:
        raise HTTPException(
            status_code=409,
            detail="新组件不能指定 baseVersion。",
        )

    validation = code_sandbox_service.validate(
        request.manifest,
        request.files,
    )
    if not validation.valid:
        return CodePatchResult(saved=False, validation=validation)

    entry = next(
        file
        for file in request.files
        if file.path == request.manifest.entry_file
    )
    saved = workspace_repository.save_component_version(
        component_id=request.manifest.id,
        version=request.manifest.version,
        manifest=request.manifest.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
        source_code=entry.content,
        compiled=validation.compiled,
        files=[
            {"path": file.path, "content": file.content}
            for file in request.files
        ],
    )
    return CodePatchResult(
        saved=True,
        validation=validation,
        component=CustomComponentVersionView(
            component_id=saved.component_id,
            version=saved.version,
            manifest=request.manifest,
            compiled=saved.compiled,
            created_at=saved.created_at,
            preview_id=validation.preview_id,
        ),
    )


@app.post(
    "/api/agent/component/generate",
    response_model=CodePatchRequest,
)
def generate_component_patch(
    request: ComponentGenerationRequest,
) -> CodePatchRequest:
    generate = getattr(agent_model, "generate_component", None)
    if generate is None:
        raise HTTPException(
            status_code=400,
            detail="当前模型不支持组件生成。",
        )
    existing: CodePatchRequest | None = None
    if request.component_id:
        versions = workspace_repository.list_component_versions_for(
            request.component_id
        )
        selected = next(
            (
                item
                for item in versions
                if request.base_version is None
                or item.version == request.base_version
            ),
            None,
        )
        if selected is None:
            raise HTTPException(
                status_code=404,
                detail="Component version not found.",
            )
        existing = CodePatchRequest(
            base_version=selected.version,
            summary="现有组件",
            manifest=CustomComponentManifest.model_validate(
                selected.manifest
            ),
            files=workspace_repository.component_files(
                selected.component_id,
                selected.version,
            ),
        )
    return generate(request.instruction, existing)


@app.delete(
    "/api/custom-components/{component_id}",
    response_model=ComponentDeleteResult,
)
def delete_custom_component(component_id: str) -> ComponentDeleteResult:
    return ComponentDeleteResult(
        component_id=component_id,
        deleted=workspace_repository.delete_component(component_id),
    )


@app.get("/api/custom-components/previews/{preview_id}")
def redirect_component_preview(preview_id: str) -> RedirectResponse:
    return RedirectResponse(
        url=f"/api/custom-components/previews/{preview_id}/",
        status_code=307,
    )


@app.get("/api/custom-components/previews/{preview_id}/")
def component_preview(preview_id: str) -> FileResponse:
    index = code_sandbox_service.preview_index(preview_id)
    if index is None:
        raise HTTPException(status_code=404, detail="Preview not found.")
    return FileResponse(
        index,
        media_type="text/html",
        headers=_preview_headers(),
    )


@app.get("/api/custom-components/previews/{preview_id}/{asset_path:path}")
def component_preview_asset(
    preview_id: str,
    asset_path: str,
) -> FileResponse:
    asset = code_sandbox_service.preview_asset(preview_id, asset_path)
    if asset is None:
        raise HTTPException(status_code=404, detail="Preview asset not found.")
    return FileResponse(asset, headers=_preview_headers())


@app.post("/api/export")
def export_project(request: ProjectExportRequest) -> StreamingResponse:
    validation = validator.validate(request.page)
    if not validation.valid:
        raise HTTPException(
            status_code=409,
            detail="；".join(issue.message for issue in validation.issues),
        )
    script_refs, api_refs = collect_page_integration_refs(request.page)
    scripts = []
    for script_id, version in sorted(script_refs):
        item = workspace_repository.get_script_module(script_id, version)
        if item is None:
            raise HTTPException(
                status_code=409,
                detail=f"导出缺少脚本 {script_id}@{version}。",
            )
        scripts.append(
            {
                "id": item.id,
                "version": item.version,
                "title": item.title,
                "compiledSource": item.compiled_source,
            }
        )
    api_operations = []
    for operation_id, version in sorted(api_refs):
        item = workspace_repository.get_api_operation(
            operation_id,
            version,
        )
        if item is None:
            raise HTTPException(
                status_code=409,
                detail=f"导出缺少接口 {operation_id}@{version}。",
            )
        api_operations.append(
            ApiOperationSpec.model_validate(
                item.model_dump(
                    by_alias=False,
                    exclude={"created_at"},
                )
            )
        )
    _, _, tokens = workspace_repository.workspace("page_welcome")
    custom_components = []
    for component_id, version in sorted(collect_component_refs(request.page)):
        if not component_id.startswith("custom."):
            continue
        item = workspace_repository.get_component_version(
            component_id,
            version,
        )
        if item is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"导出缺少自定义组件 "
                    f"{component_id}@{version}。"
                ),
            )
        custom_components.append(
            (
                CustomComponentManifest.model_validate(item.manifest),
                workspace_repository.component_files(
                    item.component_id,
                    item.version,
                ),
            )
        )
    archive = export_service.build_zip(
        request.page,
        tokens,
        custom_components,
        script_modules=[
            ScriptModuleRuntimeView.model_validate(item)
            for item in scripts
        ],
        api_operations=api_operations,
    )
    filename = export_service.filename(request.page)
    return StreamingResponse(
        iter([archive]),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@app.get("/api/component-presets")
def component_presets(q: str = "") -> list[dict]:
    return search_runtime_presets(q)


@app.get("/api/component-presets/{preset_id}")
def component_preset(preset_id: str) -> dict:
    preset = get_runtime_preset(preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="Component preset not found.")
    return preset


@app.get("/api/memory", response_model=list[MemoryView])
def memory_items(
    q: str = "",
    project_id: str = Query(DEFAULT_PROJECT_ID, alias="projectId"),
) -> list[MemoryView]:
    if q.strip():
        return memory_service.search(project_id, q)
    return memory_service.list(project_id)


@app.post("/api/memory", response_model=MemoryView)
def remember_item(request: MemoryCreateRequest) -> MemoryView:
    return memory_service.remember(
        project_id=request.project_id,
        kind=request.kind,
        content=request.content,
        importance=request.importance,
        ttl_days=request.ttl_days,
    )


@app.delete("/api/memory/{memory_id}")
def delete_memory_item(memory_id: int) -> dict[str, bool]:
    return {"deleted": memory_service.delete(memory_id)}


@app.post(
    "/api/memory/compress",
    response_model=MemoryCompressionResult,
)
def compress_memory(
    project_id: str = Query(DEFAULT_PROJECT_ID, alias="projectId"),
    max_items: int = Query(20, alias="maxItems", ge=4, le=100),
) -> MemoryCompressionResult:
    return memory_service.compress_task_summaries(
        project_id,
        max_items=max_items,
    )


@app.post("/api/memory/cleanup", response_model=MemoryCleanupResult)
def cleanup_memory(
    project_id: str = Query(DEFAULT_PROJECT_ID, alias="projectId"),
) -> MemoryCleanupResult:
    return MemoryCleanupResult(
        deleted=memory_service.cleanup_expired(project_id)
    )


@app.get("/api/examples/welcome")
def welcome_page() -> dict:
    return load_example_page()


@app.post("/api/pages/validate", response_model=ValidationResult)
def validate_page(page: PageDocument) -> ValidationResult:
    return validator.validate(page)


@app.post("/api/pages/revision", response_model=PageRevision)
def revision_for_page(page: PageDocument) -> PageRevision:
    return PageRevision(revision=page_revision(page))


@app.post("/api/page-patches/apply", response_model=PatchApplyResult)
def apply_page_patch(request: PatchApplyRequest) -> PatchApplyResult:
    result = patch_applier.apply(request.page, request.patch)
    if result.applied and result.page is not None:
        workspace_repository.save_page(
            result.page,
            label=f"Agent 应用：{request.patch.summary}",
        )
    return result


@app.post("/api/agent/generate", response_model=AgentRunResult)
def generate_agent_patch(
    request: AgentRequest,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
    ),
) -> AgentRunResult:
    run_id, existing = _prepare_agent_run(request, idempotency_key)
    if existing is not None:
        return existing
    try:
        result = agent_service.run(
            request,
            run_id=run_id,
            checkpoint_hook=_checkpoint_hook(run_id),
            control_provider=_control_provider(run_id),
            interrupt_check=lambda: run_state_store.has_controls(run_id),
        )
    except Exception as error:
        result = _failed_run_result(request, run_id, str(error))
    final = _with_run_id(result, run_id)
    _persist_agent_result(run_id, request, final)
    return final


def _sse(event: str, data: object) -> str:
    payload = (
        data.model_dump(mode="json", by_alias=True, exclude_none=True)
        if hasattr(data, "model_dump")
        else data
    )
    return (
        f"event: {event}\n"
        f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
    )


@app.post("/api/agent/generate/stream")
def stream_agent_patch(
    request: AgentRequest,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
    ),
) -> StreamingResponse:
    run_id, existing = _prepare_agent_run(request, idempotency_key)
    if existing is not None:
        return _replay_stream(run_id, existing)

    def events() -> Iterator[str]:
        trace: list[AgentTraceStep] = []
        try:
            run_payload = {"runId": run_id}
            run_state_store.append_event(run_id, "run", run_payload)
            yield _sse("run", run_payload)
            for event, data in agent_service.stream(
                request,
                run_id=run_id,
                cancel_check=lambda: run_state_store.is_cancelled(run_id),
                checkpoint_hook=_checkpoint_hook(run_id),
                control_provider=_control_provider(run_id),
                interrupt_check=lambda: run_state_store.has_controls(run_id),
            ):
                if event == "trace" and isinstance(data, AgentTraceStep):
                    trace.append(data)
                    payload = _serialize_model(data)
                elif event == "result" and isinstance(
                    data,
                    AgentRunResult,
                ):
                    final = _with_run_id(data, run_id)
                    payload = _serialize_result(final)
                    run_state_store.append_event(
                        run_id,
                        "result",
                        payload,
                    )
                    _persist_agent_result(run_id, request, final)
                    yield _sse("result", payload)
                    return
                else:
                    payload = _serialize_model(data)

                run_state_store.append_event(run_id, event, payload)
                yield _sse(event, payload)
        except Exception as error:
            failed = _failed_run_result(
                request,
                run_id,
                str(error),
                trace,
            )
            payload = _serialize_result(failed)
            run_state_store.append_event(run_id, "result", payload)
            _persist_agent_result(run_id, request, failed)
            yield _sse("result", payload)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/agent/runs", response_model=list[AgentRunRecord])
def agent_runs(limit: int = Query(30, ge=1, le=100)) -> list[AgentRunRecord]:
    return [
        AgentRunRecord.model_validate(item)
        for item in workspace_repository.list_runs(limit)
    ]


@app.get("/api/agent/runs/{run_id}", response_model=AgentRunRecord)
def agent_run(run_id: str) -> AgentRunRecord:
    record = workspace_repository.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    public_record = {
        key: value
        for key, value in record.items()
        if key != "request"
    }
    return AgentRunRecord.model_validate(public_record)


@app.get(
    "/api/agent/runs/{run_id}/events",
    response_model=AgentRunEventList,
)
def agent_run_events(run_id: str) -> AgentRunEventList:
    if workspace_repository.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    return AgentRunEventList(
        run_id=run_id,
        events=[
            AgentRunEvent.model_validate(item)
            for item in run_state_store.get_events(run_id)
        ],
    )


@app.get("/api/agent/runs/{run_id}/checkpoint")
def agent_run_checkpoint(run_id: str) -> dict:
    if workspace_repository.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    checkpoint = run_state_store.get_checkpoint(run_id)
    if checkpoint is None:
        stored = workspace_repository.get_run_checkpoint(run_id)
        checkpoint = stored["state"] if stored is not None else None
    if checkpoint is None:
        raise HTTPException(status_code=404, detail="Checkpoint not found.")
    return checkpoint


def _latest_agent_checkpoint(
    run_id: str,
) -> AgentRunCheckpoint | None:
    checkpoint = run_state_store.get_checkpoint(run_id)
    if checkpoint is None:
        stored = workspace_repository.get_run_checkpoint(run_id)
        checkpoint = stored["state"] if stored is not None else None
    return (
        AgentRunCheckpoint.model_validate(checkpoint)
        if checkpoint is not None
        else None
    )


@app.post(
    "/api/agent/runs/{run_id}/instructions",
    response_model=AgentRunControlResult,
)
def append_agent_instruction(
    run_id: str,
    request: AgentRunInstructionRequest,
) -> AgentRunControlResult:
    record = workspace_repository.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    if record["status"] != "running":
        raise HTTPException(
            status_code=409,
            detail="只有运行中的 Agent 可以接收追加要求。",
        )
    run_state_store.append_control(
        run_id,
        "amend_instruction",
        {"instruction": request.instruction.strip()},
    )
    return AgentRunControlResult(
        run_id=run_id,
        status="queued",
        message="追加要求已进入控制收件箱，将在下一个安全点重新规划。",
    )


@app.post(
    "/api/agent/runs/{run_id}/page-changed",
    response_model=AgentRunControlResult,
)
def signal_agent_page_changed(
    run_id: str,
    revision: PageRevision,
) -> AgentRunControlResult:
    record = workspace_repository.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    if record["status"] != "running":
        raise HTTPException(
            status_code=409,
            detail="Agent 已经不在运行。",
        )
    run_state_store.append_control(
        run_id,
        "page_changed",
        {"revision": revision.revision},
    )
    return AgentRunControlResult(
        run_id=run_id,
        status="queued",
        message="已通知 Agent 画布发生手动修改。",
    )


@app.post(
    "/api/agent/runs/{run_id}/cancel",
    response_model=AgentRunCancelResult,
)
def cancel_agent_run(run_id: str) -> AgentRunCancelResult:
    record = workspace_repository.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    if record["status"] in {
        AgentRunStatus.AWAITING_CONFIRMATION.value,
        AgentRunStatus.FAILED.value,
        AgentRunStatus.CANCELLED.value,
        "applied",
    }:
        return AgentRunCancelResult(run_id=run_id, status=record["status"])

    run_state_store.request_cancel(run_id)
    workspace_repository.save_run(
        run_id=run_id,
        page_id=record["page_id"],
        instruction=record["instruction"],
        status="cancel_requested",
        request=record["request"],
        result=record["result"],
        error=record["error"],
    )
    return AgentRunCancelResult(run_id=run_id, status="cancel_requested")


@app.post(
    "/api/agent/runs/{run_id}/resume",
    response_model=AgentRunResult,
)
def resume_agent_run(run_id: str) -> AgentRunResult:
    record = workspace_repository.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    if record["result"] and record["status"] in {
        AgentRunStatus.AWAITING_CONFIRMATION.value,
        AgentRunStatus.FAILED.value,
        "applied",
    }:
        return AgentRunResult.model_validate(record["result"])

    request = AgentRequest.model_validate(record["request"])
    run_state_store.clear_cancel(run_id)
    run_state_store.clear_events(run_id)
    run_state_store.set_state(run_id, "running")
    workspace_repository.save_run(
        run_id=run_id,
        page_id=record["page_id"],
        instruction=record["instruction"],
        status="running",
        request=record["request"],
        result=None,
        error=None,
    )
    try:
        result = agent_service.run(
            request,
            run_id=run_id,
            checkpoint_hook=_checkpoint_hook(run_id),
            control_provider=_control_provider(run_id),
            interrupt_check=lambda: run_state_store.has_controls(run_id),
        )
    except Exception as error:
        result = _failed_run_result(request, run_id, str(error))
    final = _with_run_id(result, run_id)
    _persist_agent_result(run_id, request, final)
    return final


@app.post(
    "/api/agent/runs/{run_id}/apply",
    response_model=PatchApplyResult,
)
def apply_agent_run(run_id: str) -> PatchApplyResult:
    record = workspace_repository.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    if not record["result"]:
        raise HTTPException(status_code=409, detail="Agent 运行尚未完成。")

    result = AgentRunResult.model_validate(record["result"])
    if result.status != AgentRunStatus.AWAITING_CONFIRMATION:
        raise HTTPException(
            status_code=409,
            detail="只有等待确认的 Agent 修改可以应用。",
        )
    request = AgentRequest.model_validate(record["request"])
    patches = result.patches or ([result.patch] if result.patch else [])
    if not patches:
        raise HTTPException(status_code=409, detail="没有可应用的 Patch。")

    checkpoint = _latest_agent_checkpoint(run_id)
    checkpoint_page = (
        checkpoint.working_page
        if checkpoint is not None
        and checkpoint.run_id in {None, run_id}
        and checkpoint.version == result.state_version
        and checkpoint.base_revision == result.base_revision
        else None
    )
    if (
        checkpoint_page is not None
        and result.candidate_revision is not None
        and page_revision(checkpoint_page) == result.candidate_revision
    ):
        page = checkpoint_page.model_copy(deep=True)
        id_mappings = dict(result.id_mappings)
    elif len(patches) == 1:
        page = request.page.model_copy(deep=True)
        id_mappings = {}
        applied = patch_applier.apply(page, patches[0])
        if not applied.applied or applied.page is None:
            return PatchApplyResult(
                applied=False,
                previous_revision=page_revision(page),
                issues=[
                    issue.model_copy(
                        update={
                            "path": (
                                f"patches[0].{issue.path}"
                                if issue.path
                                else "patches[0]"
                            )
                        }
                    )
                    for issue in applied.issues
                ],
            )
        page = applied.page
        id_mappings = dict(applied.id_mappings)
    else:
        raise HTTPException(
            status_code=409,
            detail=(
                "该多阶段 Agent 运行缺少可验证的最终检查点，"
                "无法安全重放，请重新生成修改。"
            ),
        )
    if page.id != request.page.id:
        raise HTTPException(
            status_code=409,
            detail="最终检查点不属于当前页面，已拒绝应用。",
        )
    final_validation = validator.validate(page)
    if not final_validation.valid:
        return PatchApplyResult(
            applied=False,
            previous_revision=page_revision(request.page),
            issues=final_validation.issues,
        )

    expected_revision = result.base_revision
    saved = workspace_repository.save_page_if_revision(
        page,
        expected_revision=expected_revision,
        label=f"Agent 应用：{request.instruction[:100]}",
    )
    if saved is None:
        raise HTTPException(
            status_code=409,
            detail="页面已被其他操作修改，请重新生成 Agent 修改。",
        )

    final_diff = patch_applier.diff(request.page, page)
    workspace_repository.save_run(
        run_id=run_id,
        page_id=request.page.id,
        instruction=record["instruction"],
        status="applied",
        request=record["request"],
        result=record["result"],
        error=None,
    )
    return PatchApplyResult(
        applied=True,
        previous_revision=expected_revision,
        revision=saved.revision,
        issues=[],
        page=page,
        diff=final_diff,
        id_mappings=id_mappings,
    )


def _prepare_agent_run(
    request: AgentRequest,
    idempotency_key: str | None,
) -> tuple[str, AgentRunResult | None]:
    normalized_key = (idempotency_key or "").strip() or None
    if normalized_key:
        existing_id = run_state_store.get_idempotency(normalized_key)
        if existing_id:
            record = workspace_repository.get_run(existing_id)
            if record and record["result"]:
                return existing_id, AgentRunResult.model_validate(
                    record["result"]
                )
            raise HTTPException(
                status_code=409,
                detail="该幂等请求仍在运行。",
            )

    run_id = f"run_{uuid4().hex}"
    if normalized_key:
        owner = run_state_store.set_idempotency(normalized_key, run_id)
        if owner != run_id:
            record = workspace_repository.get_run(owner)
            if record and record["result"]:
                return owner, AgentRunResult.model_validate(record["result"])
            raise HTTPException(
                status_code=409,
                detail="该幂等请求仍在运行。",
            )

    request_payload = _serialize_model(request)
    run_state_store.set_state(run_id, "running")
    workspace_repository.save_run(
        run_id=run_id,
        page_id=request.page.id,
        instruction=request.instruction,
        status="running",
        request=request_payload,
    )
    return run_id, None


def _persist_agent_result(
    run_id: str,
    request: AgentRequest,
    result: AgentRunResult,
    status: str | None = None,
) -> None:
    payload = _serialize_result(result)
    final_status = status or result.status.value
    run_state_store.set_state(run_id, final_status, payload)
    workspace_repository.save_run(
        run_id=run_id,
        page_id=request.page.id,
        instruction=request.instruction,
        status=final_status,
        request=_serialize_model(request),
        result=payload,
        error=result.error,
    )
    memory_service.record_agent_result(
        DEFAULT_PROJECT_ID,
        request.instruction,
        result,
    )


def _checkpoint_hook(run_id: str):
    def save(checkpoint) -> None:
        payload = _serialize_model(checkpoint)
        run_state_store.save_checkpoint(run_id, payload)
        workspace_repository.save_run_checkpoint(
            run_id=run_id,
            version=checkpoint.version,
            status=checkpoint.status,
            state=payload,
        )

    return save


def _control_provider(run_id: str):
    def consume() -> list[dict]:
        controls = run_state_store.consume_controls(run_id)
        for item in controls:
            if item.get("kind") != "page_changed":
                continue
            payload = dict(item.get("payload") or {})
            record = workspace_repository.get_run(run_id)
            if record and record["page_id"]:
                page = workspace_repository.get_page(record["page_id"])
                if page is not None:
                    payload.setdefault(
                        "revision",
                        page_revision(page),
                    )
            item["payload"] = payload
        return controls

    return consume


def _with_run_id(
    result: AgentRunResult,
    run_id: str,
) -> AgentRunResult:
    return result.model_copy(update={"run_id": run_id})


def _failed_run_result(
    request: AgentRequest,
    run_id: str,
    error: str,
    trace: list[AgentTraceStep] | None = None,
) -> AgentRunResult:
    return AgentRunResult(
        status=AgentRunStatus.FAILED,
        base_revision=page_revision(request.page),
        run_id=run_id,
        trace=trace or [],
        error=error,
    )


def _serialize_model(data: object) -> dict:
    if hasattr(data, "model_dump"):
        return data.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        )
    return dict(data) if isinstance(data, dict) else {"value": data}


def _serialize_result(result: AgentRunResult) -> dict:
    return result.model_dump(
        mode="json",
        by_alias=True,
        exclude_none=True,
    )


def _resolve_module_version(
    *,
    existing_versions: list[str],
    base_version: str | None,
    kind: str,
) -> str:
    if not existing_versions:
        if base_version is not None:
            raise HTTPException(
                status_code=409,
                detail=f"新{kind}不能指定 baseVersion。",
            )
        return "1.0.0"
    latest = existing_versions[0]
    if base_version is None:
        raise HTTPException(
            status_code=409,
            detail=f"{kind}已存在，修改时必须提供当前版本 {latest}。",
        )
    if base_version != latest:
        raise HTTPException(
            status_code=409,
            detail=f"{kind}版本冲突，当前最新版本为 {latest}。",
        )
    major, minor, patch = (int(part) for part in latest.split("."))
    return f"{major}.{minor}.{patch + 1}"


def _component_view(
    item: ComponentVersionItem,
) -> CustomComponentVersionView:
    return CustomComponentVersionView(
        component_id=item.component_id,
        version=item.version,
        manifest=CustomComponentManifest.model_validate(item.manifest),
        compiled=item.compiled,
        created_at=item.created_at,
    )


def _preview_headers() -> dict[str, str]:
    return {
        "Content-Security-Policy": PREVIEW_CSP,
        "Cache-Control": "no-store",
    }


def _replay_stream(
    run_id: str,
    result: AgentRunResult,
) -> StreamingResponse:
    def events() -> Iterator[str]:
        stored = run_state_store.get_events(run_id)
        has_result = False
        for item in stored:
            has_result = has_result or item["event"] == "result"
            yield _sse(item["event"], item["data"])
        if not has_result:
            yield _sse("result", _serialize_result(result))

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

