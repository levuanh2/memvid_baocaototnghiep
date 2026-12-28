"""Worker startup diagnostics stay fixed; Redis and RQ are never contacted."""

import sys
from types import ModuleType

import pytest

from app.jobs import worker


@pytest.mark.parametrize(
    "configured_queues, expected_queues",
    [
        ("", ["ingest", "summary", "mindmap", "rebuild", "memory"]),
        (" ingest, fixture-queue-marker, ", ["ingest", "fixture-queue-marker"]),
    ],
)
def test_worker_startup_logs_fixed_event_and_preserves_dispatch(
    monkeypatch, capsys, configured_queues, expected_queues
):
    url = "redis://fixture.invalid/0#fixture-connection-marker"
    monkeypatch.setenv("REDIS_URL", url)
    monkeypatch.setenv("RQ_QUEUES", configured_queues)
    conn = object()
    calls = []

    redis_stub = ModuleType("redis")
    rq_stub = ModuleType("rq")

    def from_url(value):
        calls.append(("connect", value))
        return conn

    class Queue:
        def __init__(self, name, *, connection):
            assert connection is conn
            self.name = name
            calls.append(("queue", name))

    class SimpleWorker:
        def __init__(self, queues, *, connection):
            assert connection is conn
            calls.append(("worker", [queue.name for queue in queues]))

        def work(self, *, with_scheduler):
            calls.append(("work", with_scheduler))

    redis_stub.from_url = from_url
    rq_stub.Queue = Queue
    rq_stub.SimpleWorker = SimpleWorker
    monkeypatch.setitem(sys.modules, "redis", redis_stub)
    monkeypatch.setitem(sys.modules, "rq", rq_stub)

    worker.main()

    assert calls == [
        ("connect", url),
        *[("queue", name) for name in expected_queues],
        ("worker", expected_queues),
        ("work", False),
    ]
    captured = capsys.readouterr()
    assert captured.out == "[rq-worker] event=worker_starting worker=SimpleWorker\n"
    assert captured.err == ""
