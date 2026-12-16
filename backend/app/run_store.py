from __future__ import annotations

import json
import os
import threading
from typing import Any, Protocol


class RunStateStore(Protocol):
    def set_state(
        self,
        run_id: str,
        status: str,
        result: dict[str, Any] | None = None,
    ) -> None: ...

    def get_state(self, run_id: str) -> dict[str, Any] | None: ...

    def save_checkpoint(
        self,
        run_id: str,
        checkpoint: dict[str, Any],
    ) -> None: ...

    def get_checkpoint(self, run_id: str) -> dict[str, Any] | None: ...

    def append_control(
        self,
        run_id: str,
        kind: str,
        payload: dict[str, Any] | None = None,
    ) -> str: ...

    def consume_controls(self, run_id: str) -> list[dict[str, Any]]: ...

    def has_controls(self, run_id: str) -> bool: ...

    def append_event(
        self,
        run_id: str,
        event: str,
        data: dict[str, Any],
    ) -> None: ...

    def get_events(self, run_id: str) -> list[dict[str, Any]]: ...

    def clear_events(self, run_id: str) -> None: ...

    def set_idempotency(self, key: str, run_id: str) -> str: ...

    def get_idempotency(self, key: str) -> str | None: ...

    def request_cancel(self, run_id: str) -> None: ...

    def is_cancelled(self, run_id: str) -> bool: ...

    def clear_cancel(self, run_id: str) -> None: ...


class MemoryRunStateStore:
    def __init__(self) -> None:
        self._states: dict[str, dict[str, Any]] = {}
        self._checkpoints: dict[str, dict[str, Any]] = {}
        self._controls: dict[str, list[dict[str, Any]]] = {}
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._idempotency: dict[str, str] = {}
        self._cancelled: set[str] = set()
        self._lock = threading.Lock()

    def set_state(
        self,
        run_id: str,
        status: str,
        result: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._states[run_id] = {
                "status": status,
                "result": result,
            }

    def get_state(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            state = self._states.get(run_id)
            return dict(state) if state is not None else None

    def save_checkpoint(
        self,
        run_id: str,
        checkpoint: dict[str, Any],
    ) -> None:
        with self._lock:
            self._checkpoints[run_id] = dict(checkpoint)

    def get_checkpoint(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            checkpoint = self._checkpoints.get(run_id)
            return dict(checkpoint) if checkpoint is not None else None

    def append_control(
        self,
        run_id: str,
        kind: str,
        payload: dict[str, Any] | None = None,
    ) -> str:
        with self._lock:
            items = self._controls.setdefault(run_id, [])
            message = {
                "id": str(len(items) + 1),
                "kind": kind,
                "payload": dict(payload or {}),
            }
            items.append(message)
            return message["id"]

    def consume_controls(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._controls.pop(run_id, []))

    def has_controls(self, run_id: str) -> bool:
        with self._lock:
            return bool(self._controls.get(run_id))

    def append_event(
        self,
        run_id: str,
        event: str,
        data: dict[str, Any],
    ) -> None:
        with self._lock:
            self._events.setdefault(run_id, []).append(
                {"event": event, "data": data}
            )

    def get_events(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._events.get(run_id, [])]

    def clear_events(self, run_id: str) -> None:
        with self._lock:
            self._events.pop(run_id, None)

    def set_idempotency(self, key: str, run_id: str) -> str:
        with self._lock:
            return self._idempotency.setdefault(key, run_id)

    def get_idempotency(self, key: str) -> str | None:
        with self._lock:
            return self._idempotency.get(key)

    def request_cancel(self, run_id: str) -> None:
        with self._lock:
            self._cancelled.add(run_id)

    def is_cancelled(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._cancelled

    def clear_cancel(self, run_id: str) -> None:
        with self._lock:
            self._cancelled.discard(run_id)


class RedisRunStateStore:
    def __init__(
        self,
        client: Any,
        ttl_seconds: int = 3600,
    ) -> None:
        self._client = client
        self._ttl = ttl_seconds

    @staticmethod
    def _key(kind: str, value: str) -> str:
        return f"pageforge:{kind}:{value}"

    def set_state(
        self,
        run_id: str,
        status: str,
        result: dict[str, Any] | None = None,
    ) -> None:
        self._client.set(
            self._key("run", run_id),
            json.dumps({"status": status, "result": result}),
            ex=self._ttl,
        )

    def get_state(self, run_id: str) -> dict[str, Any] | None:
        raw = self._client.get(self._key("run", run_id))
        return json.loads(raw) if raw else None

    def save_checkpoint(
        self,
        run_id: str,
        checkpoint: dict[str, Any],
    ) -> None:
        self._client.set(
            self._key("checkpoint", run_id),
            json.dumps(checkpoint, ensure_ascii=False),
            ex=self._ttl,
        )

    def get_checkpoint(self, run_id: str) -> dict[str, Any] | None:
        raw = self._client.get(self._key("checkpoint", run_id))
        return json.loads(raw) if raw else None

    def append_control(
        self,
        run_id: str,
        kind: str,
        payload: dict[str, Any] | None = None,
    ) -> str:
        key = self._key("controls", run_id)
        message_id = self._client.xadd(
            key,
            {
                "kind": kind,
                "payload": json.dumps(
                    payload or {},
                    ensure_ascii=False,
                ),
            },
            maxlen=100,
            approximate=True,
        )
        self._client.expire(key, self._ttl)
        return str(message_id)

    def consume_controls(self, run_id: str) -> list[dict[str, Any]]:
        key = self._key("controls", run_id)
        entries = self._client.xrange(key)
        if not entries:
            return []
        controls: list[dict[str, Any]] = []
        pipe = self._client.pipeline()
        for message_id, fields in entries:
            try:
                payload = json.loads(fields.get("payload", "{}"))
            except (TypeError, ValueError):
                payload = {}
            controls.append(
                {
                    "id": str(message_id),
                    "kind": fields.get("kind", ""),
                    "payload": payload if isinstance(payload, dict) else {},
                }
            )
            pipe.xdel(key, message_id)
        pipe.execute()
        return controls

    def has_controls(self, run_id: str) -> bool:
        return bool(self._client.xlen(self._key("controls", run_id)))

    def append_event(
        self,
        run_id: str,
        event: str,
        data: dict[str, Any],
    ) -> None:
        key = self._key("events", run_id)
        self._client.rpush(
            key,
            json.dumps({"event": event, "data": data}),
        )
        self._client.expire(key, self._ttl)

    def get_events(self, run_id: str) -> list[dict[str, Any]]:
        values = self._client.lrange(self._key("events", run_id), 0, -1)
        return [json.loads(value) for value in values]

    def clear_events(self, run_id: str) -> None:
        self._client.delete(self._key("events", run_id))

    def set_idempotency(self, key: str, run_id: str) -> str:
        name = self._key("idempotency", key)
        created = self._client.set(name, run_id, nx=True, ex=self._ttl)
        if created:
            return run_id
        existing = self._client.get(name)
        if existing is None:
            self._client.set(name, run_id, ex=self._ttl)
            return run_id
        return str(existing)

    def get_idempotency(self, key: str) -> str | None:
        value = self._client.get(self._key("idempotency", key))
        return str(value) if value else None

    def request_cancel(self, run_id: str) -> None:
        self._client.set(
            self._key("cancel", run_id),
            "1",
            ex=self._ttl,
        )

    def is_cancelled(self, run_id: str) -> bool:
        return self._client.get(self._key("cancel", run_id)) is not None

    def clear_cancel(self, run_id: str) -> None:
        self._client.delete(self._key("cancel", run_id))


def create_run_store() -> RunStateStore:
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return MemoryRunStateStore()
    from redis import Redis

    client = Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    return RedisRunStateStore(client)
