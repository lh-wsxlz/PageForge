import json
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import MemoryRecord, utcnow
from app.main import app, database
from app.memory_service import MemoryService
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

    result = client.post(
        "/api/agent/generate",
        json={
            "page": page,
            "instruction": "把页面改名为独特记忆测试",
        },
    )
    memories = client.get(
        "/api/memory",
        params={"q": "独特记忆测试"},
    )

    assert result.status_code == 200
    assert memories.status_code == 200
    assert any(
        "独特记忆测试" in item["content"]
        for item in memories.json()
    )
