"""Round 3 PR-R3-02 — AuthorizedScope built at the /query route and enforced in the graph.

Covers: the factory shapes (picked / all owned / none owned / auth off), the graph's
fail-closed check (missing, public under auth, other user, outside source, empty filter
that would mean the whole corpus), the resume re-check (ownership changed, deleted
source, other user, legacy checkpoint), and the route wiring for two users with several
sources each.
"""
from __future__ import annotations

import time

import pytest

from app.domains.auth import query_scope as qs
from shared.interfaces.rag import AuthorizedScope
from tests import _qg_build as qb

SENTINEL = qs.NO_OWNED_SOURCES_SENTINEL


# ---- factory ---------------------------------------------------------------------------

def test_factory_picked_sources_under_auth():
    s = qs.build_query_scope(user_id="A", raw_sources=["doc_a1"], resolved_sources=["doc_a1"],
                             auth_protected=True)
    assert (s.user_id, s.source_stems, s.all_sources, s.auth_protected) == ("A", ("doc_a1",), False, True)
    assert s.cache_scope == "A"


def test_factory_nothing_picked_means_listed_owned_stems():
    s = qs.build_query_scope(user_id="A", raw_sources=[], resolved_sources=["doc_a1", "doc_a2"],
                             auth_protected=True)
    assert s.all_sources is True and s.source_stems == ("doc_a1", "doc_a2")
    assert s.allows("doc_a2") and not s.allows("doc_b1")  # protected all_sources != corpus


def test_factory_no_owned_sources_is_an_empty_scope_not_all_sources():
    s = qs.build_query_scope(user_id="A", raw_sources=[], resolved_sources=[SENTINEL],
                             auth_protected=True)
    assert s.source_stems == () and s.all_sources is False
    assert qs.scope_is_empty(s) and not s.allows("doc_a1")


def test_factory_auth_off_keeps_public_corpus():
    s = qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=[], auth_protected=False)
    assert s.cache_scope == "public" and qs.scope_is_corpus(s)
    picked = qs.build_query_scope(user_id=None, raw_sources=["x"], resolved_sources=["x"],
                                  auth_protected=False)
    assert not qs.scope_is_corpus(picked) and picked.allows("x") and not picked.allows("y")


@pytest.mark.parametrize("kwargs", [
    dict(user_id=None, raw_sources=[], resolved_sources=["doc_a1"], auth_protected=True),
    dict(user_id="A", raw_sources=[], resolved_sources=[], auth_protected=True),
    dict(user_id="A", raw_sources=[], resolved_sources=[SENTINEL, "doc_a1"], auth_protected=True),
    dict(user_id="A", raw_sources=[], resolved_sources=["doc_a1"], auth_protected="yes"),
])
def test_factory_refuses_inputs_the_route_never_produces(kwargs):
    with pytest.raises((TypeError, ValueError)):
        qs.build_query_scope(**kwargs)


def test_user_supplied_scope_dict_is_revalidated_not_trusted():
    forged = {"user_id": "A", "source_stems": ["doc_b1"], "all_sources": False,
              "auth_protected": True, "cache_scope": "B"}
    with pytest.raises(ValueError):
        AuthorizedScope.from_json(forged)


# ---- graph-side check --------------------------------------------------------------

def _scope(user, *stems, all_sources=False):
    return AuthorizedScope.from_authorized(user, list(stems), all_sources=all_sources,
                                           auth_protected=True).to_dict()


def _state(**over):
    return {"selected_sources": [], "cache_scope": "public", **over}


@pytest.mark.parametrize("state,auth,reason", [
    (_state(cache_scope="A", selected_sources=["doc_a1"]), False, qs.SCOPE_MISSING),
    (_state(selected_sources=["doc_a1"]), True, qs.SCOPE_MISSING),
    (_state(authorized_scope={"user_id": "A"}, cache_scope="A"), False, qs.SCOPE_INVALID),
    (_state(authorized_scope=AuthorizedScope.from_authorized(None, ["doc_a1"], all_sources=False,
            auth_protected=False).to_dict(), selected_sources=["doc_a1"]), True, qs.SCOPE_NOT_PROTECTED),
    (_state(authorized_scope=_scope("A", "doc_a1"), cache_scope="B", selected_sources=["doc_a1"]),
     False, qs.SCOPE_USER_MISMATCH),
    (_state(authorized_scope=_scope("A", "doc_a1"), cache_scope="A", selected_sources=["doc_b1"]),
     False, qs.SCOPE_SOURCE_OUTSIDE),
    (_state(authorized_scope=_scope("A", "doc_a1", all_sources=True), cache_scope="A",
            selected_sources=[]), False, qs.SCOPE_EXPANDED_TO_CORPUS),
    (_state(authorized_scope=_scope("A", "doc_a1"), cache_scope="A", selected_sources=[SENTINEL]),
     False, qs.SCOPE_INVALID),
])
def test_check_state_scope_fails_closed(state, auth, reason):
    scope, err = qs.check_state_scope(state, auth_required=auth)
    assert scope is None and err == reason


def test_check_state_scope_accepts_route_shapes():
    ok = [
        _state(authorized_scope=_scope("A", "doc_a1", "doc_a2"), cache_scope="A",
               selected_sources=["doc_a2"]),
        _state(authorized_scope=_scope("A", "doc_a1", "doc_a2", all_sources=True), cache_scope="A",
               selected_sources=["doc_a1", "doc_a2"]),
        _state(authorized_scope=_scope("A"), cache_scope="A", selected_sources=[SENTINEL]),
        _state(authorized_scope=AuthorizedScope.from_authorized(None, [], all_sources=True,
               auth_protected=False).to_dict(), selected_sources=[]),
    ]
    for state in ok:
        _, err = qs.check_state_scope(state, auth_required=False)
        assert err is None, state
    # No scope, no auth: only a legacy graph built with scope_required=False keeps the old
    # behaviour; by default (and in the production graph) it fails closed (SEC-04 S5).
    assert qs.check_state_scope(_state(), auth_required=False, scope_required=False) == (None, None)
    assert qs.check_state_scope(_state(), auth_required=False)[1] == qs.SCOPE_MISSING


class _RecordingRetriever:
    def __init__(self, chunks):
        self.chunks, self.calls = chunks, []

    def retrieve(self, q, *, selected_sources=None, **_):
        self.calls.append(list(selected_sources or []))
        allowed = set(selected_sources or [])
        return [c for c in self.chunks if not allowed or c.video_stem in allowed]


def _graph(monkeypatch, chunks, **env):
    qb.base_env(monkeypatch, **env)
    rec = _RecordingRetriever(chunks)
    g, cache = qb.build(retriever=rec)
    return g, rec, cache


def test_graph_refuses_out_of_scope_selection_before_retrieval(monkeypatch):
    g, rec, cache = _graph(monkeypatch, [qb.StubChunk("B secret", "doc_b1", 9)])
    out = qb.run(g, qb.init_state("q", authorized_scope=_scope("A", "doc_a1"), cache_scope="A",
                                  selected_sources=["doc_b1"]), thread_id="oos")
    assert out["status_code"] == 403 and out["payload"]["scope_status"] == "INVALID_SCOPE"
    assert rec.calls == [] and cache == {}          # no retrieval, nothing cached
    assert not out.get("retrieved_chunks")


def test_graph_refuses_protected_scope_with_empty_filter(monkeypatch):
    """An empty selected_sources means the whole corpus to the retriever (router expansion)."""
    g, rec, _ = _graph(monkeypatch, [qb.StubChunk("B secret", "doc_b1", 9)])
    out = qb.run(g, qb.init_state("q", authorized_scope=_scope("A", "doc_a1", all_sources=True),
                                  cache_scope="A", selected_sources=[]), thread_id="expand")
    assert out["status_code"] == 403 and rec.calls == []


def test_graph_refuses_missing_scope_when_auth_is_on(monkeypatch):
    g, rec, _ = _graph(monkeypatch, [qb.StubChunk("text", "doc_a1", 1)], AUTH_PROTECT_APP_APIS="true")
    out = qb.run(g, qb.init_state("q", selected_sources=["doc_a1"]), thread_id="missing")
    assert out["status_code"] == 403 and rec.calls == []


def test_graph_empty_scope_answers_not_found_without_corpus(monkeypatch):
    g, rec, _ = _graph(monkeypatch, [qb.StubChunk("global secret", "doc_other", 1)])
    out = qb.run(g, qb.init_state("q", authorized_scope=_scope("A"), cache_scope="A",
                                  selected_sources=[SENTINEL]), thread_id="empty")
    # Short-circuited in CheckSources: no retriever call at all, not even with the sentinel.
    assert rec.calls == [] and not out.get("retrieved_chunks")
    assert out.get("status_code") == 200 and out.get("runtime_path") == "empty_scope"


def test_graph_two_sources_same_user_both_reachable(monkeypatch):
    chunks = [qb.StubChunk("a1 text", "doc_a1", 1), qb.StubChunk("a2 text", "doc_a2", 2),
              qb.StubChunk("b1 secret", "doc_b1", 3)]
    g, rec, _ = _graph(monkeypatch, chunks)
    out = qb.run(g, qb.init_state("q", authorized_scope=_scope("A", "doc_a1", "doc_a2", all_sources=True),
                                  cache_scope="A", selected_sources=["doc_a1", "doc_a2"]), thread_id="two")
    assert rec.calls == [["doc_a1", "doc_a2"]]
    assert sorted(out["retrieved_stems"]) == ["doc_a1", "doc_a2"]


# ---- resume re-check -----------------------------------------------------------------

def test_resume_recheck_policy():
    sc = _scope("A", "doc_a1", "doc_a2")
    r = qs.recheck_scope_for_resume
    assert r(sc, user_id="A", owned={"doc_a1", "doc_a2"}, evidence_stems=["doc_a1"], auth_protected=True) is None
    assert r(sc, user_id="B", owned={"doc_a1", "doc_a2"}, evidence_stems=[], auth_protected=True) == qs.SCOPE_USER_MISMATCH
    # doc_a2 deleted / re-owned since the pause
    assert r(sc, user_id="A", owned={"doc_a1"}, evidence_stems=["doc_a1"], auth_protected=True) == qs.SCOPE_REVOKED
    # evidence from a source no longer owned
    assert r(_scope("A", "doc_a1"), user_id="A", owned={"doc_a1"}, evidence_stems=["doc_b1"],
             auth_protected=True) == qs.SCOPE_REVOKED
    assert r({"bad": 1}, user_id="A", owned=set(), evidence_stems=[], auth_protected=True) == qs.SCOPE_INVALID
    # legacy checkpoint (no scope): resumable only while its evidence is still owned
    assert r(None, user_id="A", owned={"doc_a1"}, evidence_stems=["Doc A1"], auth_protected=True) is None
    assert r(None, user_id="A", owned={"doc_a1"}, evidence_stems=["doc_b1"], auth_protected=True) == qs.SCOPE_REVOKED
    # auth off: unchanged behaviour
    assert r(None, user_id=None, owned=(), evidence_stems=["x"], auth_protected=False) is None


# ---- route wiring --------------------------------------------------------------------

class _CaptureGraph:
    def __init__(self):
        self.states = []

    def invoke(self, payload, config=None, **_k):
        self.states.append(dict(payload or {}))
        return {"payload": {"answer": "ok"}, "status_code": 200}

    def get_state(self, config):
        class _S:
            next = ()
            tasks = []
            values = {}
        return _S()


REGISTRY = {
    "a1": {"source_stem": "doc_a1", "user_id": "A"},
    "a2": {"source_stem": "doc_a2", "user_id": "A"},
    "b1": {"source_stem": "doc_b1", "user_id": "B"},
}


@pytest.fixture
def route(client, monkeypatch):
    import app.main as be
    monkeypatch.setattr(be, "_load_source_registry", lambda: REGISTRY)
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)
    graph = _CaptureGraph()
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    return be, graph


def _ask(client, be, monkeypatch, uid, sources):
    monkeypatch.setattr(be, "_current_user_id", lambda: uid)
    r = client.post("/query", json={"q": "nội dung chính?", "sources": sources, "use_memory_tree": False})
    return r


def _wait(graph, n):
    for _ in range(100):
        if len(graph.states) >= n:
            return graph.states[n - 1]
        time.sleep(0.02)
    raise AssertionError("graph was not invoked")


def test_route_builds_scope_for_two_users(route, client, monkeypatch):
    be, graph = route
    assert _ask(client, be, monkeypatch, "A", []).status_code == 202
    st = _wait(graph, 1)
    sa = AuthorizedScope.from_json(st["authorized_scope"])
    assert sa.user_id == "A" and sa.all_sources and set(sa.source_stems) == {"doc_a1", "doc_a2"}
    assert sorted(st["selected_sources"]) == ["doc_a1", "doc_a2"] and st["cache_scope"] == "A"

    assert _ask(client, be, monkeypatch, "A", ["doc_a2"]).status_code == 202
    sa2 = AuthorizedScope.from_json(_wait(graph, 2)["authorized_scope"])
    assert sa2.source_stems == ("doc_a2",) and not sa2.all_sources

    assert _ask(client, be, monkeypatch, "B", []).status_code == 202
    sb = AuthorizedScope.from_json(_wait(graph, 3)["authorized_scope"])
    assert sb.user_id == "B" and sb.source_stems == ("doc_b1",)
    assert not sb.allows("doc_a1") and not sa.allows("doc_b1")


def test_route_rejects_foreign_source_before_any_scope(route, client, monkeypatch):
    be, graph = route
    r = _ask(client, be, monkeypatch, "A", ["doc_a1", "doc_b1"])
    assert r.status_code == 403
    time.sleep(0.05)
    assert graph.states == []


def test_route_ignores_client_supplied_scope(route, client, monkeypatch):
    be, graph = route
    monkeypatch.setattr(be, "_current_user_id", lambda: "A")
    forged = {"user_id": "B", "source_stems": ["doc_b1"], "all_sources": False,
              "auth_protected": True, "cache_scope": "B"}
    r = client.post("/query", json={"q": "x", "sources": ["doc_a1"], "authorized_scope": forged,
                                    "use_memory_tree": False})
    assert r.status_code == 202
    sa = AuthorizedScope.from_json(_wait(graph, 1)["authorized_scope"])
    assert sa.user_id == "A" and sa.source_stems == ("doc_a1",)


def test_route_user_with_no_sources_gets_empty_scope(client, monkeypatch):
    import app.main as be
    monkeypatch.setattr(be, "_load_source_registry", lambda: REGISTRY)
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)
    graph = _CaptureGraph()
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    assert _ask(client, be, monkeypatch, "C", []).status_code == 202
    st = _wait(graph, 1)
    sc = AuthorizedScope.from_json(st["authorized_scope"])
    assert sc.source_stems == () and not sc.all_sources
    assert st["selected_sources"] == [SENTINEL]


# ---- review fixes (independent review of #299) ----------------------------------------

def test_resume_all_sources_scope_ignores_unrelated_deleted_source():
    r = qs.recheck_scope_for_resume
    allsc = _scope("A", "doc_a1", "doc_a2", all_sources=True)
    # doc_a2 deleted, the answer only used doc_a1: still resumable
    assert r(allsc, user_id="A", owned={"doc_a1"}, evidence_stems=["doc_a1"], auth_protected=True) is None
    # ... but not when the evidence came from the deleted source
    assert r(allsc, user_id="A", owned={"doc_a1"}, evidence_stems=["doc_a2"],
             auth_protected=True) == qs.SCOPE_REVOKED
    # Memory Tree pause: node summaries are not in the evidence lists, so keep the full check
    assert r(allsc, user_id="A", owned={"doc_a1"}, evidence_stems=[], auth_protected=True,
             runtime_path="memory_tree") == qs.SCOPE_REVOKED


@pytest.mark.parametrize("sources", [["a.pdf", ""], ["..."], [None, "a.pdf"], [3]])
def test_route_auth_off_odd_sources_run_as_before(client, monkeypatch, sources):
    import app.main as be
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: False)
    graph = _CaptureGraph()
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    r = client.post("/query", json={"q": "x", "sources": sources, "use_memory_tree": False})
    assert r.status_code == 202
    st = _wait(graph, 1)
    sc, err = qs.check_state_scope(st, auth_required=False)
    assert err is None and not sc.auth_protected
