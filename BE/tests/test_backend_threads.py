"""Threaded Gunicorn keeps one process but runs request paths concurrently."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading
import time
from types import SimpleNamespace


def test_dev_fallback_auth_secret_is_initialized_once(monkeypatch):
    from app.domains.auth import tokens

    monkeypatch.delenv("AUTH_SECRET", raising=False)
    monkeypatch.delenv("AUTH_REQUIRE_SECRET", raising=False)
    monkeypatch.setattr(tokens, "_ephemeral_secret", None)
    monkeypatch.setattr(tokens, "_warned", False)
    calls = []

    def slow_secret(n):
        calls.append(n)
        time.sleep(0.01)
        return "stable-secret"

    monkeypatch.setattr(tokens.secrets, "token_hex", slow_secret)
    with ThreadPoolExecutor(max_workers=8) as pool:
        secrets = list(pool.map(lambda _: tokens._get_secret(), range(8)))
    assert secrets == ["stable-secret"] * 8
    assert calls == [32]


def test_retriever_keeps_one_snapshot_during_parallel_reads(monkeypatch, tmp_path):
    from app.domains.retrieval import hybrid

    monkeypatch.setattr(hybrid, "fpt_embedding_enabled", lambda: True)
    retriever = hybrid.HybridRetriever(index_path=tmp_path / "index.faiss",
                                      meta_path=tmp_path / "index.json")
    active = 0
    peak = 0
    guard = threading.Lock()

    def slow_load():
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(peak, active)
        time.sleep(0.01)
        with guard:
            active -= 1

    monkeypatch.setattr(retriever, "_ensure_loaded", slow_load)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: retriever.retrieve_bm25_only("query"), range(8)))
    assert results == [[]] * 8
    assert peak == 1


def test_sse_capacity_released_when_response_closes(monkeypatch):
    import app.main as main
    from app.domains.jobs import jobs_store

    monkeypatch.setattr(main, "_require_app_user", lambda: ("user", None))
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: False)
    monkeypatch.setattr(jobs_store, "get_job", lambda _: {"status": "done", "result": {}})
    monkeypatch.setattr(main, "_sse_slots", threading.BoundedSemaphore(2))
    monkeypatch.setattr(main, "stream_with_context", lambda generator: generator)

    def open_stream(job_id):
        with main.app.test_request_context(f"/query-stream/{job_id}"):
            return main.query_stream(job_id)

    first = open_stream("a")
    second = open_stream("b")
    try:
        denied, status = open_stream("c")
        assert status == 503
    finally:
        first.close()
        second.close()
    allowed = open_stream("d")
    assert allowed.status_code == 200
    allowed.close()


def test_anonymous_user_created_once_under_parallel_requests(monkeypatch):
    from app.domains.documents import repository

    monkeypatch.setattr(repository, "_anon_id_cache", None)
    class FakeUser:
        email = SimpleNamespace(__eq__=lambda _self, _other: True)

        def __init__(self, **kw):
            self.id = "anon-id"
            self.__dict__.update(kw)

    monkeypatch.setattr(repository, "User", FakeUser)
    monkeypatch.setattr(repository, "select", lambda _model: SimpleNamespace(where=lambda _: None))
    rows = []
    adds = []

    class Session:
        def execute(self, _query):
            time.sleep(0.005)
            return self

        def scalar_one_or_none(self):
            return rows[0] if rows else None

        def add(self, user):
            adds.append(user)
            rows.append(user)

        def flush(self):
            pass

    @contextmanager
    def scope():
        yield Session()

    monkeypatch.setattr(repository, "session_scope", scope)
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: repository.ensure_anonymous_user(), range(8)))
    assert ids == ["anon-id"] * 8
    assert len(adds) == 1


def test_document_refresh_cannot_restore_cache_after_invalidation(monkeypatch):
    from app.domains.documents import repository

    monkeypatch.setattr(repository, "_cache", {"t": 0.0, "rows": None})
    monkeypatch.setattr(repository, "_stem_cache", {"t": 0.0, "map": None})
    monkeypatch.setattr(repository, "_cache_generation", 0)
    monkeypatch.setattr(repository, "_row", lambda d, **_kw: {"id": d.id})
    # all_rows resolves the anonymous owner once per list (perf #280); not under test here.
    monkeypatch.setattr(repository, "anonymous_user_id", lambda: None)
    entered = threading.Event()
    resume = threading.Event()

    class Session:
        def execute(self, _query):
            entered.set()
            assert resume.wait(timeout=3)
            return self

        def scalars(self):
            return self

        def all(self):
            return [SimpleNamespace(id="old")]

    @contextmanager
    def scope():
        yield Session()

    monkeypatch.setattr(repository, "session_scope", scope)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(repository.all_rows)
        assert entered.wait(timeout=3)
        repository.invalidate_cache()
        resume.set()
        assert pending.result(timeout=3) == {"old": {"id": "old"}}
    assert repository._cache["rows"] is None
