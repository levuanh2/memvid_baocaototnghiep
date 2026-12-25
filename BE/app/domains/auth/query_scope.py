"""Round 3 PR-R3-02 — one construction point for the query's AuthorizedScope.

The /query route resolves the caller's sources first (`_resolve_owned_query_sources`:
authentication, ownership, requested-vs-owned check). Only then does it call
`build_query_scope`, and the graph receives the result in `state["authorized_scope"]`.

Nothing in the graph builds a scope from `selected_sources`. The graph only checks that
what it is about to search stays inside the scope it was handed (`check_state_scope`),
and the resume route re-checks the scope against current ownership
(`recheck_scope_for_resume`). All three are pure functions: no Flask, no registry I/O.

Scope shapes (see docs/research/modular-rag/round3/AUTHORIZED-SCOPE-INTEGRATION.md):

| route input                         | auth on                                 | auth off                         |
|-------------------------------------|-----------------------------------------|----------------------------------|
| sources picked, all owned           | stems=picked, all_sources=False         | stems=picked, all_sources=False  |
| nothing picked, user owns stems     | stems=owned, all_sources=True           | stems=registry, all_sources=True |
| nothing picked, user owns nothing   | stems=(), all_sources=False (empty)     | stems=(), all_sources=True       |

An empty scope allows nothing; protected all_sources allows only the listed owned stems;
public all_sources (auth off) allows the corpus, as it did before Round 3.

SEC-04 S4: with the anonymous public scope on (SEC04_ANONYMOUS_PUBLIC_SCOPE, default off),
an auth-off query is enumerated from ONE S2 registry snapshot instead: the scope carries a
PublicRegistryScope (generation plus the selected (document_id, visibility_revision)
pairs), and its stems are exactly those documents' legacy stems. It never takes the
public all_sources (corpus) shape, so `allows()` is membership only. An unreadable
registry gives the explicit denied state; generation 0 gives a valid empty scope.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Optional, Sequence

from shared.interfaces.rag import AuthorizedScope, PublicRegistryScope
from shared.source_id import canonical_source_stem

# Same value as app.main._NO_OWNED_SOURCES: a stem that matches no chunk, so an enforced
# query with zero owned sources retrieves nothing instead of the global corpus.
NO_OWNED_SOURCES_SENTINEL = "\x00__no_owned_sources__"

# Stable reason codes. The graph and the resume route return these, never free text.
SCOPE_MISSING = "scope_missing"
SCOPE_INVALID = "scope_invalid"
SCOPE_NOT_PROTECTED = "scope_not_protected"
SCOPE_SOURCE_OUTSIDE = "scope_source_outside"
SCOPE_EXPANDED_TO_CORPUS = "scope_expanded_to_corpus"
SCOPE_USER_MISMATCH = "scope_user_mismatch"
SCOPE_REVOKED = "scope_revoked"
SCOPE_EVIDENCE_OUTSIDE = "scope_evidence_outside"


def _is_sentinel_list(sources: Sequence[Any]) -> bool:
    return list(sources) == [NO_OWNED_SOURCES_SENTINEL]


def build_query_scope(*, user_id: Optional[str], raw_sources: Sequence[Any] | None,
                      resolved_sources: Sequence[str], auth_protected: bool,
                      public_snapshot: Any = None,
                      public_selection: Optional[Sequence[Any]] = None) -> AuthorizedScope:
    """Build the scope from what the route has ALREADY verified.

    `resolved_sources` is the output of the route's ownership check, never the client
    list. `raw_sources` only tells "nothing picked" apart from "these picked"; its
    values are not used. Raises ValueError for inputs the route should never produce
    (auth on without a user, the sentinel mixed with real stems).
    """
    if type(auth_protected) is not bool:
        raise TypeError("auth_protected must be a bool")
    picked = [s for s in (raw_sources or []) if s]
    resolved = list(resolved_sources or [])
    if NO_OWNED_SOURCES_SENTINEL in resolved and not _is_sentinel_list(resolved):
        raise ValueError("no-owned sentinel mixed with real stems")
    if auth_protected:
        if public_snapshot is not None or public_selection is not None:
            raise ValueError("the public registry scope is never an authenticated scope")
        if not user_id:
            raise ValueError("protected query scope requires an authenticated user")
        if _is_sentinel_list(resolved):
            return AuthorizedScope.from_authorized(user_id, [], all_sources=False,
                                                   auth_protected=True)
        if not resolved:
            raise ValueError("protected scope resolved to no stems and no sentinel")
        return AuthorizedScope.from_authorized(user_id, resolved, all_sources=not picked,
                                               auth_protected=True)
    if public_snapshot is not None:
        scope = _public_registry_scope(user_id, public_snapshot, public_selection)
        # The retriever filter the route passes on must be exactly the scope's stems
        # (the sentinel for an empty selection; nothing, or the sentinel, when denied).
        got = sorted(s if s == NO_OWNED_SOURCES_SENTINEL else canonical_source_stem(s)
                     for s in resolved if isinstance(s, str))
        if len(got) != len(resolved):
            raise ValueError("resolved sources must be strings")
        allowed = ([[], [NO_OWNED_SOURCES_SENTINEL]] if scope.public_registry.denied
                   else [sorted(scope.source_stems) or [NO_OWNED_SOURCES_SENTINEL]])
        if got not in allowed:
            raise ValueError("resolved sources differ from the registry selection")
        return scope
    if public_selection is not None:
        raise ValueError("public_selection without a public registry snapshot")
    # Auth off: the cache scope stays "public", as the route already does. The client
    # list is not ownership-checked here, so keep the query running as before Round 3
    # for odd entries ("", null, names that canonicalize to nothing): they are dropped
    # from the scope object, which is informational for a public corpus.
    valid = [s for s in resolved if isinstance(s, str) and canonical_source_stem(s)]
    return AuthorizedScope.from_authorized(None, valid, all_sources=not picked,
                                           auth_protected=False)


def _public_registry_scope(user_id, snapshot, selection) -> AuthorizedScope:
    """SEC-04 S4. `selection` is what the route resolved from `snapshot`, the ONE registry
    read of this request: a tuple of its PublicDocument entries. Every selected document
    must be in the snapshot with the same revision and stem."""
    from app.domains.documents.public_registry import PublicDocument, PublicSnapshot

    if user_id is not None:
        raise ValueError("the anonymous public scope has no user")
    if not isinstance(snapshot, PublicSnapshot):
        raise TypeError("public_snapshot must be a PublicSnapshot")
    if snapshot.generation is None:
        if selection:
            raise ValueError("a denied registry snapshot has no selection")
        registry = PublicRegistryScope.checked(None)
    else:
        if isinstance(selection, (str, bytes)) or not isinstance(selection, (tuple, list)):
            raise TypeError("public_selection must be a tuple of PublicDocument")
        members = set(snapshot.documents)
        for doc in selection:
            if not isinstance(doc, PublicDocument) or doc not in members:
                raise ValueError("selected document is not in the registry snapshot")
        docs = sorted({(d.document_id, d.visibility_revision, d.legacy_stem) for d in selection})
        registry = PublicRegistryScope.checked(snapshot.generation, docs)
    return AuthorizedScope.from_authorized(None, list(registry.stems), all_sources=False,
                                           auth_protected=False, public_registry=registry)


def scope_is_empty(scope: AuthorizedScope) -> bool:
    return not scope.source_stems and not (scope.all_sources and not scope.auth_protected)


def scope_is_corpus(scope: AuthorizedScope) -> bool:
    """Public all_sources: the only shape that may search with no source filter."""
    return scope.all_sources and not scope.auth_protected


def _enforced(scope: AuthorizedScope, must: bool) -> bool:
    """SEC-04 S5: membership is enforced for protected scopes and for the S4 registry
    scope (`public_registry`), the anonymous principal of SEC-04. The legacy auth-off
    scopes (flag off: corpus or unchecked picks) keep their pre-Round-3 meaning until
    activation retires them, so S5 changes nothing while the flag is off."""
    return must or scope.public_registry is not None


def check_state_scope(state: Mapping[str, Any], *, auth_required: bool,
                      scope_required: bool = True
                      ) -> tuple[Optional[AuthorizedScope], Optional[str]]:
    """Graph-side check before any retrieval. Returns (scope, None) or (None, reason).

    `auth_required` is True when the deployment enforces auth, or when the route
    keyed the request to a user (`cache_scope` != "public"). Then a public scope fails
    closed. A missing scope fails closed (SEC-04 S5) unless the caller is a legacy graph
    built with `scope_required=False` (unit tests and pre-Round-3 callers only; the
    production graph in app/wiring.py requires it), which keeps (None, None) when auth
    is off. The S4 registry scope is enforced like a protected one: the selection must
    stay inside it. The legacy auth-off scopes keep their pre-Round-3 meaning.
    """
    raw = state.get("authorized_scope")
    cache_scope = state.get("cache_scope") or "public"
    must = auth_required or cache_scope != "public"
    if raw is None:
        return (None, SCOPE_MISSING) if (must or scope_required) else (None, None)
    try:
        scope = AuthorizedScope.from_json(raw)
    except (TypeError, ValueError):
        return None, SCOPE_INVALID
    if must and not scope.auth_protected:
        return None, SCOPE_NOT_PROTECTED
    if scope.cache_scope != cache_scope:
        # The answer cache would be keyed to one user while retrieval is scoped to another.
        return None, SCOPE_USER_MISMATCH
    if not _enforced(scope, must):
        # Auth off and a legacy public scope (flag off): the corpus is public, so there
        # is nothing to leak and the selection keeps its pre-Round-3 meaning (review
        # P2-1 on #299).
        return scope, None
    selected = [s for s in (state.get("selected_sources") or []) if s]
    if _is_sentinel_list(selected):
        return (scope, None) if scope_is_empty(scope) else (None, SCOPE_INVALID)
    if not selected:
        # An empty filter means "whole corpus" to every retriever in this codebase.
        return (scope, None) if scope_is_corpus(scope) else (None, SCOPE_EXPANDED_TO_CORPUS)
    if any(not isinstance(s, str) or not scope.allows(s) for s in selected):
        return None, SCOPE_SOURCE_OUTSIDE
    return scope, None


def _stem_base(stem: str) -> str:
    # Same timestamp-suffix alias as `hybrid._stem_base`: the production retriever treats
    # "<stem>_YYYYMMDD_HHMMSS" as visible for "<stem>", so the check below must too, or a
    # correct retriever's chunk would be flagged.
    return re.sub(r"_\d{8}_\d{6}$", "", stem or "")


def evidence_scope_violations(state: Mapping[str, Any], stems: Iterable[Any], *,
                              auth_required: bool, scope_required: bool = True) -> int:
    """EVIDENCE-CONSUMER-01: how many retrieved stems fall outside the route's scope.

    Applies whenever `check_state_scope` enforces a scope (auth on, or a non-public
    cache scope), independently of RAG_EVIDENCE_SET / RAG_EVIDENCE_GATE. Returns 0 when
    nothing is enforced (auth off and a public scope: the corpus is public), so the
    legacy behaviour there is unchanged. A stem passes when `AuthorizedScope.allows`
    accepts it or when it is the production retriever's timestamp alias of an allowed
    stem, so every chunk a scope-respecting retriever returns passes. A scope that no
    longer parses counts every stem as outside (fail closed).

    SEC-04 S5: also applies to the S4 registry scope; a missing scope counts every stem
    unless the legacy graph was built with `scope_required=False`."""
    stems = list(stems or [])
    if not stems:
        return 0
    raw = state.get("authorized_scope")
    must = auth_required or (state.get("cache_scope") or "public") != "public"
    if raw is None:
        return len(stems) if (must or scope_required) else 0
    try:
        scope = AuthorizedScope.from_json(raw)
    except (TypeError, ValueError):
        return len(stems)
    if not _enforced(scope, must):
        return 0
    bases = {_stem_base(s) for s in scope.source_stems}
    bad = 0
    for stem in stems:
        if not isinstance(stem, str) or not stem.strip():
            bad += 1
            continue
        if scope.allows(stem):
            continue
        canonical = canonical_source_stem(stem)
        if not scope_is_corpus(scope) and canonical and _stem_base(canonical) in bases:
            continue
        bad += 1
    return bad


def memory_candidate_stems(cand: Any) -> list:
    """Every source stem a Memory Tree candidate would put into the prompt: its nodes'
    summaries and its evidence chunks."""
    if not isinstance(cand, Mapping):
        return []
    stems = [n.get("source_stem") for n in (cand.get("top_nodes") or []) if isinstance(n, Mapping)]
    stems += [c.get("source_stem") for c in (cand.get("evidence_chunks") or [])
              if isinstance(c, Mapping)]
    return stems


def recheck_scope_for_resume(scope_raw: Any, *, user_id: Optional[str],
                             owned: Iterable[str], evidence_stems: Iterable[Any],
                             auth_protected: bool,
                             runtime_path: Optional[str] = None) -> Optional[str]:
    """Policy for HITL resume: the checkpoint's scope must still be the caller's.

    Fail closed when auth is on and:
      - the checkpoint's scope belongs to another user or is not protected;
      - any scoped stem, or any evidence stem in the paused state, is no longer owned
        (deleted, soft-deleted, or ownership changed since the question was asked).
    Auth off: only a malformed scope fails. Returns a reason code or None.
    """
    owned_set = {canonical_source_stem(s) for s in owned if isinstance(s, str)}
    if scope_raw is None:
        # Checkpoint written before Round 3 (no scope in state). Keep it resumable, but
        # never weaker than the invariant that matters: every evidence stem is still
        # owned. A legacy pause with no evidence carries nothing to leak.
        if not auth_protected:
            return None
        for stem in evidence_stems or []:
            if not isinstance(stem, str) or canonical_source_stem(stem) not in owned_set:
                return SCOPE_REVOKED
        return None
    try:
        scope = AuthorizedScope.from_json(scope_raw)
    except (TypeError, ValueError):
        return SCOPE_INVALID
    if not auth_protected:
        return None
    if not scope.auth_protected or scope.user_id != user_id:
        return SCOPE_USER_MISMATCH
    # Explicit picks must all still be owned. For a "nothing picked" scope (all owned
    # stems at question time) only the evidence matters: deleting an unrelated source of
    # one's own must not block the review forever (review P2-3 on #299). A Memory Tree
    # answer is the exception: its prompt also used node summaries that the evidence
    # lists do not name, so it keeps the full check (delta review P2-A on #299).
    strict = (not scope.all_sources) or runtime_path == "memory_tree"
    if strict and any(stem not in owned_set for stem in scope.source_stems):
        return SCOPE_REVOKED
    for stem in evidence_stems or []:
        if not isinstance(stem, str) or canonical_source_stem(stem) not in owned_set:
            return SCOPE_REVOKED
    return None
