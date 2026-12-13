"""Deterministic schedules run actual cache and timeout code, never production Redis."""
import json
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event

import pytest

from tests.test_llm_cache import FakeRedis


@pytest.fixture()
def cache_env(monkeypatch):
    from app.domains.cache import llm_cache as cache
    redis = FakeRedis()
    monkeypatch.setattr(cache.redis_client, "get_redis", lambda: redis)
    monkeypatch.setattr(cache, "index_version", lambda: "synthetic-v1")
    monkeypatch.setattr(cache, "_SEMANTIC_ENABLED", True)
    return cache, redis


def _key(version="synthetic-v1", gen=0):
    return json.dumps({"q": "Explain synthetic fixture", "sources": ["a"], "cache_scope": "synthetic-A",
                       "index_version": version, "gen": gen, "use_memory_tree": False})


# CACHE-RACE-01 closed: invalidate_all() bumps the epoch, semantic_store pins versions
# before embedding (docs/research/modular-rag/round3/XFAIL-CLOSURE.md).
def test_invalidation_during_embedding_prevents_late_redis_write(cache_env, monkeypatch):
    cache, redis = cache_env
    entered, release = Event(), Event()
    def embed(q):
        entered.set()
        assert release.wait(3)
        return [1., 0.]
    monkeypatch.setattr(cache, "encode_query_cached", embed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(cache.semantic_store, _key(), {"payload": {"answer": "old answer"}})
        try:
            assert entered.wait(3)
            cache.invalidate_all()
        finally:
            release.set()
        future.result(3)
    hit = cache.semantic_lookup(_key(gen=1))
    assert hit is None, "old answer resurrected after invalidation"


def test_old_index_result_cannot_be_stored_in_new_bucket(cache_env, monkeypatch):
    cache, _ = cache_env
    monkeypatch.setattr(cache, "encode_query_cached", lambda q: [1., 0.])
    epoch = cache.read_epoch("synthetic-A")
    assert epoch is not None
    current = json.loads(_key())
    current["epoch"] = epoch
    current_key = json.dumps(current)
    obsolete_key = json.dumps({**current, "index_version": "synthetic-v0"})

    skipped_before = cache.METRICS["write_skipped_stale"]
    cache.semantic_store(obsolete_key, {"payload": {"answer": "old index answer"}})
    assert cache.METRICS["write_skipped_stale"] == skipped_before + 1
    assert cache.semantic_lookup(current_key) is None

    # Same scope, epoch and store prove that the current index can still produce a hit.
    value = {"payload": {"answer": "current index answer"}, "status": 200}
    cache.semantic_store(current_key, value)
    assert cache.semantic_lookup(current_key) == value


def test_user_and_document_buckets_are_distinct(cache_env):
    cache, _ = cache_env
    a = cache._bucket_id(["a"], None, None, False, "synthetic-A")
    assert a != cache._bucket_id(["a"], None, None, False, "synthetic-B")
    assert a != cache._bucket_id(["b"], None, None, False, "synthetic-A")


def test_timeout_returns_while_provider_remains_alive_and_can_complete():
    from app.graphs.query_graph import run_with_timeout
    entered, release, finished = Event(), Event(), Event()
    def provider():
        entered.set()
        assert release.wait(3)
        finished.set()
        return "late provider result"
    try:
        with pytest.raises(TimeoutError):
            run_with_timeout(provider, .05)
        assert entered.is_set()
        assert not finished.is_set()
    finally:
        release.set()
        assert finished.wait(3)


def test_l1_invalidation_fences_worker_write(client, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main.llm_cache, "semantic_store", lambda *a: None)
    started, release = Event(), Event()
    def query():
        key = main._make_query_cache_key("synthetic", ["a"], False)
        started.set()
        assert release.wait(3)
        main._set_cached_query(key, {"payload": {"answer": "old"}})
        return key
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(query)
        try:
            assert started.wait(3)
            main.invalidate_query_caches("codex_synthetic_race")
        finally:
            release.set()
        key = future.result(3)
    assert key not in main._query_cache


from tests._codex_offline import codex_offline_network  # noqa: F401, E402
