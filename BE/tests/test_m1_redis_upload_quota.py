"""M1 L-M1-7: an unavailable ingest queue must not consume upload quota."""
from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace

import pytest

from app import main
from app.domains.documents import repository, storage
from app.domains.jobs import jobs_store
from app.domains.usage import metering
from app.jobs import queue

# Capture the actual trigger before the shared Flask fixture substitutes ingestion.
_REAL_TRIGGER = main._trigger_background_ingest


@pytest.mark.parametrize("route", ["/api/documents/upload", "/upload-file"])
def test_upload_redis_unavailable_does_not_consume_quota(route, monkeypatch, tmp_path):
    owner = "00000000-0000-4000-8000-000000000071"
    rows = {}

    class DocumentSession:
        def add(self, doc):
            doc.chunk_count = 0
            rows[doc.id] = doc

        def get(self, model, key):
            assert model is repository.Document
            return rows.get(key)

        def flush(self):
            pass

        def refresh(self, doc):
            pass

    @contextmanager
    def document_session():
        yield DocumentSession()

    monkeypatch.setenv("QUEUE_ENABLED", "1")
    monkeypatch.setenv("USAGE_DB_PATH", str(tmp_path / "usage.sqlite"))
    monkeypatch.setenv("USAGE_ENFORCEMENT_ENABLED", "1")
    # Use the real Redis/RQ client against a nonexistent local Unix socket.
    # No Redis service, outgoing traffic or sleeping for a network timeout.
    monkeypatch.setenv("REDIS_URL", f"unix://{tmp_path / 'redis-missing.sock'}")
    monkeypatch.setattr(repository, "session_scope", document_session)
    monkeypatch.setattr(repository, "anonymous_user_id", lambda: None)
    monkeypatch.setattr(repository, "all_rows", lambda **kwargs: {})
    monkeypatch.setattr(repository, "stem_owners", lambda **kwargs: {})
    monkeypatch.setattr(repository, "acquire_stem_lock", lambda stem: lambda: None)
    monkeypatch.setattr(storage, "is_configured", lambda: False)
    monkeypatch.setattr(main, "INPUT_DIR", str(tmp_path))
    monkeypatch.setattr(main, "_current_user_id", lambda: owner)
    monkeypatch.setattr(main, "_require_app_user", lambda: (owner, None))
    monkeypatch.setattr(main, "_trigger_background_ingest", _REAL_TRIGGER)
    monkeypatch.setattr(main, "INGEST_GRAPH", object())
    monkeypatch.setenv("JOBS_DB_PATH", str(tmp_path / "jobs.sqlite"))
    monkeypatch.setattr(main, "_jobs_create_job", jobs_store.create_job)
    monkeypatch.setattr(main, "_jobs_update_job", jobs_store.update_job)

    def unexpected_thread(*args, **kwargs):
        pytest.fail("Redis failure must not run ingestion in the web process")

    monkeypatch.setattr(queue, "threading", SimpleNamespace(Thread=unexpected_thread))
    before = metering.get_summary(owner)
    with main.app.test_client() as client:
        response = client.post(
            route, data={"file": (BytesIO(b"synthetic upload"), "redis-test.txt")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 503
        assert "Hàng đợi" in response.get_json()["error"]
        assert not {"source_id", "document_id"} & response.get_json().keys()
        assert len(rows) == 1
        source_id, doc = next(iter(rows.items()))
        assert doc.status == "failed"
        assert doc.chunk_count == 0
        status = client.get(f"/sources/{source_id}/status")
        assert status.status_code == 200
        assert status.json["status"] == "error"
        assert status.json["can_query"] is False

    job = jobs_store.get_job(source_id)
    assert job["status"] == "error"
    reservation = metering.get_reservation(job["usage_reservation_id"], user_id=owner)
    assert reservation["status"] == "released"
    assert metering.list_events(owner) == []
    after = metering.get_summary(owner)
    assert {k: after[k] for k in ("used", "reserved", "remaining")} == {
        k: before[k] for k in ("used", "reserved", "remaining")
    }
