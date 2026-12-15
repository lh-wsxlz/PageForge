import json

from fastapi.testclient import TestClient

from app.main import app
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
    assert [event for event, _ in events] == ["trace"] * 6 + ["result"]
    assert events[-1][1]["status"] == "awaiting_confirmation"
    assert events[-1][1]["patch"]["summary"]
