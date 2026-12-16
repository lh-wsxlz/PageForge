from app.run_store import MemoryRunStateStore, RedisRunStateStore


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.values:
            return False
        self.values[key] = str(value)
        return True

    def get(self, key):
        return self.values.get(key)

    def rpush(self, key, value):
        self.lists.setdefault(key, []).append(str(value))
        return len(self.lists[key])

    def lrange(self, key, start, stop):
        values = self.lists.get(key, [])
        return values if stop == -1 else values[start : stop + 1]

    def expire(self, key, seconds):
        return True

    def delete(self, key):
        self.values.pop(key, None)
        self.lists.pop(key, None)
        return 1


def exercise_store(store) -> None:
    store.set_state("run_1", "running")
    store.append_event(
        "run_1",
        "trace",
        {"node": "plan_task", "status": "ok"},
    )
    first = store.set_idempotency("same-request", "run_1")
    second = store.set_idempotency("same-request", "run_2")
    store.request_cancel("run_1")

    assert store.get_state("run_1")["status"] == "running"
    assert store.get_events("run_1")[0]["event"] == "trace"
    assert first == second == "run_1"
    assert store.is_cancelled("run_1") is True

    store.clear_cancel("run_1")
    store.clear_events("run_1")
    assert store.is_cancelled("run_1") is False
    assert store.get_events("run_1") == []


def test_memory_run_store_supports_state_events_idempotency_and_cancel() -> None:
    exercise_store(MemoryRunStateStore())


def test_redis_run_store_maps_operations_to_redis_commands() -> None:
    client = FakeRedis()
    store = RedisRunStateStore(client, ttl_seconds=60)

    exercise_store(store)

    assert client.values["pageforge:run:run_1"]
    assert "pageforge:events:run_1" not in client.lists
