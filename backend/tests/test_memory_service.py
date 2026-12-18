import json
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import MemoryRecord, utcnow
from app.main import app, database, workspace_repository
from app.memory_service import MemoryService
from app.schemas.page import PageDocument
from app.services.component_registry import EXAMPLE_PAGE_PATH
from app.schemas.workspace import DEFAULT_PROJECT_ID


def test_memory_deduplicates_searches_and_cleans_expired() -> None:
    service = MemoryService(database)
    project_id = "project_memory_unit"
    first = service.remember(
        project_id,
        "preference",
        "以后按钮默认使用主色",
        importance=5,
    )
    duplicate = service.remember(
        project_id,
        "preference",
        "以后按钮默认使用主色",
        importance=5,
    )

    results = service.search(project_id, "按钮主色")

    assert duplicate.id == first.id
    assert duplicate.hits == 1
    assert results[0].content == "以后按钮默认使用主色"

    with database.sessions() as session:
        record = session.scalar(
            select(MemoryRecord).where(MemoryRecord.id == first.id)
        )
        record.expires_at = utcnow() - timedelta(seconds=1)
        session.commit()

    assert service.cleanup_expired(project_id) == 1
    assert service.list(project_id) == []


def test_memory_compress_keeps_preferences_and_compresses_tasks() -> None:
    service = MemoryService(database)
    project_id = "project_memory_compress"
    for index in range(10):
        service.remember(
            project_id,
            "task_summary",
            f"任务 {index}：在页面中增加订单操作按钮",
            importance=2,
            source="agent",
        )
    service.remember(
        project_id,
        "preference",
        "以后优先使用圆角卡片",
        importance=5,
    )

    result = service.compress_task_summaries(
        project_id,
        max_items=4,
        max_chars=1200,
    )
    memories = service.list(project_id)

    assert result.compressed == 8
    assert result.remaining == 4
    assert any(item.kind == "compressed" for item in memories)
    assert any(item.kind == "preference" for item in memories)


def test_agent_generate_records_retrievable_task_memory() -> None:
    client = TestClient(app)
    page = json.loads(EXAMPLE_PAGE_PATH.read_text(encoding="utf-8"))
    page["id"] = "page_memory_confirmation"
    workspace_repository.save_page(
        PageDocument.model_validate(page),
        label="记忆确认测试页面",
    )

    result = client.post(
        "/api/agent/generate",
        json={
            "page": page,
            "instruction": "把页面改名为独特记忆测试",
        },
    )
    assert result.status_code == 200
    run_id = result.json()["runId"]
    pending_memories = client.get(
        "/api/memory",
        params={"q": "独特记忆测试"},
    )
    assert not any(
        "独特记忆测试" in item["content"]
        for item in pending_memories.json()
    )

    applied = client.post(f"/api/agent/runs/{run_id}/apply")
    assert applied.status_code == 200
    assert applied.json()["applied"] is True
    memories = client.get(
        "/api/memory",
        params={"q": "独特记忆测试"},
    )

    assert memories.status_code == 200
    assert any(
        "独特记忆测试" in item["content"]
        for item in memories.json()
    )


def test_user_can_edit_pin_filter_and_delete_memory() -> None:
    client = TestClient(app)
    created = client.post(
        "/api/memory",
        json={
            "kind": "project_fact",
            "content": "所有订单卡片使用十二像素圆角",
            "importance": 3,
        },
    )
    assert created.status_code == 200
    memory = created.json()
    assert memory["source"] == "user"
    assert memory["pinned"] is False

    updated = client.patch(
        f"/api/memory/{memory['id']}",
        json={
            "content": "订单卡片统一使用十六像素圆角",
            "pinned": True,
            "importance": 5,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["pinned"] is True
    assert updated.json()["importance"] == 5

    listed = client.get(
        "/api/memory",
        params={"source": "user", "kind": "project_fact"},
    )
    assert listed.status_code == 200
    assert any(
        item["id"] == memory["id"]
        for item in listed.json()
    )
    deleted = client.delete(f"/api/memory/{memory['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_agent_compression_only_removes_unpinned_agent_task_summaries() -> None:
    service = MemoryService(database)
    project_id = "project_agent_compression"
    created_ids = [
        service.remember(
            project_id,
            "task_summary",
            f"任务 {index}：使用组件预设生成按钮",
            importance=3,
            source="agent",
        ).id
        for index in range(3)
    ]
    user_memory = service.remember(
        project_id,
        "preference",
        "用户明确要求保持品牌蓝色",
        importance=5,
        source="user",
        pinned=True,
    )
    pinned_agent_memory = service.remember(
        project_id,
        "task_summary",
        "固定的 Agent 经验不能被压缩",
        importance=5,
        source="agent",
        pinned=True,
    )

    client = TestClient(app)
    preview = client.post(
        "/api/memory/compress/preview",
        params={"projectId": project_id},
    )
    assert preview.status_code == 200
    preview_body = preview.json()
    assert preview_body["canApply"] is True
    assert {item["id"] for item in preview_body["sources"]} == set(created_ids)

    applied = client.post(
        "/api/memory/compress/apply",
        json={
            "projectId": project_id,
            "summary": preview_body["summary"],
            "sources": preview_body["sources"],
        },
    )
    assert applied.status_code == 200
    assert applied.json()["compressed"] == 3
    remaining = {item.id for item in service.list(project_id)}
    assert user_memory.id in remaining
    assert pinned_agent_memory.id in remaining
    assert not any(item_id in remaining for item_id in created_ids)
    assert any(
        item.kind == "compressed"
        for item in service.list(project_id)
    )


def test_context_memories_always_include_feedback_preferences() -> None:
    service = MemoryService(database)
    project_id = "project_feedback_context"
    preferred = service.record_feedback_preference(
        project_id,
        tags=["roundness", "color"],
        comment="圆角过多，颜色太杂，后续设计保持克制。",
    )
    service.remember(
        project_id,
        "task_summary",
        "无关任务总结",
        source="agent",
    )

    context = service.context_memories(
        project_id,
        "生成一个全新的订单查询页面",
    )

    assert context[0].id == preferred.id
    assert context[0].source == "feedback"
    assert "圆角过多" in context[0].content


def test_agent_feedback_endpoint_saves_reusable_preference() -> None:
    run_id = "run_feedback_test"
    workspace_repository.save_run(
        run_id=run_id,
        page_id="page_welcome",
        instruction="生成登录页面",
        status="applied",
        request={},
    )
    client = TestClient(app)
    response = client.post(
        "/api/agent/feedback",
        json={
            "runId": run_id,
            "tags": ["roundness", "color"],
            "comment": "圆角太多，颜色太杂",
            "remember": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["saved"] is True
    assert body["memory"]["kind"] == "preference"
    assert "圆角" in body["memory"]["content"]
    assert "配色" in body["memory"]["content"]

    saved = client.get(
        "/api/memory",
        params={"source": "feedback", "kind": "preference"},
    )
    assert saved.status_code == 200
    assert any(
        item["id"] == body["memory"]["id"]
        for item in saved.json()
    )


def test_agent_feedback_can_be_audited_without_long_term_memory() -> None:
    run_id = "run_feedback_audit_only"
    workspace_repository.save_run(
        run_id=run_id,
        page_id="page_welcome",
        instruction="生成登录页面",
        status="applied",
        request={},
    )
    client = TestClient(app)
    response = client.post(
        "/api/agent/feedback",
        json={
            "runId": run_id,
            "comment": "这次颜色偏多，但只针对本次结果。",
            "remember": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["memory"] is None
    audit = client.get(f"/api/agent/runs/{run_id}/audit")
    assert audit.status_code == 200
    event = next(
        item
        for item in audit.json()
        if item["eventType"] == "user_feedback"
    )
    assert event["payload"]["remember"] is False
    assert "只针对本次" in event["payload"]["feedback"]
