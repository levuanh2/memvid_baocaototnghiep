"""SEC-04 (OD-R4-03) — contract checks for anonymous / auth-off authorization.

Design: docs/research/modular-rag/round4/SEC-04-PUBLIC-AUTHORIZATION-DESIGN.md.

Pure, in-process checks on `query_scope` and `AuthorizedScope`: no HTTP, no database,
no attack replay. The five target-contract checks were strict xfails on #325 until S2-S5
landed; with S5 they pass and are plain tests, so a regression fails the suite. The
guards pin protected (auth on) behavior that SEC-04 must not change.

Four fixtures changed with S4, because the anonymous principal's scope is no longer
built from client stems: with SEC04_ANONYMOUS_PUBLIC_SCOPE on the route builds it from
ONE S2 registry snapshot (`public_snapshot` / `public_selection`). The checks therefore
build it that way (an empty or unreadable registry is the S2 DENIED snapshot); the
missing-scope check is unchanged. The flag-off legacy scopes keep their pre-Round-3
meaning and are pinned separately below.
"""
from __future__ import annotations

import pytest

from app.domains.auth import query_scope as qs
from app.domains.documents.public_registry import DENIED, PublicDocument, PublicSnapshot
from shared.interfaces.rag import AuthorizedScope

PUBLIC_DOC = "public_handbook"
PRIVATE_DOC = "private_notes"

PUBLIC_ID = "00000000-0000-0000-0000-0000000000a1"


def _anonymous_scope(stems, *, picked):
    """An anonymous scope from already-resolved picked stems (legacy builder)."""
    return qs.build_query_scope(user_id=None, raw_sources=list(stems) if picked else [],
                                resolved_sources=list(stems), auth_protected=False)


def _registry_scope(snapshot):
    """The anonymous "nothing picked" scope as the route builds it with the S4 flag on:
    every public document of ONE registry snapshot (none when the registry is denied)."""
    selection = None if snapshot.generation is None else tuple(snapshot.documents)
    stems = [d.legacy_stem for d in (selection or ())] or (
        [] if selection is None else [qs.NO_OWNED_SOURCES_SENTINEL])
    return qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=stems,
                                auth_protected=False, public_snapshot=snapshot,
                                public_selection=selection)


# ---- target contract (strict xfails on #325, closed by S2-S5) --------------------------

def test_anonymous_nothing_picked_allows_only_listed_public_stems():
    scope = _registry_scope(PublicSnapshot(1, (PublicDocument(PUBLIC_ID, 1, PUBLIC_DOC),)))
    assert scope.allows(PUBLIC_DOC)
    assert not scope.allows(PRIVATE_DOC)


@pytest.mark.parametrize("snapshot", [DENIED, PublicSnapshot(0, ())])
def test_anonymous_scope_from_empty_registry_allows_nothing(snapshot):
    # A registry read error (DENIED) or an empty catalog is an empty grant, not the corpus.
    scope = _registry_scope(snapshot)
    assert not scope.allows(PRIVATE_DOC)
    assert qs.scope_is_empty(scope)


def test_missing_scope_fails_closed_without_auth():
    _, reason = qs.check_state_scope({"cache_scope": "public"}, auth_required=False)
    assert reason == qs.SCOPE_MISSING


def test_anonymous_selected_source_outside_scope_is_rejected():
    scope = _registry_scope(PublicSnapshot(1, (PublicDocument(PUBLIC_ID, 1, PUBLIC_DOC),)))
    state = {"authorized_scope": scope.to_dict(), "cache_scope": "public",
             "selected_sources": [PRIVATE_DOC]}
    _, reason = qs.check_state_scope(state, auth_required=False)
    assert reason == qs.SCOPE_SOURCE_OUTSIDE


def test_anonymous_out_of_scope_evidence_is_counted():
    scope = _registry_scope(PublicSnapshot(1, (PublicDocument(PUBLIC_ID, 1, PUBLIC_DOC),)))
    state = {"authorized_scope": scope.to_dict(), "cache_scope": "public"}
    assert qs.evidence_scope_violations(state, [PUBLIC_DOC, PRIVATE_DOC], auth_required=False) == 1


# ---- guards: protected behavior that must not change ---------------------------------

def test_guard_protected_all_sources_is_listed_owned_stems():
    scope = qs.build_query_scope(user_id="A", raw_sources=[], resolved_sources=["doc_a1"],
                                 auth_protected=True)
    assert scope.allows("doc_a1") and not scope.allows("doc_b1")


def test_guard_protected_missing_scope_fails_closed():
    _, reason = qs.check_state_scope({"cache_scope": "A"}, auth_required=True)
    assert reason == qs.SCOPE_MISSING


def test_guard_public_scope_rejected_when_auth_required():
    scope = _anonymous_scope([PUBLIC_DOC], picked=True)
    _, reason = qs.check_state_scope({"authorized_scope": scope.to_dict(), "cache_scope": "public"},
                                     auth_required=True)
    assert reason == qs.SCOPE_NOT_PROTECTED


def test_guard_protected_out_of_scope_evidence_is_counted():
    scope = qs.build_query_scope(user_id="A", raw_sources=["doc_a1"], resolved_sources=["doc_a1"],
                                 auth_protected=True)
    state = {"authorized_scope": scope.to_dict(), "cache_scope": "A"}
    assert qs.evidence_scope_violations(state, ["doc_a1", "doc_b1"], auth_required=True) == 1


def test_guard_user_id_public_cannot_share_the_anonymous_cache_scope():
    with pytest.raises(ValueError):
        AuthorizedScope.from_authorized("public", ["doc_a1"], all_sources=False, auth_protected=True)


def test_registry_scope_selection_outside_is_rejected_and_evidence_counted():
    scope = _registry_scope(PublicSnapshot(1, (PublicDocument(PUBLIC_ID, 1, PUBLIC_DOC),)))
    state = {"authorized_scope": scope.to_dict(), "cache_scope": "public",
             "selected_sources": [PRIVATE_DOC]}
    assert qs.check_state_scope(state, auth_required=False)[1] == qs.SCOPE_SOURCE_OUTSIDE
    state["selected_sources"] = []
    assert qs.check_state_scope(state, auth_required=False)[1] == qs.SCOPE_EXPANDED_TO_CORPUS
    state["selected_sources"] = [PUBLIC_DOC]
    assert qs.check_state_scope(state, auth_required=False)[1] is None
    assert qs.evidence_scope_violations(state, [PUBLIC_DOC, PRIVATE_DOC], auth_required=False) == 1


def test_legacy_unscoped_graph_keeps_old_behaviour_only_when_built_so():
    assert qs.check_state_scope({"cache_scope": "public"}, auth_required=False,
                                scope_required=False) == (None, None)
    assert qs.evidence_scope_violations({"cache_scope": "public"}, [PRIVATE_DOC],
                                        auth_required=False, scope_required=False) == 0
    assert qs.evidence_scope_violations({"cache_scope": "public"}, [PRIVATE_DOC],
                                        auth_required=False) == 1


@pytest.mark.parametrize("stems,picked", [([], False), ([PUBLIC_DOC], True)])
def test_legacy_auth_off_scopes_are_unchanged_when_flag_off(stems, picked):
    scope = _anonymous_scope(stems, picked=picked)
    state = {"authorized_scope": scope.to_dict(), "cache_scope": "public",
             "selected_sources": [PRIVATE_DOC] if picked else []}
    assert qs.check_state_scope(state, auth_required=False)[1] is None
    assert qs.evidence_scope_violations(state, [PRIVATE_DOC], auth_required=False) == 0


def test_production_graph_requires_a_scope(monkeypatch, tmp_path):
    """The production composition root builds the query graph with scope_required=True."""
    import app.graphs.query_graph as qg
    from app.wiring import build_graphs

    seen = {}

    def fake_build(**kwargs):
        seen.update(kwargs)
        return object()

    monkeypatch.setattr(qg, "build_query_graph", fake_build)
    stub = lambda *a, **k: None  # noqa: E731
    build_graphs(data_dir=tmp_path, index_meta_path=tmp_path / "meta.json",
                 update_source_status=stub, extract_text=stub, split_text=stub,
                 append_to_index=stub, build_memory_tree_for_sources=stub, jobs_update=None,
                 make_cache_key=stub, get_cached=stub, set_cached=stub,
                 check_sources_status=stub, get_source_status_by_stem=stub,
                 summarize_results=stub, query_with_memory_tree=stub, retriever=object(),
                 collect_mindmap_input=stub, mindmap_pipeline=None, persist_mindmap=stub)
    assert seen.get("scope_required") is True
