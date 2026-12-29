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


def test_live_hits_and_epoch(typed, monkeypatch):
    main, scope, redis = typed
    a, b = (scope.select(grant(uid)) for uid in ("A", "B"))
    k = keys(main, a)[0]
    seed(typed, monkeypatch)
    assert main._get_cached_query(k)["payload"]["answer"] == "generated answer"
    assert cache.semantic_lookup(k)["payload"]["answer"] == "generated answer"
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
    monkeypatch.setattr(main, "owned_stems", lambda uid: {"doc"})
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: True)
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


def seed(typed, monkeypatch, question=Q, uid="A"):
    from tests import _qg_build as qb
    main, scope, _ = typed
    qb.base_env(monkeypatch)
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: uid is not None)
    monkeypatch.setattr(main, "owned_stems", lambda user: {"doc"})
    g, _ = qb.build(make_cache_key=main._make_query_cache_key,
                    get_cached=main._get_cached_query, set_cached=main._set_cached_query)
    state = (qb.user_state(question, uid) if uid else
             qb.init_state(question, cache_scope="public", selected_sources=["doc"],
                           authorized_scope=grant().to_dict()))
    qb.run(g, state)
    key = main._make_query_cache_key(question, ["doc"], False, {}, scope.select(grant(uid)))
    assert key in main._query_cache
    return key


def test_missing_entry_record(typed):
    main, scope, redis = typed
    k = keys(main, scope.select(grant("A")))[0]
    main._set_cached_query(k, VALUE)
    cache.semantic_store(k, VALUE)
    assert k not in main._query_cache
    assert not any(":sc2:" in key for key in redis._values)


@pytest.mark.parametrize("uid", ["A", None])
def test_l1_rechecks_grant_and_record(typed, monkeypatch, uid):
    main, scope, redis = typed
    monkeypatch.setenv("SEC03_CACHE_PROFILE", "single_tenant_legacy")
    k = seed(typed, monkeypatch, uid=uid)
    monkeypatch.setattr(cache, "_SEMANTIC_ENABLED", False)
    assert main._get_cached_query(k)
    other = AuthorizedScope.from_authorized(uid, ["other"], all_sources=False,
                                            auth_protected=bool(uid))
    changed = keys(main, scope.select(other))[0]
    assert k == changed
    assert main._get_cached_query(changed) is None
    value = main._query_cache[k]["value"]
    value["payload"]["answer"] = "changed"
    assert main._get_cached_query(k) is None
    main._query_cache[k]["value"] = VALUE
    assert main._get_cached_query(k) is None


@pytest.mark.parametrize("kind", ["exact", "exact_nodia", "semantic", "semantic_judged"])
def test_semantic_document_decision(typed, monkeypatch, kind):
    main, scope, redis = typed
    q = "nội dung là gì" if kind == "exact_nodia" else Q
    k = seed(typed, monkeypatch, q)
    query = {"exact": Q, "exact_nodia": "noi dung la gi"}.get(kind, "another question")
    lookup = main._make_query_cache_key(query, ["doc"], False, {}, k.scope)
    monkeypatch.setattr(cache, "_JUDGE_ENABLED", kind == "semantic_judged")
    monkeypatch.setattr(cache, "judge_reuse", lambda *a, **kw: True)
    monkeypatch.setattr(cache, "_cosine", lambda *a: 0.84 if kind == "semantic_judged" else 1.0)
    counter = "hits_" + kind
    before = cache.METRICS[counter]
    assert cache.semantic_lookup(lookup)
    assert cache.METRICS[counter] == before + 1
    for decision in [None, set(), {"other"}]:
        monkeypatch.setattr(main, "owned_stems", lambda uid: decision)
        assert cache.semantic_lookup(lookup) is None
    monkeypatch.setattr(main, "owned_stems", lambda uid: {"doc"})
    entry_key = next(key for key in redis._values if ":sc2:" in key and ":e:" in key)
    entry = json.loads(redis.get(entry_key))
    entry.pop("answer_evidence")
    redis.set(entry_key, json.dumps(entry))
    assert cache.semantic_lookup(lookup) is None
    assert cache.METRICS[counter] == before + 1


@pytest.mark.parametrize("warm", [True, False])
@pytest.mark.parametrize("allowed", [True, False])
def test_follower_rechecks_live_documents(typed, monkeypatch, warm, allowed):
    main, _, redis = typed
    seed(typed, monkeypatch)
    monkeypatch.setattr(main, "_sf_enabled", lambda: True)
    monkeypatch.setattr(main, "_hitl_active", lambda: False)
    monkeypatch.setattr(main, "_evidence_gate_on", lambda: False)
    monkeypatch.setattr(redis, "set", lambda *a, **kw: False)
    monkeypatch.setattr(redis, "exists", lambda k: False, raising=False)
    monkeypatch.setattr(main, "_sf_num", lambda name, default: 0.05 if "POLL" in name else 1)
    delivered = []
    monkeypatch.setattr(main, "_finalize_from_cache", lambda *a, **kw: delivered.append(True))
    current = {"doc"} if warm and allowed else set()
    monkeypatch.setattr(main, "owned_stems", lambda uid: current)
    def waiting():
        if allowed:
            current.add("doc")
    before = main._SF_METRICS["follower_hit"]
    result = main._single_flight_try("job", Q, ["doc"], False, None, None, "session",
                                     user_id="A", enforce_owner=True, cache_scope="A",
                                     authorized_scope=grant("A").to_dict(), release_for_wait=waiting)
    assert result["served"] is allowed
    assert bool(delivered) is allowed
    assert main._SF_METRICS["follower_hit"] == before + int(allowed)


def test_graph_rejects_bare_payload(typed, monkeypatch):
    from tests import _qg_build as qb
    main, _, _ = typed
    qb.base_env(monkeypatch)
    g, _ = qb.build(make_cache_key=main._make_query_cache_key, get_cached=lambda k: VALUE)
    result = qb.run(g, qb.user_state(Q, "A"))
    assert result["payload"]["answer"] == "generated answer"


def test_complete_retrieval_bound_before_filtering(typed, monkeypatch):
    from app.domains.cache import answer_evidence as evidence
    main, scope, _ = typed
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: True)
    grant_ab = AuthorizedScope.from_authorized("A", ["doc", "second"], all_sources=False,
                                               auth_protected=True)
    k = main._make_query_cache_key(Q, ["doc", "second"], False, {}, scope.select(grant_ab))
    state = {"retrieved_stems": ["doc"], "retrieved_chunk_ids": [1], "retrieved_chunks": ["one"]}
    incomplete = evidence.retrieved(k, ["doc"], [1, 2], ["one", "two"])
    assert evidence.generated(incomplete, state, VALUE["payload"]) is None
    full = evidence.retrieved(k, ["doc", "second"], [1, 2], ["one", "two"])
    assert evidence.generated(full, dict(state, retrieved_chunks=["changed"]), VALUE["payload"]) is None
    generated = evidence.generated(full, state, VALUE["payload"])
    owned = {"doc", "second"}
    monkeypatch.setattr(main, "owned_stems", lambda uid: owned)
    main._set_cached_query(generated, dict(VALUE, answer_evidence=generated.proof))
    assert main._get_cached_query(k)
    owned.remove("second")
    assert main._get_cached_query(k) is None
    assert cache.semantic_lookup(k) is None
    owned.add("second")
    record, seal = generated.proof
    truncated = json.dumps(json.loads(record)[:1])
    main._query_cache[k]["value"]["answer_evidence"] = (truncated, seal)
    assert main._get_cached_query(k) is None


def test_no_decision_and_unavailable_policy(typed, monkeypatch):
    main, scope, _ = typed
    k = seed(typed, monkeypatch)
    def unavailable(*args):
        raise RuntimeError("synthetic unavailable owner view")
    for decide in (None, lambda *a: None, lambda *a: 1, unavailable):
        lookup = scope.AnswerKey(str(k), k.scope, decide)
        assert main._get_cached_query(lookup) is None
        assert cache.semantic_lookup(lookup) is None
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: False)
    assert main._get_cached_query(k) is None


def test_judge_rechecks_after_decision(typed, monkeypatch):
    main, _, _ = typed
    key = seed(typed, monkeypatch)
    lookup = main._make_query_cache_key("another question", ["doc"], False, {}, key.scope)
    owned = {"doc"}
    monkeypatch.setattr(main, "owned_stems", lambda uid: owned)
    monkeypatch.setattr(cache, "_JUDGE_ENABLED", True)
    monkeypatch.setattr(cache, "_cosine", lambda *a: 0.84)
    calls = []
    def judge(*a, **kw):
        calls.append(True)
        owned.clear()
        return True
    monkeypatch.setattr(cache, "judge_reuse", judge)
    before = cache.METRICS["hits_semantic_judged"]
    assert cache.semantic_lookup(lookup) is None
    assert cache.semantic_lookup(lookup) is None
    assert calls == [True]
    assert cache.METRICS["hits_semantic_judged"] == before


def test_follower_rejects_leader_receipt(typed, monkeypatch):
    main, _, redis = typed
    leader = main._get_cached_query(seed(typed, monkeypatch))
    assert leader
    monkeypatch.setattr(main, "_get_cached_query", lambda key: leader)
    monkeypatch.setattr(main, "_sf_enabled", lambda: True)
    monkeypatch.setattr(main, "_hitl_active", lambda: False)
    monkeypatch.setattr(main, "_evidence_gate_on", lambda: False)
    monkeypatch.setattr(redis, "set", lambda *a, **kw: False)
    monkeypatch.setattr(redis, "exists", lambda k: False, raising=False)
    monkeypatch.setattr(main, "_sf_num", lambda name, default: 0.1)
    monkeypatch.setattr(main, "_finalize_from_cache", lambda *a, **kw: pytest.fail("wrong caller"))
    result = main._single_flight_try("job", Q, ["doc"], False, None, None, "session",
                                     user_id="A", enforce_owner=True, cache_scope="A",
                                     authorized_scope=grant("A").to_dict())
    assert not result["served"]


def test_query_warm_answer_rechecks_after_route_admission(typed, client, monkeypatch):
    """The route grants both requests. The document check changes before reuse."""
    from threading import Event
    from tests.test_mr_r3_authorized_scope import _CaptureGraph, _wait

    main, _, redis = typed
    seed(typed, monkeypatch)
    graph = _CaptureGraph()
    served = Event()
    monkeypatch.setattr(main, "QUERY_GRAPH", graph)
    monkeypatch.setattr(main, "_current_user_id", lambda: "A")
    monkeypatch.setattr(main, "_reserve_usage_context", lambda *a, **kw: None)
    monkeypatch.setattr(main, "_sf_enabled", lambda: True)
    monkeypatch.setattr(main, "_hitl_active", lambda: False)
    monkeypatch.setattr(main, "_evidence_gate_on", lambda: False)
    monkeypatch.setattr(main, "_finalize_from_cache", lambda *a, **kw: served.set())
    monkeypatch.setattr(redis, "set", lambda *a, **kw: True)
    monkeypatch.setattr(main, "_get_session_history_safe", lambda *a, **kw: [])
    request = {"q": Q, "sources": ["doc"], "use_memory_tree": False}
    assert client.post("/query", json=request).status_code == 202
    assert served.wait(3)
    assert not graph.states
    served.clear()
    decisions = iter([{"doc"}, set()])
    monkeypatch.setattr(main, "owned_stems", lambda uid: next(decisions, set()))
    assert client.post("/query", json=request).status_code == 202
    assert _wait(graph, 1)["cache_scope"] == "A"
    assert not served.is_set()
