import json
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app, workspace_repository
from app.schemas.page import PageDocument
from app.services.component_registry import EXAMPLE_PAGE_PATH


def _test_page(suffix: str) -> PageDocument:
    page = PageDocument.model_validate(
        json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    )
    return page.model_copy(update={"id": f"page_conv_{suffix}"})


def test_conversation_persists_user_and_assistant_messages() -> None:
    client = TestClient(app)
    suffix = uuid4().hex[:10]
    created = client.post(
        "/api/agent/conversations",
        json={"pageId": f"page_conv_{suffix}"},
    )
    assert created.status_code == 200
    conversation_id = created.json()["id"]
    page = _test_page(suffix)

    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": f"把页面改名为对话记录{suffix}",
            "conversationId": conversation_id,
        },
    )

    assert generated.status_code == 200
    run_id = generated.json()["runId"]
    assert generated.json()["conversationId"] == conversation_id

    detail = client.get(
        f"/api/agent/conversations/{conversation_id}"
    )
    assert detail.status_code == 200
    body = detail.json()
    assert len(body["messages"]) == 2
    assert body["messages"][0]["role"] == "user"
    assert body["messages"][0]["content"] == (
        f"把页面改名为对话记录{suffix}"
    )
    assert body["messages"][1]["role"] == "assistant"
    assert body["messages"][1]["runId"] == run_id
    assert body["messages"][1]["status"] == "awaiting_confirmation"

    listed = client.get("/api/agent/conversations?limit=100")
    assert listed.status_code == 200
    item = next(
        item
        for item in listed.json()
        if item["id"] == conversation_id
    )
    assert item["messageCount"] == 2
    assert item["title"] == f"把页面改名为对话记录{suffix}"


def test_generate_without_conversation_auto_creates_history() -> None:
    client = TestClient(app)
    suffix = uuid4().hex[:10]
    page = _test_page(suffix)

    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": f"把页面改名为自动记录{suffix}",
        },
    )

    assert generated.status_code == 200
    conversation_id = generated.json()["conversationId"]
    assert conversation_id
    detail = client.get(
        f"/api/agent/conversations/{conversation_id}"
    )
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 2


def test_conversation_marks_applied_run_and_can_be_deleted() -> None:
    client = TestClient(app)
    suffix = uuid4().hex[:10]
    page = _test_page(suffix)
    workspace_repository.save_page(page, label="对话记录应用测试")
    created = client.post(
        "/api/agent/conversations",
        json={"pageId": page.id},
    )
    conversation_id = created.json()["id"]

    generated = client.post(
        "/api/agent/generate",
        json={
            "page": page.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "instruction": f"把页面改名为已应用{suffix}",
            "conversationId": conversation_id,
        },
    )
    assert generated.status_code == 200
    run_id = generated.json()["runId"]

    applied = client.post(f"/api/agent/runs/{run_id}/apply")
    assert applied.status_code == 200
    assert applied.json()["applied"] is True

    detail = client.get(
        f"/api/agent/conversations/{conversation_id}"
    )
    assert detail.json()["messages"][1]["status"] == "applied"

    deleted = client.delete(
        f"/api/agent/conversations/{conversation_id}"
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    missing = client.get(
        f"/api/agent/conversations/{conversation_id}"
    )
    assert missing.status_code == 404


def test_idempotent_generate_does_not_duplicate_chat_messages() -> None:
    client = TestClient(app)
    suffix = uuid4().hex[:10]
    page = _test_page(suffix)
    created = client.post(
        "/api/agent/conversations",
        json={"pageId": page.id},
    )
    conversation_id = created.json()["id"]
    payload = {
        "page": page.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
        "instruction": f"把页面改名为幂等记录{suffix}",
        "conversationId": conversation_id,
    }
    headers = {"Idempotency-Key": f"conversation-idempotent-{suffix}"}

    first = client.post(
        "/api/agent/generate",
        json=payload,
        headers=headers,
    )
    second = client.post(
        "/api/agent/generate",
        json=payload,
        headers=headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["runId"] == second.json()["runId"]
    detail = client.get(
        f"/api/agent/conversations/{conversation_id}"
    )
    assert len(detail.json()["messages"]) == 2
