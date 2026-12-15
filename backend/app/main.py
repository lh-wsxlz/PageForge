import json
from collections.abc import Iterator
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.agent.chat_model import create_agent_model
from app.agent.graph import AgentRunService
from app.schemas.agent import AgentRequest, AgentRunResult
from app.schemas.page import PageDocument, ValidationResult
from app.schemas.patch import (
    PageRevision,
    PatchApplyRequest,
    PatchApplyResult,
)
from app.services.component_registry import (
    load_component_document,
    load_component_manifests,
    load_component_presets,
    load_example_page,
    search_component_presets,
)
from app.services.page_validator import PageValidator
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)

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
agent_service = AgentRunService(agent_model)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "agentModel": agent_model.name}


@app.get("/api/components")
def components() -> dict:
    return load_component_document()


@app.get("/api/components/{component_id}")
def component(component_id: str) -> dict:
    manifest = load_component_manifests().get(component_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Component not found.")
    return manifest


@app.get("/api/component-presets")
def component_presets(q: str = "") -> list[dict]:
    return search_component_presets(q)


@app.get("/api/component-presets/{preset_id}")
def component_preset(preset_id: str) -> dict:
    preset = load_component_presets().get(preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="Component preset not found.")
    return preset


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
    return patch_applier.apply(request.page, request.patch)


@app.post("/api/agent/generate", response_model=AgentRunResult)
def generate_agent_patch(request: AgentRequest) -> AgentRunResult:
    return agent_service.run(request)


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
def stream_agent_patch(request: AgentRequest) -> StreamingResponse:
    def events() -> Iterator[str]:
        try:
            for event, data in agent_service.stream(request):
                yield _sse(event, data)
        except Exception as error:
            yield _sse("error", {"message": str(error)})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

