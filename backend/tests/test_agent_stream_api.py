import json

from fastapi.testclient import TestClient

from app.main import app, run_state_store, workspace_repository
from app.schemas.agent import (
    AgentRequest,
    AgentRunCheckpoint,
    AgentRunResult,
    AgentRunStatus,
)
from app.schemas.page import PageDocument
from app.schemas.patch import PagePatch
from app.services.component_registry import EXAMPLE_PAGE_PATH
from app.services.page_patch import PagePatchApplier
from app.services.page_revision import page_revision


def parse_sse(content: str) -> list[tuple[str, dict]]:
    events = []
    for block in content.strip().split("\n\n"):
        lines = block.splitlines()
        event = next(
            line.removeprefix("event: ")
            for line in lines
            if line.startswith("event: ")
        )
        data = next(
            line.removeprefix("data: ")
            for line in lines
            if line.startswith("data: ")
        )
        events.append((event, json.loads(data)))
    return events


def test_agent_stream_endpoint_returns_trace_and_final_result() -> None:
    page = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    response = TestClient(app).post(
        "/api/agent/generate/stream",
        json={
            "page": page,
            "instruction": "把页面改名为 SSE 页面",
        },
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    assert events[0][0] == "run"
    assert events[-1][0] == "result"
    traces = [data for event, data in events if event == "trace"]
    assert [step["node"] for step in traces] == [
        "normalize_request",
        "build_context",
        "retrieve_assets",
        "plan_tasks",
        "validate_execution_plan",
        "select_task",
        "execute_task",
        "deterministic_gate",
        "review_task",
        "apply_review_decision",
        "select_task",
        "final_validation",
    ]
    assert events[-1][1]["status"] == "awaiting_confirmation"
    assert events[-1][1]["patch"]["summary"]
    assert len(events[-1][1]["taskProgress"]) == 1
    assert events[-1][1]["stateVersion"] > 0
    run_id = events[-1][1]["runId"]

    stored_run = TestClient(app).get(f"/api/agent/runs/{run_id}")
    stored_events = TestClient(app).get(
        f"/api/agent/runs/{run_id}/events"
    )

    assert stored_run.status_code == 200
    assert stored_run.json()["status"] == "awaiting_confirmation"
    assert stored_events.status_code == 200
    assert len(stored_events.json()["events"]) == len(events)

    checkpoint = TestClient(app).get(
        f"/api/agent/runs/{run_id}/checkpoint"
    )
    assert checkpoint.status_code == 200
    checkpoint_data = checkpoint.json()
    assert checkpoint_data["taskProgress"][0]["status"] == "passed"
    assert checkpoint_data["version"] > 0


def test_agent_generate_is_idempotent_with_request_key() -> None:
    client = TestClient(app)
    page = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    payload = {
        "page": page,
        "instruction": "把页面改名为幂等验证",
    }

    first = client.post(
        "/api/agent/generate",
        json=payload,
        headers={"Idempotency-Key": "idem-test-1"},
    )
    second = client.post(
        "/api/agent/generate",
        json=payload,
        headers={"Idempotency-Key": "idem-test-1"},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["runId"] == second.json()["runId"]


def test_interrupted_agent_run_can_be_cancelled_and_resumed() -> None:
    client = TestClient(app)
    page = PageDocument.model_validate(
        json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    )
    request = AgentRequest(
        page=page,
        instruction="把页面改名为恢复成功",
    )
    run_id = "run_resume_test"
    workspace_repository.save_run(
        run_id=run_id,
        page_id=page.id,
        instruction=request.instruction,
        status="running",
        request=request.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
    )

    cancelled = client.post(f"/api/agent/runs/{run_id}/cancel")
    resumed = client.post(f"/api/agent/runs/{run_id}/resume")

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancel_requested"
    assert run_state_store.is_cancelled(run_id) is False
    assert resumed.status_code == 200
    assert resumed.json()["runId"] == run_id
    assert resumed.json()["status"] == "awaiting_confirmation"


def test_agent_run_apply_endpoint_commits_all_stages_atomically() -> None:
    client = TestClient(app)
    current_page = workspace_repository.get_page("page_welcome")
    assert current_page is not None
    page = current_page.model_copy(
        update={"id": "page_agent_apply_success"}
    )
    workspace_repository.save_page(page, label="应用测试页面")

    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "把页面改名为应用成功",
        },
    )
    assert generated.status_code == 200
    run_id = generated.json()["runId"]

    applied = client.post(f"/api/agent/runs/{run_id}/apply")

    assert applied.status_code == 200
    body = applied.json()
    assert body["applied"] is True
    assert body["page"]["name"] == "应用成功"
    assert body["diff"]["pageNameChanged"] is True
    saved = workspace_repository.get_page("page_agent_apply_success")
    assert saved is not None and saved.name == "应用成功"

    conflict = client.post(f"/api/agent/runs/{run_id}/apply")
    assert conflict.status_code == 409


def test_agent_run_apply_uses_final_checkpoint_for_multi_stage_patches() -> None:
    client = TestClient(app)
    page = PageDocument.model_validate(
        json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    ).model_copy(update={"id": "page_agent_apply_multi_stage"})
    workspace_repository.save_page(page, label="多阶段应用测试")
    applier = PagePatchApplier()

    card_patch = PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": page_revision(page),
            "summary": "添加登录卡片",
            "operations": [
                {
                    "op": "insertNode",
                    "targetId": "page_content",
                    "position": "inside",
                    "tempId": "login_card",
                    "node": {
                        "componentId": "content.card",
                        "componentVersion": "1.0.0",
                        "displayName": "登录卡片",
                        "props": {
                            "title": "登录",
                            "description": "请输入账号信息",
                        },
                    },
                }
            ],
        }
    )
    first = applier.apply(page, card_patch)
    assert first.applied and first.page is not None
    card_id = first.id_mappings["login_card"]

    text_patch = PagePatch.model_validate(
        {
            "patchVersion": 1,
            "baseRevision": page_revision(first.page),
            "summary": "添加登录标题",
            "operations": [
                {
                    "op": "insertNode",
                    "targetId": card_id,
                    "position": "inside",
                    "tempId": "login_title",
                    "node": {
                        "componentId": "content.text",
                        "componentVersion": "1.0.0",
                        "displayName": "登录标题",
                        "props": {"text": "欢迎登录"},
                    },
                }
            ],
        }
    )
    second = applier.apply(first.page, text_patch)
    assert second.applied and second.page is not None

    run_id = "run_apply_multi_stage_test"
    request = AgentRequest(
        page=page,
        instruction="生成登录页面",
    )
    result = AgentRunResult(
        status=AgentRunStatus.AWAITING_CONFIRMATION,
        base_revision=page_revision(page),
        run_id=run_id,
        patches=[card_patch, text_patch],
        candidate_revision=page_revision(second.page),
        state_version=4,
        id_mappings={
            **first.id_mappings,
            **second.id_mappings,
        },
    )
    workspace_repository.save_run(
        run_id=run_id,
        page_id=page.id,
        instruction=request.instruction,
        status="awaiting_confirmation",
        request=request.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
        result=result.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
    )
    checkpoint = AgentRunCheckpoint(
        run_id=run_id,
        version=result.state_version,
        status="awaiting_confirmation",
        base_revision=result.base_revision,
        working_page=second.page,
        accepted_patches=[card_patch, text_patch],
    )
    workspace_repository.save_run_checkpoint(
        run_id=run_id,
        version=checkpoint.version,
        status=checkpoint.status,
        state=checkpoint.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
    )

    applied = client.post(f"/api/agent/runs/{run_id}/apply")

    assert applied.status_code == 200
    assert applied.json()["applied"] is True
    saved = workspace_repository.get_page(page.id)
    assert saved is not None
    assert page_revision(saved) == result.candidate_revision


def test_agent_run_apply_rejects_page_changed_after_generation() -> None:
    client = TestClient(app)
    current_page = workspace_repository.get_page("page_welcome")
    assert current_page is not None
    page = current_page.model_copy(
        update={"id": "page_agent_apply_conflict"}
    )
    workspace_repository.save_page(page, label="冲突测试页面")

    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "把页面改名为冲突版本",
        },
    )
    run_id = generated.json()["runId"]

    manually_changed = page.model_copy(update={"name": "用户手动修改"})
    workspace_repository.save_page(
        manually_changed,
        label="用户手动修改",
    )

    response = client.post(f"/api/agent/runs/{run_id}/apply")

    assert response.status_code == 409
    saved = workspace_repository.get_page("page_agent_apply_conflict")
    assert saved is not None and saved.name == "用户手动修改"


def test_running_agent_accepts_instruction_control_message() -> None:
    client = TestClient(app)
    page = workspace_repository.get_page("page_welcome")
    assert page is not None
    run_id = "run_control_message_test"
    workspace_repository.save_run(
        run_id=run_id,
        page_id=page.id,
        instruction="把页面改名",
        status="running",
        request={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": "把页面改名",
        },
    )

    response = client.post(
        f"/api/agent/runs/{run_id}/instructions",
        json={"instruction": "再添加一个按钮"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    controls = run_state_store.consume_controls(run_id)
    assert controls[0]["kind"] == "amend_instruction"
    assert controls[0]["payload"]["instruction"] == "再添加一个按钮"
