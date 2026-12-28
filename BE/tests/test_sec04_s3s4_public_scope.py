"""SEC-04 S3/S4: the anonymous principal's scope comes from the S2 public registry.

Off by default (SEC04_ANONYMOUS_PUBLIC_SCOPE). With it on and auth off, an anonymous
/query is resolved against ONE registry snapshot. The scope is bound to that snapshot's
stable (document_id, visibility_revision) pairs and generation through PublicRegistryScope;
legacy stems only address the retriever. A denied registry, a valid empty catalog at
generation 0 and the legacy anonymous scope are distinct on the wire; authenticated and
legacy wire shapes are unchanged. Malformed or non-public picks are 403 before the graph.
Derived artifacts stay unavailable to the new principal. Synthetic registry rows only; no
database, no flag in production.
"""
from __future__ import annotations

import time

import pytest

from app.domains.auth import query_scope as qs
from app.domains.documents.public_registry import DENIED, PublicDocument, PublicSnapshot
from shared.interfaces.rag import AuthorizedScope, PublicRegistryScope
from tests.test_mr_r3_authorized_scope import _CaptureGraph

SENTINEL = qs.NO_OWNED_SOURCES_SENTINEL
DOC_A = "00000000-0000-0000-0000-00000000000a"
DOC_B = "00000000-0000-0000-0000-00000000000b"
PUB_A = PublicDocument(DOC_A, 3, "pub_a")
PUB_B = PublicDocument(DOC_B, 1, "pub_b")
TWO_PUBLIC = PublicSnapshot(7, (PUB_A, PUB_B))
EMPTY = PublicSnapshot(0, ())
LEGACY_KEYS = {"user_id", "source_stems", "all_sources", "auth_protected", "cache_scope"}


def _scope(snapshot, selection, resolved=None):
    if resolved is None:
        resolved = [d.legacy_stem for d in (selection or ())] or [SENTINEL]
    return qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=resolved,
                                auth_protected=False, public_snapshot=snapshot,
                                public_selection=selection)


# ---- S4: the registry binding --------------------------------------------------------------

def test_registry_binding_keeps_pairs_and_generation():
    r = PublicRegistryScope.checked(7, [(DOC_A, 3, "pub_a"), (DOC_B, 1, "pub_b")])
    assert (r.generation, r.denied, r.stems) == (7, False, ("pub_a", "pub_b"))
    assert r.to_dict() == {"state": "snapshot", "generation": 7, "documents": [
        {"document_id": DOC_A, "visibility_revision": 3, "legacy_stem": "pub_a"},
        {"document_id": DOC_B, "visibility_revision": 1, "legacy_stem": "pub_b"}]}
    assert PublicRegistryScope.from_dict(r.to_dict()) == r
    d = PublicRegistryScope.checked(None)
    assert d.denied and d.documents == () and d.to_dict() == {"state": "denied"}
    z = PublicRegistryScope.checked(0)
    assert not z.denied and z.to_dict() == {"state": "snapshot", "generation": 0, "documents": []}


@pytest.mark.parametrize("generation,docs", [
    (0, [(DOC_A, 1, "pub_a")]),                       # generation 0 never has public members
    (None, [(DOC_A, 1, "pub_a")]),                    # denied has no members
    (-1, []), (True, []), ("3", []),
    (2, [(DOC_A.upper(), 1, "pub_a")]),               # not the canonical UUID text
    (2, [("not-a-uuid", 1, "pub_a")]),
    (2, [(DOC_A, -1, "pub_a")]), (2, [(DOC_A, True, "pub_a")]), (2, [(DOC_A, "1", "pub_a")]),
    (2, [(DOC_A, 1, "")]), (2, [(DOC_A, 1, "Pub A.mp4")]),
    (2, [(DOC_A, 1, "pub_a"), (DOC_A, 2, "pub_b")]),  # repeated id
    (2, [(DOC_A, 1, "pub_a"), (DOC_B, 2, "pub_a")]),  # repeated stem
    (2, [(DOC_B, 1, "pub_b"), (DOC_A, 2, "pub_a")]),  # unsorted
    (2, [(DOC_A, 1)]), (2, "pub_a"),
])
def test_registry_binding_rejects_malformed_input(generation, docs):
    with pytest.raises((TypeError, ValueError)):
        PublicRegistryScope.checked(generation, docs)


def test_registry_binding_is_built_only_through_checked():
    with pytest.raises(TypeError):
        PublicRegistryScope(1, ())


@pytest.mark.parametrize("kwargs", [
    dict(user_id="A", stems=["pub_a"], all_sources=False, auth_protected=True),
    dict(user_id=None, stems=["pub_a"], all_sources=True, auth_protected=False),
    dict(user_id=None, stems=["pub_a", "other"], all_sources=False, auth_protected=False),
    dict(user_id=None, stems=[], all_sources=False, auth_protected=False),
])
def test_scope_binding_only_on_an_enumerated_anonymous_scope_with_exact_stems(kwargs):
    reg = PublicRegistryScope.checked(7, [(DOC_A, 3, "pub_a")])
    stems = kwargs.pop("stems")
    user = kwargs.pop("user_id")
    with pytest.raises((TypeError, ValueError)):
        AuthorizedScope.from_authorized(user, stems, public_registry=reg, **kwargs)
    with pytest.raises(TypeError):
        AuthorizedScope.from_authorized(None, ["pub_a"], all_sources=False, auth_protected=False,
                                        public_registry={"state": "denied"})


def test_denied_empty_and_legacy_are_distinct_on_the_wire():
    denied = _scope(DENIED, None, resolved=[])
    empty = _scope(EMPTY, ())
    legacy = qs.build_query_scope(user_id=None, raw_sources=["x"], resolved_sources=[],
                                  auth_protected=False)
    assert denied.to_dict()["public_registry"] == {"state": "denied"}
    assert empty.to_dict()["public_registry"] == {"state": "snapshot", "generation": 0, "documents": []}
    assert set(legacy.to_dict()) == LEGACY_KEYS
    assert len({denied.to_json(), empty.to_json(), legacy.to_json()}) == 3
    for s in (denied, empty):
        assert AuthorizedScope.from_json(s.to_json()) == s
        assert s.source_stems == () and qs.scope_is_empty(s) and not s.allows("pub_a")


def test_authenticated_wire_shape_is_unchanged():
    s = AuthorizedScope.from_authorized("A", ["doc_a1"], all_sources=True, auth_protected=True)
    assert set(s.to_dict()) == LEGACY_KEYS and s.public_registry is None
    assert AuthorizedScope.from_json(s.to_json()) == s


@pytest.mark.parametrize("registry", [
    None, {"state": "denied", "generation": None}, {"state": "open"},
    {"state": "snapshot", "generation": 7},
    {"state": "snapshot", "generation": None, "documents": []},   # never reclassified as denied
    {"state": "snapshot", "generation": True, "documents": []},
    {"state": "denied", "documents": []},
    {"state": "snapshot", "generation": 7, "documents": [
        {"document_id": DOC_A, "visibility_revision": 3, "legacy_stem": "pub_a", "extra": 1}]},
    {"state": "snapshot", "generation": 7, "documents": [
        {"document_id": DOC_A, "visibility_revision": 4, "legacy_stem": "pub_a"}]} ,
])
def test_scope_json_rejects_a_null_or_forged_registry(registry):
    good = _scope(TWO_PUBLIC, (PUB_A,)).to_dict()
    forged = {**good, "public_registry": registry}
    if registry and registry.get("documents") and registry["documents"][0].get("visibility_revision") == 4:
        forged["source_stems"] = ["pub_b"]  # stems no longer those of the documents
    with pytest.raises((TypeError, ValueError)):
        AuthorizedScope.from_json(forged)
    with pytest.raises(ValueError):
        AuthorizedScope.from_json({**good, "public_generation": 7})


# ---- S4: the scope factory -------------------------------------------------------------

def test_factory_binds_the_selected_pairs_never_the_corpus():
    s = _scope(TWO_PUBLIC, (PUB_B, PUB_A))
    assert (s.user_id, s.source_stems, s.all_sources, s.auth_protected) == (None, ("pub_a", "pub_b"), False, False)
    assert s.public_registry.generation == 7
    assert s.public_registry.documents == ((DOC_A, 3, "pub_a"), (DOC_B, 1, "pub_b"))
    assert not qs.scope_is_corpus(s) and s.cache_scope == "public"
    assert s.allows("pub_a") and not s.allows("private_c")


@pytest.mark.parametrize("snapshot,selection,resolved", [
    (TWO_PUBLIC, (PublicDocument(DOC_A, 2, "pub_a"),), None),   # other revision
    (TWO_PUBLIC, (PublicDocument(DOC_A, 3, "pub_b"),), None),   # other stem
    (TWO_PUBLIC, ("pub_a",), ["pub_a"]),                        # a stem is not a document
    (TWO_PUBLIC, None, ["pub_a"]),
    (EMPTY, (PUB_A,), None),                                    # generation 0 + member
    (DENIED, (PUB_A,), None),
    (TWO_PUBLIC, (PUB_A,), ["pub_a", "pub_b"]),                 # retriever filter wider
    (TWO_PUBLIC, (PUB_A,), [SENTINEL]),
    (TWO_PUBLIC, (), ["pub_a"]),
    ("snapshot", (PUB_A,), None),
])
def test_factory_refuses_a_selection_outside_the_snapshot(snapshot, selection, resolved):
    with pytest.raises((TypeError, ValueError)):
        _scope(snapshot, selection, resolved)


def test_factory_refuses_mixed_principals():
    with pytest.raises(ValueError):
        qs.build_query_scope(user_id="A", raw_sources=[], resolved_sources=["pub_a"],
                             auth_protected=False, public_snapshot=TWO_PUBLIC, public_selection=(PUB_A,))
    with pytest.raises(ValueError):
        qs.build_query_scope(user_id="A", raw_sources=[], resolved_sources=["pub_a"],
                             auth_protected=True, public_snapshot=TWO_PUBLIC, public_selection=(PUB_A,))
    with pytest.raises(ValueError):
        qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=["pub_a"],
                             auth_protected=False, public_selection=(PUB_A,))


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


def _scope_of(graph):
    st = _wait(graph)
    return st, AuthorizedScope.from_json(st["authorized_scope"])


def test_nothing_picked_means_the_public_documents_only(route, client):
    be, graph, use, calls = route
    assert _ask(client, []).status_code == 202
    st, scope = _scope_of(graph)
    assert scope.source_stems == ("pub_a", "pub_b") and not scope.all_sources
    assert scope.public_registry.generation == 7
    assert scope.public_registry.documents == ((DOC_A, 3, "pub_a"), (DOC_B, 1, "pub_b"))
    assert st["cache_scope"] == "public" and sorted(st["selected_sources"]) == ["pub_a", "pub_b"]
    assert len(calls) == 1  # one snapshot resolves the picks and binds the scope


def test_a_null_sources_field_is_no_selection(route, client):
    """Pinned: an absent `sources` field and an explicit JSON null both mean "nothing
    picked" (every public document of the snapshot); any other non-list value is
    malformed and refused (see the malformed cases below)."""
    be, graph, use, calls = route
    assert _ask(client, None).status_code == 202
    assert _scope_of(graph)[1].source_stems == ("pub_a", "pub_b")


def test_a_public_pick_is_bound_to_its_pair(route, client):
    be, graph, use, calls = route
    assert _ask(client, ["pub_b", "pub_b"]).status_code == 202
    scope = _scope_of(graph)[1]
    assert scope.source_stems == ("pub_b",)
    assert scope.public_registry.documents == ((DOC_B, 1, "pub_b"),)


def test_a_public_document_id_is_the_stable_selector(route, client):
    be, graph, use, calls = route
    assert _ask(client, [DOC_B, "pub_b", DOC_B]).status_code == 202
    scope = _scope_of(graph)[1]
    assert scope.source_stems == ("pub_b",)
    assert scope.public_registry.documents == ((DOC_B, 1, "pub_b"),)


def test_a_legacy_stem_is_only_a_compatibility_locator(route, client):
    """Pinned boundary: a stem selects a document only when it names exactly one public
    document of this snapshot; UUID-shaped text is never read as a stem."""
    be, graph, use, calls = route
    assert _ask(client, ["pub_a"]).status_code == 202
    assert _scope_of(graph)[1].public_registry.documents == ((DOC_A, 3, "pub_a"),)


@pytest.mark.parametrize("sources", [
    ["private_c"], ["pub_a", "private_c"], ["no-such-document"], [7],
    [DOC_A.upper()], ["00000000-0000-0000-0000-0000000000ff"],      # not a public document_id
    ["{" + DOC_A + "}"], [DOC_A.replace("-", "")],                     # non-canonical UUID text
    [""], ["   "], [None], ["pub_a", ""], ["pub_a", None],      # malformed entries are refused,
    "pub_a", "", 0, False, {"pub_a": 1},                       # never dropped into "no selection"
])
def test_a_malformed_or_non_public_pick_is_refused_before_retrieval(route, client, sources):
    be, graph, use, calls = route
    r = _ask(client, sources)
    assert r.status_code == 403 and r.get_json() == {"error": "forbidden_source"}
    _no_graph(graph)


@pytest.mark.parametrize("sources", [["pub_a"], [], None])
def test_a_denied_registry_refuses_every_request(route, client, sources):
    be, graph, use, calls = route
    use(DENIED)  # e.g. a database error, or the registry denying an ambiguous stem
    r = _ask(client, sources)
    assert r.status_code == 403 and r.get_json() == {"error": "forbidden_source"}
    _no_graph(graph)


def test_empty_registry_at_generation_zero_is_a_valid_empty_scope(route, client):
    be, graph, use, calls = route
    use(EMPTY)
    assert _ask(client, ["pub_a"]).status_code == 403
    _no_graph(graph)
    assert _ask(client, []).status_code == 202
    st, scope = _scope_of(graph)
    assert scope.source_stems == () and scope.public_registry.to_dict() == {
        "state": "snapshot", "generation": 0, "documents": []}
    assert st["selected_sources"] == [SENTINEL]  # retrieval returns nothing, never the corpus


def test_authenticated_users_are_unaffected(route, client, monkeypatch):
    be, graph, use, calls = route
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(be, "_current_user_id", lambda: "A")
    monkeypatch.setattr(be, "_load_source_registry",
                        lambda: {"a1": {"source_stem": "doc_a1", "user_id": "A"}})
    # The V9.3 owner view is read from the database; pin it so the test needs none.
    monkeypatch.setattr(be, "_all_document_stem_owners", lambda *a, **k: {"doc_a1": {"A"}})
    assert be._sec04_public_scope_enabled() is False
    assert _ask(client, []).status_code == 202
    st, scope = _scope_of(graph)
    assert scope.user_id == "A" and scope.source_stems == ("doc_a1",) and scope.public_registry is None
    assert set(scope.to_dict()) == LEGACY_KEYS
    assert calls == []


def test_flag_off_keeps_the_legacy_open_behaviour(route, client, monkeypatch):
    be, graph, use, calls = route
    monkeypatch.delenv("SEC04_ANONYMOUS_PUBLIC_SCOPE")
    monkeypatch.setattr(be, "_load_source_registry", lambda: {})
    assert _ask(client, []).status_code == 202
    scope = _scope_of(graph)[1]
    assert qs.scope_is_corpus(scope) and scope.public_registry is None
    assert set(scope.to_dict()) == LEGACY_KEYS
    assert calls == []


@pytest.mark.parametrize("sources", [["pub_a"], ["pub_a", "pub_b"], [], ["private_c"]])
def test_derived_artifacts_stay_unavailable_to_the_new_principal(route, sources):
    be, graph, use, calls = route
    with be.app.test_request_context():
        err = be._ensure_owned_sources(sources, None)
    assert err is not None and err[1] == 403
    assert calls == []  # refused without reading the registry


def test_uuid_shaped_text_is_never_read_as_a_stem(route, client):
    be, graph, use, calls = route
    odd = "00000000-0000-0000-0000-0000000000cc"
    use(PublicSnapshot(4, (PublicDocument(DOC_A, 2, odd),)))
    r = _ask(client, [odd])
    assert r.status_code == 403 and r.get_json() == {"error": "forbidden_source"}
    _no_graph(graph)


def test_registry_wire_schema_is_exact():
    """Contract: exactly two states; each reserialises to itself."""
    for wire in ({"state": "denied"},
                 {"state": "snapshot", "generation": 0, "documents": []},
                 {"state": "snapshot", "generation": 7, "documents": [
                     {"document_id": DOC_A, "visibility_revision": 3, "legacy_stem": "pub_a"}]}):
        assert PublicRegistryScope.from_dict(wire).to_dict() == wire
    for bad in ({"state": "snapshot", "generation": None, "documents": []},
                {"state": "snapshot", "generation": False, "documents": []},
                {"state": "denied", "generation": None}):
        with pytest.raises(ValueError):
            PublicRegistryScope.from_dict(bad)


def test_new_principal_bypasses_legacy_pre_graph_cache_and_history(route, client, monkeypatch):
    from unittest.mock import Mock
    from app.domains.jobs import sessions_store
    be, graph, use, calls = route
    cached = Mock(return_value={"served": False, "lock": None})
    history = Mock(return_value=[{"role": "assistant", "content": "synthetic private marker"}])
    monkeypatch.setattr(be, "_single_flight_try", cached)
    monkeypatch.setattr(sessions_store, "get_history", history)
    assert _ask(client, ["pub_a"]).status_code == 202
    st, scope = _scope_of(graph)
    assert scope.public_registry is not None
    assert st["conversation_history"] == []
    cached.assert_not_called()
    history.assert_not_called()


def test_public_resume_is_denied_until_egress_lifecycle_exists(route):
    be, graph, use, calls = route
    assert be._query_resume_scope_error("invented", None) == qs.SCOPE_INVALID


@pytest.mark.parametrize("requested", [True, False, None])
def test_public_query_admission_disables_memory_tree(route, client, requested):
    data = {"q": "synthetic question", "sources": ["pub_a"]}
    if requested is not None:
        data["use_memory_tree"] = requested
    assert client.post("/query", json=data).status_code == 202
    st, scope = _scope_of(route[1])
    assert scope.public_registry is not None
    assert st["use_memory_tree"] is False


def test_flag_off_query_admission_does_not_change_memory_tree(route, client, monkeypatch):
    be, graph, _, _ = route
    monkeypatch.delenv("SEC04_ANONYMOUS_PUBLIC_SCOPE")
    monkeypatch.setattr(be, "_load_source_registry", lambda: {})
    assert client.post("/query", json={"q": "synthetic question", "sources": [],
                                       "use_memory_tree": True}).status_code == 202
    st, scope = _scope_of(graph)
    assert scope.public_registry is None
    assert st["use_memory_tree"] is True
