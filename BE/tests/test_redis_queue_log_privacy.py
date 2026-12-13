"""Use local stubs only; do not open a Redis connection."""

import logging
from threading import Event

import pytest

from app.clients import redis_client
from app.jobs import queue

MARKER = "fixture-note-beige"


@pytest.fixture()
def configured_redis(monkeypatch):
    # This argument only reaches mocked from_url, never the network.
    monkeypatch.setenv("REDIS_URL", f"redis://fixture.invalid/0#{MARKER}")
    monkeypatch.setenv("CACHE_ENABLED", "1")
    for name, value in (
        ("_client", None), ("_injected", False), ("_unavailable_until", 0.0),
        ("_warned_once", False),
    ):
        monkeypatch.setattr(redis_client, name, value)


def test_redis_connect_logs_only_fixed_event(configured_redis, monkeypatch, caplog):
    import redis

    class Client:
        def ping(self):
            return True

    fake = Client()
    monkeypatch.setattr(redis, "from_url", lambda *args, **kwargs: fake)
    with caplog.at_level(logging.INFO, logger=redis_client.__name__):
        assert redis_client.get_redis() is fake
    assert "event=redis_connected" in caplog.text
    assert MARKER not in caplog.text


def fail(*args, **kwargs):
    raise RuntimeError(MARKER)


def test_redis_failure_keeps_backoff_and_class_only(configured_redis, monkeypatch, caplog):
    import redis

    monkeypatch.setattr(redis, "from_url", fail)
    assert redis_client.get_redis() is None
    assert redis_client.get_redis() is None
    matching = [record for record in caplog.records if "event=redis_unavailable" in record.message]
    assert len(matching) == 1
    assert matching[0].message.endswith("cache=disabled error_class=RuntimeError")
    assert MARKER not in caplog.text


def test_queue_error_modes_keep_safe_diagnostics(monkeypatch, capsys):
    monkeypatch.setenv("QUEUE_ENABLED", "true")
    monkeypatch.setattr(queue, "get_queue", fail)
    monkeypatch.setattr(queue, "_conn", fail)
    ran = Event()
    with pytest.raises(queue.EnqueueFailed, match="ingest: RuntimeError"):
        queue.enqueue_job(ran.set, fail_closed=True, job_id="fixture-job")
    assert not ran.is_set()
    assert queue.enqueue_job(ran.set, queue="summary") == {
        "mode": "thread_fallback", "error": "queue_unavailable",
    }
    assert ran.wait(2)
    assert queue.queue_stats()["error"] == "queue_unavailable"
    assert queue._live_job_ids() is None
    captured = capsys.readouterr().out
    assert "enqueue_failed_fail_closed queue=ingest job_id=fixture-job error_class=RuntimeError" in captured
    assert "enqueue_failed_fallback_thread" in captured
    assert "reconcile_rq_unavailable error_class=RuntimeError" in captured
    assert MARKER not in captured
