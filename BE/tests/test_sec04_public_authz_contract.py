"""SEC-04 (OD-R4-03) — contract checks for anonymous / auth-off authorization.

Design: docs/research/modular-rag/round4/SEC-04-PUBLIC-AUTHORIZATION-DESIGN.md.

Pure, in-process checks on `query_scope` and `AuthorizedScope`: no HTTP, no database,
no attack replay. The strict xfails state the target contract for each open-mode gap;
they fail on the current code and must pass once steps S2-S5 land. Because they are
strict, a gap that closes without updating this file fails the suite. The guards pin
protected (auth on) behavior that SEC-04 must not change.
"""
from __future__ import annotations

import pytest

from app.domains.auth import query_scope as qs
from shared.interfaces.rag import AuthorizedScope

PUBLIC_DOC = "public_handbook"
PRIVATE_DOC = "private_notes"

GAP = pytest.mark.xfail(strict=True, reason="SEC-04 open: auth-off scope is not an authorization grant yet")


def _anonymous_scope(stems, *, picked):
    """The anonymous scope as the route builds it today, from already-resolved stems."""
    return qs.build_query_scope(user_id=None, raw_sources=list(stems) if picked else [],
                                resolved_sources=list(stems), auth_protected=False)


# ---- target contract (strict xfail until S2-S5) -------------------------------------

@GAP
def test_anonymous_nothing_picked_allows_only_listed_public_stems():
    scope = _anonymous_scope([PUBLIC_DOC], picked=False)
    assert scope.allows(PUBLIC_DOC)
    assert not scope.allows(PRIVATE_DOC)


@GAP
def test_anonymous_scope_from_empty_registry_allows_nothing():
    # A registry read error resolves to no stems; that must be an empty grant, not the corpus.
    scope = _anonymous_scope([], picked=False)
    assert not scope.allows(PRIVATE_DOC)
    assert qs.scope_is_empty(scope)


@GAP
def test_missing_scope_fails_closed_without_auth():
    _, reason = qs.check_state_scope({"cache_scope": "public"}, auth_required=False)
    assert reason == qs.SCOPE_MISSING


@GAP
def test_anonymous_selected_source_outside_scope_is_rejected():
    scope = _anonymous_scope([PUBLIC_DOC], picked=True)
    state = {"authorized_scope": scope.to_dict(), "cache_scope": "public",
             "selected_sources": [PRIVATE_DOC]}
    _, reason = qs.check_state_scope(state, auth_required=False)
    assert reason == qs.SCOPE_SOURCE_OUTSIDE


@GAP
def test_anonymous_out_of_scope_evidence_is_counted():
    scope = _anonymous_scope([PUBLIC_DOC], picked=True)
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
