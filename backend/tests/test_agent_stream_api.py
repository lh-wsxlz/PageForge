import json

from fastapi.testclient import TestClient

from app.main import app, run_state_store, workspace_repository
from app.schemas.agent import AgentRequest
from app.schemas.page import PageDocument
from app.services.component_registry import EXAMPLE_PAGE_PATH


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
    assert [event for event, _ in events] == [
        "run",
        *(["trace"] * 6),
        "result",
    ]
    assert events[-1][1]["status"] == "awaiting_confirmation"
    assert events[-1][1]["patch"]["summary"]
    run_id = events[-1][1]["runId"]

    stored_run = TestClient(app).get(f"/api/agent/runs/{run_id}")
    stored_events = TestClient(app).get(
        f"/api/agent/runs/{run_id}/events"
    )

    assert stored_run.status_code == 200
    assert stored_run.json()["status"] == "awaiting_confirmation"
    assert stored_events.status_code == 200
    assert len(stored_events.json()["events"]) == 8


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
