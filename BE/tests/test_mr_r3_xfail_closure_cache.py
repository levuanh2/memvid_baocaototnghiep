"""CACHE-RACE-01 closure: a store that started before an invalidation never becomes a hit.

The race: `semantic_store` is paused inside the embedding call, an invalidation runs,
then the store resumes. Two gaps made it write the old answer into the live bucket:

1. `invalidate_all()` only deleted keys; it never moved the epoch, so it was a purge and
   not a fence (an epoch-bearing key still matched the live epoch afterwards).
2. A key without `epoch` / `index_version` took the LIVE values after the embedding, so
   even a bumped epoch was invisible to it.

Each case below names which gap it guards; every guard fails with that half of the fix
reverted (see XFAIL-CLOSURE.md). Positive controls prove the fixture can produce a hit,
so an unconditional miss cannot pass. FakeRedis runs always; the real-Redis variant uses
the local REDIS_URL under a random namespace and skips when it is not reachable.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import numpy as np
import pytest

from tests.test_llm_cache import FakeRedis
from tests.test_mr_r3_cache_epoch import backend  # noqa: F401  (fixture)

_VALUE = {"payload": {"answer": "old answer"}, "status": 200}


@pytest.fixture()
def fake_cache(monkeypatch):
    from app.domains.cache import llm_cache as cache
    redis = FakeRedis()
    monkeypatch.setattr(cache.redis_client, "get_redis", lambda: redis)
    monkeypatch.setattr(cache, "index_version", lambda: "synthetic-v1")
    monkeypatch.setattr(cache, "_SEMANTIC_ENABLED", True)
    return cache


def _key(cache, *, with_epoch: bool, scope: str = "synthetic-A", **extra) -> str:
    d = {"q": "Explain synthetic fixture", "sources": ["a"], "cache_scope": scope,
         "use_memory_tree": False, **extra}
    if with_epoch:
        d["epoch"] = cache.read_epoch(scope)
        d["index_version"] = cache.index_version()
    return json.dumps(d)


def _fresh_key(cache, scope: str = "synthetic-A") -> str:
    return _key(cache, with_epoch=True, scope=scope)


def _store_racing(cache, monkeypatch, key, invalidate, value=_VALUE):
    """Run semantic_store(key) with `invalidate()` executed while it embeds."""
    entered, release = Event(), Event()

    def embed(q):
        entered.set()
        assert release.wait(3)
        return np.ones(8, dtype=np.float32)

    monkeypatch.setattr(cache, "encode_query_cached", embed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(cache.semantic_store, key, value)
        try:
            assert entered.wait(3)
            if invalidate is not None:
                invalidate()
        finally:
            release.set()
        fut.result(3)


# ------------------------------------------------------------------ positive controls
@pytest.mark.parametrize("with_epoch", [False, True])
def test_control_store_without_invalidation_is_a_hit(fake_cache, monkeypatch, with_epoch):
    _store_racing(fake_cache, monkeypatch, _key(fake_cache, with_epoch=with_epoch), None)
    assert fake_cache.semantic_lookup(_fresh_key(fake_cache)) == _VALUE


def test_control_store_after_invalidation_is_a_hit(fake_cache, monkeypatch):
    """A store that STARTS after the invalidation is current and must still be cached."""
    fake_cache.invalidate_all()
    _store_racing(fake_cache, monkeypatch, _key(fake_cache, with_epoch=True), None)
    assert fake_cache.semantic_lookup(_fresh_key(fake_cache)) == _VALUE


# ---------------------------------------------------------------------------- guards
def test_purge_only_fences_an_epoch_bearing_store(fake_cache, monkeypatch):
    """Guards gap 1: invalidate_all() alone must move the epoch."""
    key = _key(fake_cache, with_epoch=True)
    before = fake_cache.METRICS["write_skipped_stale"]
    _store_racing(fake_cache, monkeypatch, key, fake_cache.invalidate_all)
    assert fake_cache.semantic_lookup(_fresh_key(fake_cache)) is None
    assert fake_cache.METRICS["write_skipped_stale"] == before + 1


@pytest.mark.parametrize("invalidation", ["bump_only", "bump_then_purge"])
def test_epochless_store_pins_versions_before_embedding(fake_cache, monkeypatch, invalidation):
    """Guards gap 2: an epoch-less key must not adopt the epoch that is live after the
    embedding. `bump_then_purge` is what main.invalidate_query_caches does."""
    def invalidate():
        fake_cache.bump_epoch()
        if invalidation == "bump_then_purge":
            fake_cache.invalidate_all()
    _store_racing(fake_cache, monkeypatch, _key(fake_cache, with_epoch=False), invalidate)
    assert fake_cache.semantic_lookup(_fresh_key(fake_cache)) is None
    assert fake_cache.semantic_lookup(_key(fake_cache, with_epoch=False)) is None


def test_epochless_store_pins_index_version(fake_cache, monkeypatch):
    """Guards gap 2 for a reindex: index_version is pinned the same way as the epoch."""
    def reindex():
        monkeypatch.setattr(fake_cache, "index_version", lambda: "synthetic-v2")
    _store_racing(fake_cache, monkeypatch, _key(fake_cache, with_epoch=False), reindex)
    # The live index moved to v2 while the store embedded: nothing reachable under v2.
    assert fake_cache.semantic_lookup(_key(fake_cache, with_epoch=False)) is None
    assert fake_cache.semantic_lookup(_fresh_key(fake_cache)) is None


@pytest.mark.parametrize("backend", ["redis_on"], indirect=True)
@pytest.mark.parametrize("with_epoch", [False, True])
def test_real_redis_purge_during_embedding_is_never_served(backend, monkeypatch, with_epoch):
    """Both gaps on a real Redis: the shared epoch hash, HINCRBY and SCAN/DEL."""
    from app.domains.cache import llm_cache as cache
    monkeypatch.setattr(cache, "_SEMANTIC_ENABLED", True)
    key = _key(cache, with_epoch=with_epoch, scope="public")
    _store_racing(cache, monkeypatch, key, cache.invalidate_all)
    assert cache.semantic_lookup(_fresh_key(cache, "public")) is None
    # Positive control on the same Redis: a store after the purge is a hit.
    _store_racing(cache, monkeypatch, _key(cache, with_epoch=True, scope="public"), None)
    assert cache.semantic_lookup(_fresh_key(cache, "public")) == _VALUE


@pytest.mark.parametrize("backend", ["redis_on"], indirect=True)
def test_route_invalidation_with_production_key_is_never_served(backend, monkeypatch):
    """P2-3 of the #301 review: the production path (main._make_query_cache_key, then
    main.invalidate_query_caches while the L2 store embeds). Passed before this fix too;
    kept as the regression for the route-level contract."""
    main, client = backend
    from app.domains.cache import llm_cache as cache
    monkeypatch.setattr(cache, "_SEMANTIC_ENABLED", True)
    key = main._make_query_cache_key("what is in the doc", ["doc"], False, None, "public")
    _store_racing(cache, monkeypatch, key,
                  lambda: main.invalidate_query_caches("codex_synthetic_race"))
    fresh = main._make_query_cache_key("what is in the doc", ["doc"], False, None, "public")
    assert fresh != key
    assert main._get_cached_query(fresh) is None
    assert cache.semantic_lookup(fresh) is None

