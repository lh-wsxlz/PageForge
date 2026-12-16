from app.run_store import MemoryRunStateStore, RedisRunStateStore


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}
        self.streams: dict[str, list[tuple[str, dict[str, str]]]] = {}
        self._stream_seq = 0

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
        self.streams.pop(key, None)
        return 1

    def xadd(self, key, fields, maxlen=None, approximate=None):
        self._stream_seq += 1
        message_id = f"{self._stream_seq}-0"
        self.streams.setdefault(key, []).append((message_id, dict(fields)))
        return message_id

    def xrange(self, key):
        return list(self.streams.get(key, []))

    def xlen(self, key):
        return len(self.streams.get(key, []))

    def xdel(self, key, message_id):
        self.streams[key] = [
            item
            for item in self.streams.get(key, [])
            if item[0] != message_id
        ]
        return 1

    def pipeline(self):
        return self

    def execute(self):
        return []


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
    store.save_checkpoint("run_1", {"version": 2, "status": "running"})
    control_id = store.append_control(
        "run_1",
        "amend_instruction",
        {"instruction": "添加按钮"},
    )

    assert store.get_state("run_1")["status"] == "running"
    assert store.get_events("run_1")[0]["event"] == "trace"
    assert store.get_checkpoint("run_1")["version"] == 2
    assert first == second == "run_1"
    assert store.is_cancelled("run_1") is True
    assert control_id
    assert store.has_controls("run_1") is True
    controls = store.consume_controls("run_1")
    assert controls[0]["kind"] == "amend_instruction"
    assert controls[0]["payload"]["instruction"] == "添加按钮"
    assert store.has_controls("run_1") is False
    assert store.consume_controls("run_1") == []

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
    assert client.values["pageforge:checkpoint:run_1"]
    assert "pageforge:events:run_1" not in client.lists
