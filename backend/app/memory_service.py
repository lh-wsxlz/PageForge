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
    MemoryCompressionSource,
    MemoryKind,
    MemorySource,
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
        source: MemorySource = "user",
        pinned: bool = False,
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
                    source=source,
                    pinned=pinned,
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
                        record.pinned,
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
                        record.pinned,
                        record.importance,
                        record.hits,
                        record.updated_at,
                    ),
                    reverse=True,
                )[: max(1, min(limit, 30))]
            return [_view(record) for record in selected]

    def context_memories(
        self,
        project_id: str,
        query: str,
        limit: int = 8,
    ) -> list[MemoryView]:
        """Load durable preferences first, then task-relevant memories."""

        safe_limit = max(1, min(limit, 30))
        preferences = [
            item
            for item in self.list(project_id)
            if item.kind == "preference"
        ][: min(6, safe_limit)]
        selected = list(preferences)
        selected_ids = {item.id for item in selected}
        for item in self.search(
            project_id,
            query,
            limit=safe_limit,
        ):
            if item.id in selected_ids:
                continue
            selected.append(item)
            selected_ids.add(item.id)
            if len(selected) >= safe_limit:
                break
        return selected

    def list(self, project_id: str) -> list[MemoryView]:
        self.cleanup_expired(project_id)
        with self._database.sessions() as session:
            records = session.scalars(
                select(MemoryRecord)
                .where(MemoryRecord.project_id == project_id)
                .order_by(
                    MemoryRecord.pinned.desc(),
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

    def update(
        self,
        memory_id: int,
        changes: dict[str, object],
    ) -> MemoryView | None:
        with self._database.sessions() as session:
            record = session.get(MemoryRecord, memory_id)
            if record is None:
                return None
            normalized_content = record.content
            next_kind = record.kind
            if "content" in changes and changes["content"] is not None:
                normalized_content = " ".join(
                    str(changes["content"]).split()
                )
            if "kind" in changes and changes["kind"] is not None:
                next_kind = str(changes["kind"])
            if normalized_content != record.content or next_kind != record.kind:
                fingerprint = _fingerprint(
                    next_kind,
                    normalized_content,
                )
                duplicate = session.scalar(
                    select(MemoryRecord).where(
                        MemoryRecord.project_id == record.project_id,
                        MemoryRecord.fingerprint == fingerprint,
                        MemoryRecord.id != record.id,
                    )
                )
                if duplicate is not None:
                    raise ValueError("已存在相同内容的记忆。")
                record.content = normalized_content
                record.kind = next_kind
                record.fingerprint = fingerprint
            if "importance" in changes and changes["importance"] is not None:
                record.importance = max(
                    1,
                    min(5, int(changes["importance"])),
                )
            if "pinned" in changes and changes["pinned"] is not None:
                record.pinned = bool(changes["pinned"])
            if "ttl_days" in changes:
                raw_ttl = changes["ttl_days"]
                record.expires_at = (
                    utcnow() + timedelta(days=int(raw_ttl))
                    if raw_ttl is not None
                    else None
                )
            record.updated_at = utcnow()
            session.commit()
            session.refresh(record)
            return _view(record)

    def agent_compression_candidates(
        self,
        project_id: str,
    ) -> list[MemoryView]:
        self.cleanup_expired(project_id)
        with self._database.sessions() as session:
            records = session.scalars(
                select(MemoryRecord)
                .where(
                    MemoryRecord.project_id == project_id,
                    MemoryRecord.kind == "task_summary",
                    MemoryRecord.source == "agent",
                    MemoryRecord.pinned.is_(False),
                )
                .order_by(
                    MemoryRecord.importance.desc(),
                    MemoryRecord.updated_at.desc(),
                )
                .limit(100)
            ).all()
            return [_view(record) for record in records]

    def apply_agent_compression(
        self,
        project_id: str,
        summary: str,
        sources: list[MemoryCompressionSource],
    ) -> MemoryCompressionResult:
        normalized_summary = " ".join(summary.split())
        if not normalized_summary:
            raise ValueError("压缩摘要不能为空。")
        source_ids = [item.id for item in sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("压缩来源包含重复记忆。")
        with self._database.sessions() as session:
            records = session.scalars(
                select(MemoryRecord).where(
                    MemoryRecord.project_id == project_id,
                    MemoryRecord.id.in_(source_ids),
                )
            ).all()
            by_id = {record.id: record for record in records}
            if len(by_id) != len(source_ids):
                raise ValueError("部分待压缩记忆已不存在，请重新生成预览。")
            for source in sources:
                record = by_id[source.id]
                if (
                    record.kind != "task_summary"
                    or record.source != "agent"
                    or record.pinned
                ):
                    raise ValueError("Agent 只能压缩未固定的 Agent 任务经验。")
                if not _same_timestamp(
                    record.updated_at,
                    source.updated_at,
                ):
                    raise ValueError(
                        "压缩预览期间记忆已被修改，请重新生成预览。"
                    )
            fingerprint = _fingerprint("compressed", normalized_summary)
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
                        content=normalized_summary,
                        fingerprint=fingerprint,
                        source="agent",
                        pinned=False,
                        importance=max(
                            2,
                            min(
                                5,
                                max(
                                    record.importance
                                    for record in records
                                ),
                            ),
                        ),
                    )
                )
            else:
                existing.content = normalized_summary
                existing.updated_at = utcnow()
            for record in records:
                session.delete(record)
            session.commit()
        return MemoryCompressionResult(
            compressed=len(source_ids),
            remaining=self._count_all(project_id),
            deleted_expired=0,
        )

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
                    MemoryRecord.source == "agent",
                    MemoryRecord.pinned.is_(False),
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
                            source="agent",
                            pinned=False,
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
            source="agent",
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
                source="agent",
            )

    def record_feedback_preference(
        self,
        project_id: str,
        *,
        tags: list[str],
        comment: str,
        preference: str | None = None,
    ) -> MemoryView:
        labels = {
            "roundness": "圆角",
            "color": "配色",
            "layout": "布局",
            "typography": "排版",
            "interaction": "交互",
            "code": "代码",
            "other": "其他",
        }
        supplied = (preference or "").strip()
        detail = comment.strip()
        tag_text = "、".join(
            labels.get(tag, tag)
            for tag in dict.fromkeys(tags)
        )
        if supplied:
            content = supplied
        else:
            parts = []
            if tag_text:
                parts.append(f"重点关注{tag_text}")
            if detail:
                parts.append(detail)
            reason = "；".join(parts)
            content = f"用户设计要求：{reason}。后续页面设计应遵循此偏好。"
        return self.remember(
            project_id=project_id,
            kind="preference",
            content=content,
            importance=5,
            source="feedback",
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
        source=record.source or "user",
        pinned=bool(record.pinned),
        importance=record.importance,
        hits=record.hits,
        created_at=record.created_at,
        updated_at=record.updated_at,
        expires_at=record.expires_at,
    )


def _same_timestamp(left: object, right: object) -> bool:
    if not hasattr(left, "timestamp") or not hasattr(right, "timestamp"):
        return left == right
    return abs(
        left.timestamp() - right.timestamp()  # type: ignore[union-attr]
    ) < 0.001
