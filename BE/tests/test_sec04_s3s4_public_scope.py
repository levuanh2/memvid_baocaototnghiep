"""SEC-04 S3/S4: the anonymous principal's scope comes from the S2 public registry.

Off by default (SEC04_ANONYMOUS_PUBLIC_SCOPE). With it on and auth off, an anonymous
/query is resolved against ONE registry snapshot: a pick outside it is 403
`forbidden_source` before the graph runs, nothing picked means the registry's documents
only, and an empty or unreadable registry allows nothing. The scope never takes the
public all_sources (corpus) shape and carries the generation it was built from. With the
flag off, or with auth on, behaviour is unchanged. Synthetic registry rows only; no
database, no flag in production.
"""
from __future__ import annotations

import time

import pytest

from app.domains.auth import query_scope as qs
from app.domains.documents.public_registry import DENIED, PublicDocument, PublicSnapshot
from shared.interfaces.rag import AuthorizedScope
from tests.test_mr_r3_authorized_scope import _CaptureGraph

SENTINEL = qs.NO_OWNED_SOURCES_SENTINEL
DOC_A = "00000000-0000-0000-0000-00000000000a"
DOC_B = "00000000-0000-0000-0000-00000000000b"
TWO_PUBLIC = PublicSnapshot(7, (PublicDocument(DOC_A, 3, "pub_a"), PublicDocument(DOC_B, 1, "pub_b")))
EMPTY = PublicSnapshot(0, ())


# ---- S4: the scope factory ----------------------------------------------------------------

def test_public_scope_enumerates_registry_stems_never_the_corpus():
    s = qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=["pub_a", "pub_b"],
                             auth_protected=False, public_registry=True, public_generation=7)
    assert (s.user_id, s.source_stems, s.all_sources, s.auth_protected) == (None, ("pub_a", "pub_b"), False, False)
    assert s.public_generation == 7 and s.cache_scope == "public"
    assert not qs.scope_is_corpus(s)
    assert s.allows("pub_a") and not s.allows("private_c")


@pytest.mark.parametrize("resolved,generation", [([SENTINEL], 0), ([SENTINEL], 5), ([], None), (["pub_a"], None)])
def test_empty_or_unreadable_registry_allows_nothing(resolved, generation):
    s = qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=resolved,
                             auth_protected=False, public_registry=True, public_generation=generation)
    assert s.source_stems == () and not s.all_sources
    assert qs.scope_is_empty(s) and not s.allows("pub_a") and not s.allows("anything")


def test_public_scope_round_trips_and_legacy_json_is_unchanged():
    s = qs.build_query_scope(user_id=None, raw_sources=["pub_a"], resolved_sources=["pub_a"],
                             auth_protected=False, public_registry=True, public_generation=2)
    assert AuthorizedScope.from_json(s.to_json()) == s
    legacy = AuthorizedScope.from_authorized("A", ["doc_a1"], all_sources=True, auth_protected=True)
    assert set(legacy.to_dict()) == {"user_id", "source_stems", "all_sources", "auth_protected", "cache_scope"}


@pytest.mark.parametrize("kwargs", [
    dict(user_id="A", stems=["x"], all_sources=False, auth_protected=True, public_generation=1),
    dict(user_id=None, stems=[], all_sources=True, auth_protected=False, public_generation=1),
    dict(user_id=None, stems=["x"], all_sources=False, auth_protected=False, public_generation=-1),
    dict(user_id=None, stems=["x"], all_sources=False, auth_protected=False, public_generation=True),
    dict(user_id=None, stems=["x"], all_sources=False, auth_protected=False, public_generation="3"),
])
def test_generation_only_on_an_enumerated_anonymous_scope(kwargs):
    stems = kwargs.pop("stems")
    user = kwargs.pop("user_id")
    with pytest.raises((TypeError, ValueError)):
        AuthorizedScope.from_authorized(user, stems, **kwargs)


def test_scope_json_rejects_a_null_or_forged_generation():
    base = {"user_id": None, "source_stems": ["pub_a"], "all_sources": False,
            "auth_protected": False, "cache_scope": "public"}
    with pytest.raises(ValueError):
        AuthorizedScope.from_json({**base, "public_generation": None})
    with pytest.raises(ValueError):
        AuthorizedScope.from_json({**base, "all_sources": True, "source_stems": [], "public_generation": 4})
    with pytest.raises(ValueError):
        AuthorizedScope.from_json({**base, "generation": 4})


def test_factory_refuses_mixed_inputs():
    with pytest.raises(ValueError):
        qs.build_query_scope(user_id="A", raw_sources=[], resolved_sources=["pub_a"],
                             auth_protected=False, public_registry=True, public_generation=1)
    with pytest.raises(ValueError):
        qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=["pub_a"],
                             auth_protected=False, public_generation=1)


# ---- S3: the route ---------------------------------------------------------------------

@pytest.fixture
def route(client, monkeypatch):
    import app.main as be
    import app.domains.documents.public_registry as reg
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "1")
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: False)
    graph = _CaptureGraph()
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    monkeypatch.setattr(be, "_current_user_id", lambda: None)
    calls = []

    def use(snapshot):
        def read():
            calls.append(1)
            return snapshot
        monkeypatch.setattr(reg, "read_public_registry", read)

    use(TWO_PUBLIC)
    return be, graph, use, calls


def _ask(client, sources):
    return client.post("/query", json={"q": "nội dung chính?", "sources": sources, "use_memory_tree": False})


def _wait(graph, n=1):
    for _ in range(100):
        if len(graph.states) >= n:
            return graph.states[n - 1]
        time.sleep(0.02)
    raise AssertionError("graph was not invoked")


def _no_graph(graph):
    time.sleep(0.05)
    assert graph.states == []


def test_nothing_picked_means_the_public_documents_only(route, client):
    be, graph, use, calls = route
    assert _ask(client, []).status_code == 202
    st = _wait(graph)
    scope = AuthorizedScope.from_json(st["authorized_scope"])
    assert scope.source_stems == ("pub_a", "pub_b") and not scope.all_sources
    assert scope.public_generation == 7 and st["cache_scope"] == "public"
    assert sorted(st["selected_sources"]) == ["pub_a", "pub_b"]
    assert len(calls) == 1  # one snapshot resolves the picks and stamps the scope


def test_a_public_pick_is_kept(route, client):
    be, graph, use, calls = route
    assert _ask(client, ["pub_b"]).status_code == 202
    scope = AuthorizedScope.from_json(_wait(graph)["authorized_scope"])
    assert scope.source_stems == ("pub_b",) and scope.public_generation == 7


@pytest.mark.parametrize("sources", [["private_c"], ["pub_a", "private_c"], ["no-such-document"], [7]])
def test_a_non_public_or_unknown_pick_is_refused_before_retrieval(route, client, sources):
    be, graph, use, calls = route
    r = _ask(client, sources)
    assert r.status_code == 403 and r.get_json() == {"error": "forbidden_source"}
    _no_graph(graph)


def test_unreadable_registry_refuses_every_pick_and_lets_nothing_through(route, client):
    be, graph, use, calls = route
    use(DENIED)  # e.g. a database error, or the registry denying an ambiguous stem
    r = _ask(client, ["pub_a"])
    assert r.status_code == 403 and r.get_json() == {"error": "forbidden_source"}
    _no_graph(graph)
    assert _ask(client, []).status_code == 202
    st = _wait(graph)
    scope = AuthorizedScope.from_json(st["authorized_scope"])
    assert scope.source_stems == () and not scope.all_sources and scope.public_generation is None
    assert st["selected_sources"] == [SENTINEL]  # retrieval returns nothing, never the corpus


def test_empty_registry_at_generation_zero_allows_nothing(route, client):
    be, graph, use, calls = route
    use(EMPTY)
    assert _ask(client, ["pub_a"]).status_code == 403
    _no_graph(graph)
    assert _ask(client, []).status_code == 202
    st = _wait(graph)
    scope = AuthorizedScope.from_json(st["authorized_scope"])
    assert scope.source_stems == () and scope.public_generation == 0
    assert st["selected_sources"] == [SENTINEL]


def test_authenticated_users_are_unaffected(route, client, monkeypatch):
    be, graph, use, calls = route
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(be, "_current_user_id", lambda: "A")
    monkeypatch.setattr(be, "_load_source_registry",
                        lambda: {"a1": {"source_stem": "doc_a1", "user_id": "A"}})
    assert be._sec04_public_scope_enabled() is False
    assert _ask(client, []).status_code == 202
    scope = AuthorizedScope.from_json(_wait(graph)["authorized_scope"])
    assert scope.user_id == "A" and scope.source_stems == ("doc_a1",) and scope.public_generation is None
    assert calls == []


def test_flag_off_keeps_the_legacy_open_behaviour(route, client, monkeypatch):
    be, graph, use, calls = route
    monkeypatch.delenv("SEC04_ANONYMOUS_PUBLIC_SCOPE")
    monkeypatch.setattr(be, "_load_source_registry", lambda: {})
    assert _ask(client, []).status_code == 202
    scope = AuthorizedScope.from_json(_wait(graph)["authorized_scope"])
    assert qs.scope_is_corpus(scope) and scope.public_generation is None
    assert calls == []


@pytest.mark.parametrize("sources,ok", [
    (["pub_a"], True), (["pub_a", "pub_b"], True), ([], False), (["private_c"], False),
    (["pub_a", "private_c"], False),
])
def test_derived_artifacts_need_public_picks(route, sources, ok):
    be, graph, use, calls = route
    with be.app.test_request_context():
        assert (be._ensure_owned_sources(sources, None) is None) is ok


def test_derived_artifacts_refused_when_the_registry_is_unreadable(route):
    be, graph, use, calls = route
    use(DENIED)
    with be.app.test_request_context():
        assert be._ensure_owned_sources(["pub_a"], None) is not None
