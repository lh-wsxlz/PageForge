from __future__ import annotations

import hashlib
import re
from datetime import timedelta
from typing import Iterable

from sqlalchemy import delete, select

from app.database import Database, MemoryRecord, utcnow
from app.schemas.agent import AgentRunResult
from app.schemas.memory import (
    MemoryCompressionResult,
    MemoryKind,
    MemoryView,
)


class MemoryService:
    def __init__(self, database: Database) -> None:
        self._database = database

    def remember(
        self,
        project_id: str,
        kind: MemoryKind,
        content: str,
        importance: int = 2,
        ttl_days: int | None = None,
    ) -> MemoryView:
        normalized = " ".join(content.split())
        fingerprint = _fingerprint(kind, normalized)
        now = utcnow()
        with self._database.sessions() as session:
            record = session.scalar(
                select(MemoryRecord).where(
                    MemoryRecord.project_id == project_id,
                    MemoryRecord.fingerprint == fingerprint,
                )
            )
            if record is None:
                record = MemoryRecord(
                    project_id=project_id,
                    kind=kind,
                    content=normalized,
                    fingerprint=fingerprint,
                    importance=max(1, min(5, importance)),
                    expires_at=(
                        now + timedelta(days=ttl_days)
                        if ttl_days
                        else None
                    ),
                )
                session.add(record)
            else:
                record.hits += 1
                record.importance = max(record.importance, importance)
                record.updated_at = now
                if ttl_days:
                    record.expires_at = now + timedelta(days=ttl_days)
            session.commit()
            session.refresh(record)
            return _view(record)

    def search(
        self,
        project_id: str,
        query: str,
        limit: int = 8,
        kinds: Iterable[MemoryKind] | None = None,
    ) -> list[MemoryView]:
        self.cleanup_expired(project_id)
        normalized = query.strip().casefold()
        query_chars = {
            char
            for char in normalized
            if not char.isspace()
        }
        with self._database.sessions() as session:
            statement = select(MemoryRecord).where(
                MemoryRecord.project_id == project_id
            )
            if kinds is not None:
                statement = statement.where(
                    MemoryRecord.kind.in_(list(kinds))
                )
            records = session.scalars(statement).all()
            if normalized:
                records = [
                    record
                    for record in records
                    if normalized in record.content.casefold()
                    or len(
                        query_chars
                        & set(record.content.casefold())
                    )
                    >= 2
                ]
                records.sort(
                    key=lambda record: (
                        len(
                            query_chars
                            & set(record.content.casefold())
                        )
                        + record.hits
                        + record.importance * 2
                    ),
                    reverse=True,
                )
                selected = records[: max(1, min(limit, 30))]
                for record in selected:
                    record.hits += 1
                session.commit()
            else:
                selected = sorted(
                    records,
                    key=lambda record: (
                        record.importance,
                        record.hits,
                        record.updated_at,
                    ),
                    reverse=True,
                )[: max(1, min(limit, 30))]
            return [_view(record) for record in selected]

    def list(self, project_id: str) -> list[MemoryView]:
        self.cleanup_expired(project_id)
        with self._database.sessions() as session:
            records = session.scalars(
                select(MemoryRecord)
                .where(MemoryRecord.project_id == project_id)
                .order_by(
                    MemoryRecord.importance.desc(),
                    MemoryRecord.updated_at.desc(),
                )
            ).all()
            return [_view(record) for record in records]

    def delete(self, memory_id: int) -> bool:
        with self._database.sessions() as session:
            record = session.get(MemoryRecord, memory_id)
            if record is None:
                return False
            session.delete(record)
            session.commit()
            return True

    def cleanup_expired(self, project_id: str | None = None) -> int:
        statement = delete(MemoryRecord).where(
            MemoryRecord.expires_at.is_not(None),
            MemoryRecord.expires_at <= utcnow(),
        )
        if project_id is not None:
            statement = statement.where(
                MemoryRecord.project_id == project_id
            )
        with self._database.sessions() as session:
            result = session.execute(statement)
            session.commit()
            return int(result.rowcount or 0)

    def compress_task_summaries(
        self,
        project_id: str,
        max_items: int = 20,
        max_chars: int = 4000,
    ) -> MemoryCompressionResult:
        deleted_expired = self.cleanup_expired(project_id)
        max_items = max(4, min(max_items, 100))
        compressed = 0
        with self._database.sessions() as session:
            records = session.scalars(
                select(MemoryRecord)
                .where(
                    MemoryRecord.project_id == project_id,
                    MemoryRecord.kind == "task_summary",
                )
                .order_by(
                    MemoryRecord.importance.desc(),
                    MemoryRecord.hits.desc(),
                    MemoryRecord.updated_at.desc(),
                )
            ).all()
            if len(records) > max_items:
                keep_count = max(2, max_items // 2)
                kept = records[:keep_count]
                overflow = records[keep_count:]
                fragments: list[str] = []
                used = 0
                for record in overflow:
                    fragment = " ".join(record.content.split())[:140]
                    if not fragment:
                        continue
                    if used + len(fragment) + 2 > max_chars:
                        break
                    fragments.append(fragment)
                    used += len(fragment) + 2
                compressed_content = (
                    f"历史任务经验压缩（{len(overflow)} 条）："
                    + "；".join(fragments)
                )[:max_chars]
                fingerprint = _fingerprint(
                    "compressed",
                    compressed_content,
                )
                existing = session.scalar(
                    select(MemoryRecord).where(
                        MemoryRecord.project_id == project_id,
                        MemoryRecord.fingerprint == fingerprint,
                    )
                )
                if existing is None:
                    session.add(
                        MemoryRecord(
                            project_id=project_id,
                            kind="compressed",
                            content=compressed_content,
                            fingerprint=fingerprint,
                            importance=min(
                                record.importance for record in kept
                            ),
                        )
                    )
                else:
                    existing.content = compressed_content
                    existing.updated_at = utcnow()
                for record in overflow:
                    session.delete(record)
                compressed = len(overflow)
                session.commit()
        return MemoryCompressionResult(
            compressed=compressed,
            remaining=self._count_all(project_id),
            deleted_expired=deleted_expired,
        )

    def record_agent_result(
        self,
        project_id: str,
        instruction: str,
        result: AgentRunResult,
    ) -> None:
        if result.status.value != "awaiting_confirmation":
            return
        summary = (
            result.patch.summary
            if result.patch
            else result.plan.summary if result.plan else ""
        )
        added = sorted(
            {
                node.component_id
                for node in (
                    result.diff.added_nodes if result.diff else []
                )
            }
        )
        detail = (
            f"；新增组件：{', '.join(added)}" if added else ""
        )
        self.remember(
            project_id=project_id,
            kind="task_summary",
            content=f"任务：{instruction[:300]}；结果：{summary[:300]}{detail}",
            importance=2,
        )
        lowered = instruction.casefold()
        if any(
            word in lowered
            for word in ("以后", "默认", "记住", "偏好", "always")
        ):
            self.remember(
                project_id=project_id,
                kind="preference",
                content=instruction[:1000],
                importance=5,
            )

    def _count_all(self, project_id: str) -> int:
        with self._database.sessions() as session:
            return len(
                session.scalars(
                    select(MemoryRecord.id).where(
                        MemoryRecord.project_id == project_id
                    )
                ).all()
            )


def _fingerprint(kind: str, content: str) -> str:
    normalized = re.sub(r"\s+", " ", content.strip().casefold())
    return hashlib.sha256(
        f"{kind}:{normalized}".encode("utf-8")
    ).hexdigest()


def _view(record: MemoryRecord) -> MemoryView:
    return MemoryView(
        id=record.id,
        project_id=record.project_id,
        kind=record.kind,
        content=record.content,
        importance=record.importance,
        hits=record.hits,
        created_at=record.created_at,
        updated_at=record.updated_at,
        expires_at=record.expires_at,
    )
