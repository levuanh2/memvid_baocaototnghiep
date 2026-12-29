"""SEC-03: synthetic identities, real cache entry points, no external services."""
import json

import numpy as np
import pytest

from app.domains.cache import llm_cache as cache
from shared.interfaces.rag import AuthorizedScope, PublicRegistryScope
from tests.test_llm_cache import FakeRedis
from tests.test_mr_r3_cache_epoch import _chunk

Q = "what is in the document"
VALUE = {"payload": {"answer": "synthetic answer"}, "status": 200}


def grant(uid=None, registry=None):
    return AuthorizedScope.from_authorized(uid, ["doc"], all_sources=False,
                                           auth_protected=uid is not None,
                                           public_registry=registry)


@pytest.fixture
def typed(client, monkeypatch):
    import app.main as main
    from app.domains.cache import scope
    monkeypatch.setenv("SEC03_TYPED_CACHE", "1")
    monkeypatch.delenv("SEC03_CACHE_PROFILE", raising=False)
    monkeypatch.delenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", raising=False)
    monkeypatch.setattr(cache, "_SEMANTIC_ENABLED", True)
    monkeypatch.setattr(cache, "_RETRIEVAL_ENABLED", True)
    monkeypatch.setattr(cache, "encode_query_cached", lambda q: np.ones(8, dtype=np.float32))
    redis = FakeRedis()
    monkeypatch.setattr(cache.redis_client, "get_redis", lambda: redis)
    monkeypatch.setattr(main, "_query_cache", type(main._query_cache)())
    return main, scope, redis


def keys(main, s):
    return (main._make_query_cache_key(Q, ["doc"], False, {}, s),
            cache._bucket_id(["doc"], None, None, False, s),
            cache._retrieval_key(Q, ["doc"], 4, None, None, s, "fixed"),
            cache.single_flight_key(Q, ["doc"], None, None, False, s),
            cache.source_context_hash(["doc"], None, None, False, s),
            cache._epoch_scope_field(s))


def test_partition_and_profile(typed, monkeypatch):
    main, scope, _ = typed
    assert scope.select(grant()) is None
    monkeypatch.setenv("SEC03_CACHE_PROFILE", "single_tenant_legacy")
    groups = [keys(main, scope.select(grant(uid))) for uid in
              (None, "7", "α", "v2\x1flegacy_open\x1f0:")]
    for column in zip(*groups):
        assert all(column) and len(set(column)) == 4
    assert scope.select(grant("α")).tag.endswith("2:α")


def test_public_generation_is_distinct_but_ineligible(typed, monkeypatch):
    main, scope, _ = typed
    monkeypatch.setenv("SEC03_CACHE_PROFILE", "single_tenant_legacy")
    def public(gen):
        return scope.select(grant(registry=PublicRegistryScope.checked(
            gen, [("00000000-0000-0000-0000-000000000001", 1, "doc")])))
    assert len({public(7).tag, public(8).tag, scope.select(grant("7")).tag}) == 3
    monkeypatch.setattr(cache.redis_client, "get_redis", lambda: pytest.fail("public cache access"))
    assert keys(main, public(7)) == (None,) * 6
    assert cache.retrieval_get(Q, ["doc"], 4, None, None, public(7)) is None
    cache.retrieval_put(Q, ["doc"], 4, None, None, [_chunk("x")], public(7))
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "1")
    assert scope.select(grant()) is None


@pytest.mark.parametrize("bad", [None, "", "public", "A", "v2\x1faccount\x1f1:A",
                                 {"kind": "account", "value": "A"}, object()])
def test_no_key_no_io(typed, bad, monkeypatch):
    main, _, redis = typed
    monkeypatch.setattr(cache.redis_client, "get_redis", lambda: pytest.fail("cache access"))
    assert keys(main, bad) == (None,) * 6
    assert cache.read_epoch(bad) is None
    if bad is not None:
        cache.bump_epoch(bad)
    assert cache.retrieval_get(Q, [], 4, None, None, bad) is None
    cache.retrieval_put(Q, [], 4, None, None, [_chunk("x")], bad)
    for k in [None, "plain", json.dumps({"q": Q, "cache_scope": bad}, default=str)]:
        main._set_cached_query(k, VALUE)
        assert main._get_cached_query(k) is None
        cache.semantic_store(k, VALUE)
        assert cache.semantic_lookup(k) is None
    assert not main._query_cache and not redis._values


def test_live_hits_and_epoch(typed):
    main, scope, redis = typed
    a, b = (scope.select(grant(uid)) for uid in ("A", "B"))
    k = keys(main, a)[0]
    main._set_cached_query(k, VALUE)
    assert main._get_cached_query(k) == VALUE
    assert cache.semantic_lookup(k)["payload"] == VALUE["payload"]
    assert main._get_cached_query(keys(main, b)[0]) is None
    assert main._get_cached_query(str(k)) is None
    args = (Q, ["doc"], 4, None, None)
    cache.retrieval_put(*args, [_chunk("x")], a)
    assert cache.retrieval_get(*args, a)[0].text == "x"
    assert cache.retrieval_get(*args, b) is None
    assert any(":sc2:" in key for key in redis._values)
    assert any(":ret2:" in key for key in redis._values)
    cache.bump_epoch(a)
    assert main._get_cached_query(k) is None
    assert cache.retrieval_get(*args, a) is None


def test_legacy_transition(typed, monkeypatch):
    main, scope, _ = typed
    a = scope.select(grant("A"))
    new = keys(main, a)
    monkeypatch.delenv("SEC03_TYPED_CACHE")
    old = keys(main, a.tag)
    assert all(x != y for x, y in zip(new, old))
    assert keys(main, None) == keys(main, "public")
    main._set_cached_query(old[0], VALUE)
    assert main._get_cached_query(old[0]) == VALUE
    monkeypatch.setenv("SEC03_TYPED_CACHE", "1")
    assert main._get_cached_query(old[0]) is None


def test_graph_requires_matching_authorization(typed, monkeypatch):
    main, _, _ = typed
    from tests import _qg_build as qb
    qb.base_env(monkeypatch)
    g, _ = qb.build(make_cache_key=main._make_query_cache_key,
                    get_cached=main._get_cached_query, set_cached=main._set_cached_query)
    for i, uid in enumerate(["A", "B", "A"]):
        result = qb.run(g, qb.user_state(Q, uid), thread_id=str(i))
        assert (result.get("runtime_path") == "cache") == (i == 2)
    assert len(main._query_cache) == 2


def test_query_rejects_client_scope(typed, client, monkeypatch):
    main, _, _ = typed
    from tests.test_mr_r3_authorized_scope import _CaptureGraph, _wait
    graph = _CaptureGraph()
    monkeypatch.setattr(main, "QUERY_GRAPH", graph)
    monkeypatch.setattr(main, "_sf_enabled", lambda: True)
    monkeypatch.setattr(cache, "single_flight_key", lambda *a: pytest.fail("coalescing"))
    response = client.post("/query", json={"q": Q, "sources": [], "use_memory_tree": False,
                                           "cache_scope": "A", "authorized_scope": grant("A").to_dict()})
    assert response.status_code == 202
    assert _wait(graph, 1)["cache_scope"] == "public"


def test_conversation_requires_typed_hash(typed):
    from app.domains.conversation.context_builder import _scope_matches
    main, scope, _ = typed
    h = keys(main, scope.select(grant("A")))[4]
    msg = {"selected_source_ids": ["doc"]}
    assert not _scope_matches(msg, h, ("doc",))
    assert not _scope_matches(msg, None, ("doc",))
    msg["source_context_hash"] = h
    assert _scope_matches(msg, h, ("doc",))


def test_single_flight_checks_caller_before_lock(typed, monkeypatch):
    main, _, redis = typed
    locks = []
    monkeypatch.setattr(main, "_sf_enabled", lambda: True)
    monkeypatch.setattr(main, "_hitl_active", lambda: False)
    monkeypatch.setattr(main, "_evidence_gate_on", lambda: False)
    monkeypatch.setattr(redis, "set", lambda k, *a, **kw: locks.append(k) or True)
    def attempt(uid):
        return main._single_flight_try("job", Q, ["doc"], False, None, None, "session",
                                       user_id=uid, enforce_owner=True, cache_scope="A",
                                       authorized_scope=grant("A").to_dict())
    assert attempt("B")["lock"] is None
    assert not locks
    assert ":sf2:" in attempt("A")["lock"][0]
    assert len(locks) == 1


def test_no_partition_skips_graph_caches(typed, monkeypatch):
    from tests import _qg_build as qb
    qb.base_env(monkeypatch)
    def forbidden(*args, **kw):
        pytest.fail("unscoped graph cache access")
    graph, _ = qb.build(make_cache_key=forbidden, retrieval_cache_get=forbidden,
                        retrieval_cache_put=forbidden, set_cached=forbidden)
    result = qb.run(graph, qb.init_state(Q))
    assert result["payload"]["answer"] == "generated answer"


def test_query_account_hash_uses_verified_user(typed, client, monkeypatch):
    main, scope, _ = typed
    from tests.test_mr_r3_authorized_scope import _CaptureGraph, _wait
    graph = _CaptureGraph()
    monkeypatch.setattr(main, "QUERY_GRAPH", graph)
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(main, "_current_user_id", lambda: "A")
    monkeypatch.setattr(main, "_load_source_registry",
                        lambda: {"id": {"source_stem": "doc", "user_id": "A"}})
    monkeypatch.setattr(main, "_all_document_stem_owners", lambda stems: {"doc": {"A"}})
    monkeypatch.setattr(main, "_reserve_usage_context", lambda *a, **kw: None)
    monkeypatch.setattr(main, "_conversation_enabled", lambda: True)
    monkeypatch.setattr(main, "_sf_enabled", lambda: False)
    response = client.post("/query", json={"q": Q, "sources": ["doc"], "use_memory_tree": False,
                                           "cache_scope": "B", "authorized_scope": grant("B").to_dict()})
    assert response.status_code == 202
    state = _wait(graph, 1)
    assert state["cache_scope"] == "A"
    expected = cache.source_context_hash(["doc"], None, None, False, scope.select(grant("A")))
    assert expected and state["source_context_hash"] == expected


def test_mutation_epoch_and_gate(typed, monkeypatch):
    main, scope, redis = typed
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: True)
    a = scope.select(grant("A"))
    before = main._gate_live_data_version("A")
    assert before
    cache.bump_epoch(main._cache_scope_for("A"))
    assert main._gate_live_data_version("A") != before
    field = cache._epoch_scope_field(a)
    assert field.startswith("s2:")
    assert int(redis.hmget(cache._epoch_state_key(), [field])[0]) == 1
