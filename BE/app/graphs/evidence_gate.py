"""Round 3 PR-R3-06 — Evidence Safety Gate (deterministic provenance and structure check).

What it checks: that every piece of evidence and every citation an answer would show
comes from an evidence item the retriever returned inside the route-built
AuthorizedScope, with chunk id, source stem and text present. What it does NOT check:
whether the answer is true, whether the evidence supports the answer, or whether the
model read the evidence correctly. It is not semantic verification, it calls no model
and no network, and it never creates a citation: the only citations it can allow are
evidence items it was given.

Statuses (exactly five), in precedence order, highest first:

    INVALID_SCOPE > STALE_EVIDENCE > INSUFFICIENT_EVIDENCE > UNVERIFIED > VERIFIED_PROVENANCE

Every rule that fires adds a reason code; the status is the highest-precedence status
among the rules that fired, and VERIFIED_PROVENANCE only when none fired. Reasons are
fixed codes from REASON_CODES, never document text, question text or stems. An
exception inside the gate returns INVALID_SCOPE (reason gate_error): the gate could not
show that what would be displayed is inside the scope, and INVALID_SCOPE is the one
status that withholds everything and that nothing else can outrank.

An empty in-scope evidence set is INSUFFICIENT_EVIDENCE for a retrieval answer. A Memory
Tree summary answer or a cached answer with no chunk evidence in this request is
UNVERIFIED instead (an answer exists, its provenance cannot be shown).

Wiring (RAG_EVIDENCE_GATE=1, default off; nothing in production config sets it):
RetrieveFAISS / RetrieveMemory record ``index_version_at_retrieval`` (llm_cache
data_version: index mtime + cache epoch), Finalize records
``state["evidence_gate"] = {"status", "reasons"}`` and the /query result shows evidence
only when the status is VERIFIED_PROVENANCE (see apply_to_payload). With the flag off
nothing here runs.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional, Sequence

from shared.interfaces.rag import AuthorizedScope, EvidenceItem, EvidenceSet
from shared.source_id import canonical_source_stem

_log = logging.getLogger(__name__)

VERIFIED_PROVENANCE = "VERIFIED_PROVENANCE"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
INVALID_SCOPE = "INVALID_SCOPE"
STALE_EVIDENCE = "STALE_EVIDENCE"
UNVERIFIED = "UNVERIFIED"

# Highest first. The status of a result is the first entry whose rule fired.
PRECEDENCE: tuple[str, ...] = (INVALID_SCOPE, STALE_EVIDENCE, INSUFFICIENT_EVIDENCE,
                               UNVERIFIED, VERIFIED_PROVENANCE)
STATUSES = frozenset(PRECEDENCE)

MEMORY_TREE_LABEL = "Trả lời dựa trên bản tóm tắt tài liệu"

# Answer kinds. Anything else is treated as unknown (UNVERIFIED).
KIND_RETRIEVAL = "retrieval"
KIND_MEMORY_TREE = "memory_tree"
KIND_CACHE = "cache"
KIND_FALLBACK = "fallback"
KIND_NO_RETRIEVAL = "no_retrieval"
_KNOWN_KINDS = frozenset({KIND_RETRIEVAL, KIND_MEMORY_TREE, KIND_CACHE, KIND_FALLBACK,
                          KIND_NO_RETRIEVAL})
# Kinds whose evidence was not produced by this request, so provenance depends on the
# index not having changed since. Unknown versions then cannot be accepted.
_VERSION_DEPENDENT_KINDS = frozenset({KIND_CACHE})

# reason code -> status it forces. Order of this mapping is the order reasons are listed.
_REASON_STATUS: dict[str, str] = {
    # scope (fail closed)
    "scope_missing": INVALID_SCOPE,
    "scope_invalid": INVALID_SCOPE,
    "scope_public_with_auth": INVALID_SCOPE,
    "scope_user_mismatch": INVALID_SCOPE,
    "evidence_scope_mismatch": INVALID_SCOPE,
    "evidence_outside_scope": INVALID_SCOPE,
    "evidence_unscoped": INVALID_SCOPE,
    "cited_source_outside_scope": INVALID_SCOPE,
    "gate_error": INVALID_SCOPE,
    # freshness
    "index_version_mismatch": STALE_EVIDENCE,
    # sufficiency
    "no_evidence": INSUFFICIENT_EVIDENCE,
    # provenance / structure
    "evidence_malformed": UNVERIFIED,
    "evidence_incomplete": UNVERIFIED,
    "evidence_misaligned": UNVERIFIED,
    "evidence_missing_ids": UNVERIFIED,
    "evidence_projection_failed": UNVERIFIED,
    "evidence_degraded": UNVERIFIED,
    "crag_fallback": UNVERIFIED,
    "generation_fallback": UNVERIFIED,
    "cited_id_unknown": UNVERIFIED,
    "citation_stem_mismatch": UNVERIFIED,
    "source_not_in_evidence": UNVERIFIED,
    "memory_summary_without_chunks": UNVERIFIED,
    "cached_without_evidence": UNVERIFIED,
    "citation_unparsed": UNVERIFIED,
    "answer_kind_unknown": UNVERIFIED,
    "index_version_required": UNVERIFIED,
    # informational: recorded, forces nothing
    "index_version_unknown": VERIFIED_PROVENANCE,
    "memory_tree_answer": VERIFIED_PROVENANCE,
}
REASON_CODES = frozenset(_REASON_STATUS)
_REASON_ORDER = {code: i for i, code in enumerate(_REASON_STATUS)}

# Keys of the /query payload that show evidence or citations to the user.
EVIDENCE_PAYLOAD_KEYS = ("chunks", "sources", "evidence", "evidence_chunk_ids", "memory_nodes")

# A citation the answer text itself contains. The chunk tag is "[Nguồn: Doc A, đoạn 12]"
# and the generation prompt asks for "(Nguồn: Doc A, đoạn 12)": both shapes are read.
# The stem may contain commas; it may not contain a closing bracket or a newline.
_ANSWER_CITE_RE = re.compile(
    r"[\[(]\s*Nguồn\s*:\s*([^\]\)\n]+?)\s*,\s*đoạn\s*(\d+)\s*[\])]", re.IGNORECASE)
# Any citation-looking mention. One that _ANSWER_CITE_RE cannot read cannot be checked.
_ANSWER_CITE_MENTION_RE = re.compile(r"[\[(]\s*Nguồn\s*:", re.IGNORECASE)
_CHUNK_TAG_RE = re.compile(r"^\s*\[\s*Nguồn\s*:\s*(.+?)\s*,\s*đoạn\s*(\d+)\s*\]\s*", re.IGNORECASE)


# Marker for an answer-text citation that could not be read (see citations_from_payload).
UNPARSED_CITATION = "\x00unparsed_citation"


def enabled() -> bool:
    return (os.getenv("RAG_EVIDENCE_GATE", "0") or "").strip() == "1"


@dataclass(frozen=True, slots=True)
class GateResult:
    status: str
    reasons: tuple[str, ...]
    # (canonical stem, chunk id) of every evidence item the result allows to be shown.
    # Empty unless status is VERIFIED_PROVENANCE.
    allowed_citations: tuple[tuple[str, str], ...]

    def to_state(self) -> dict[str, Any]:
        """Codes only: no text, no stems, no ids (safe for checkpoints and traces)."""
        return {"status": self.status,
                "reasons": [r for r in self.reasons if r in REASON_CODES]}

    def allows(self, stem: Any, chunk_id: Any) -> bool:
        if self.status != VERIFIED_PROVENANCE:
            return False
        if stem is None or (isinstance(stem, str) and not stem.strip()):
            # No source named: the entry is shown under the allowed item's id alone.
            return any(_same_id(chunk_id, cid) for _, cid in self.allowed_citations)
        canonical = canonical_source_stem(stem) if isinstance(stem, str) else ""
        return bool(canonical) and any(canonical == s and _same_id(chunk_id, cid)
                                       for s, cid in self.allowed_citations)

    def allows_source(self, stem: Any) -> bool:
        if self.status != VERIFIED_PROVENANCE or not isinstance(stem, str):
            return False
        canonical = canonical_source_stem(stem)
        return bool(canonical) and any(canonical == s for s, _ in self.allowed_citations)


def _fail_closed() -> GateResult:
    return GateResult(INVALID_SCOPE, ("gate_error",), ())


def _status_for(reasons: Iterable[str]) -> str:
    fired = {_REASON_STATUS.get(r, INVALID_SCOPE) for r in reasons}
    for status in PRECEDENCE:
        if status in fired and status != VERIFIED_PROVENANCE:
            return status
    return VERIFIED_PROVENANCE


def stricter(a: GateResult, b: Optional[Mapping[str, Any]]) -> GateResult:
    """Combine a fresh result with a recorded {status, reasons}: the stricter one wins.

    A recorded status that is not one of the five is corrupt state: fail closed.
    """
    if b is None:
        return a
    if not isinstance(b, Mapping):
        return _fail_closed()
    status = b.get("status")
    if status not in STATUSES:
        return _fail_closed()
    if PRECEDENCE.index(status) < PRECEDENCE.index(a.status):
        reasons = [r for r in (b.get("reasons") or []) if r in REASON_CODES]
        return GateResult(status, _ordered(reasons), ())
    return a


def _ordered(reasons: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(set(reasons), key=lambda r: _REASON_ORDER.get(r, len(_REASON_ORDER))))


def _same_id(cited: Any, chunk_id: str) -> bool:
    """A cited id matches an item id directly, or the legacy FAISS form ``legacy:<int>``."""
    if isinstance(cited, bool) or cited is None:
        return False
    text = str(cited).strip()
    if not text:
        return False
    return text == chunk_id or (chunk_id.startswith("legacy:") and chunk_id[len("legacy:"):] == text) \
        or (text.startswith("legacy:") and text[len("legacy:"):] == chunk_id)


def _coerce_scope(scope: Any) -> tuple[Optional[AuthorizedScope], Optional[str]]:
    if scope is None:
        return None, "scope_missing"
    if type(scope) is AuthorizedScope:
        # Revalidate anyway: object.__setattr__ can bypass the frozen guard.
        scope = scope.to_dict()
    try:
        return AuthorizedScope.from_json(scope), None
    except (TypeError, ValueError):
        return None, "scope_invalid"


@dataclass(frozen=True, slots=True)
class _Item:
    chunk_id: str
    stem: str
    text_present: bool
    legacy_id: Optional[int]


def _coerce_items(evidence_set: Any, scope: Optional[AuthorizedScope],
                  reasons: list[str]) -> list[_Item]:
    """Read evidence items one by one; every item is scope-checked here, not trusted."""
    if evidence_set is None:
        return []
    if isinstance(evidence_set, EvidenceSet):
        raw_scope: Any = evidence_set.scope.to_dict()
        raw_items: Any = [x.to_dict() for x in evidence_set.items]
    elif isinstance(evidence_set, Mapping):
        raw_scope = evidence_set.get("scope")
        raw_items = evidence_set.get("items")
    else:
        reasons.append("evidence_malformed")
        return []
    if raw_scope is not None and scope is not None:
        try:
            if AuthorizedScope.from_json(raw_scope).to_dict() != scope.to_dict():
                reasons.append("evidence_scope_mismatch")
        except (TypeError, ValueError):
            reasons.append("evidence_scope_mismatch")
    if not isinstance(raw_items, (list, tuple)):
        reasons.append("evidence_malformed")
        return []
    items: list[_Item] = []
    seen: set[str] = set()
    for raw in raw_items:
        if isinstance(raw, EvidenceItem):
            raw = raw.to_dict()
        stem = raw.get("source_stem") if isinstance(raw, Mapping) else None
        canonical = canonical_source_stem(stem) if isinstance(stem, str) else ""
        if not canonical:
            # Without a readable stem the item cannot be shown to be in scope.
            reasons.append("evidence_unscoped")
            continue
        if scope is not None and not scope.allows(canonical):
            reasons.append("evidence_outside_scope")
            continue
        chunk_id = raw.get("chunk_id")
        text = raw.get("text")
        if not isinstance(chunk_id, str) or not chunk_id.strip():
            reasons.append("evidence_incomplete")
            continue
        if chunk_id in seen:
            reasons.append("evidence_malformed")
            continue
        seen.add(chunk_id)
        try:
            EvidenceItem(chunk_id, canonical, text if isinstance(text, str) else "",
                         raw.get("retrieval_score"), raw.get("rerank_score"),
                         raw.get("legacy_embedding_id"), int(raw.get("rank") or 0))
        except (TypeError, ValueError):
            reasons.append("evidence_malformed")
        present = isinstance(text, str) and bool(_CHUNK_TAG_RE.sub("", text, count=1).strip())
        if not present:
            reasons.append("evidence_incomplete")
        legacy = raw.get("legacy_embedding_id")
        items.append(_Item(chunk_id.strip(), canonical, present,
                           legacy if type(legacy) is int else None))
    return items


def _split_citation(cited: Any) -> tuple[Optional[str], Any]:
    """(stem or None, id). An empty stem names no source, so only the id is checked."""
    if isinstance(cited, (tuple, list)) and len(cited) == 2:
        stem, cid = cited
        if stem is None or (isinstance(stem, str) and not stem.strip()):
            return None, cid
        return (stem if isinstance(stem, str) else ""), cid
    return None, cited


def evaluate(scope: Any, evidence_set: Any, answer_sources: Sequence[Any] = (),
             cited_ids: Sequence[Any] = (), answer_kind: str = KIND_RETRIEVAL,
             index_versions: Optional[Mapping[str, Any]] = None, auth_enabled: bool = True,
             *, basis_sources: Sequence[Any] = (), degraded: Sequence[str] = (),
             expected_cache_scope: Optional[str] = None) -> GateResult:
    """Pure and deterministic: same input, same output; no I/O, no model, no clock.

    scope           AuthorizedScope or its dict/JSON form (revalidated through the factory).
    evidence_set    EvidenceSet, its to_dict() form, or None.
    answer_sources  stems the answer shows as its sources; each must be an evidence stem.
    cited_ids       citations the answer shows: an id, or a (stem, id) pair.
    basis_sources   stems that shaped the answer without being chunk evidence (Memory Tree
                    node summaries): checked against the scope only.
    index_versions  {"at_retrieval": v1, "live": v2}; None or a missing side = unknown.
    degraded        reason codes the caller observed (projection failed, fallbacks).

    Any exception inside returns INVALID_SCOPE with reason gate_error (fail closed).
    """
    try:
        return _evaluate(scope, evidence_set, answer_sources, cited_ids, answer_kind,
                         index_versions, auth_enabled, basis_sources, degraded,
                         expected_cache_scope)
    except Exception as exc:  # noqa: BLE001 - the gate must never fail open
        _log.warning("evidence_gate_error exception=%s", type(exc).__name__)
        return _fail_closed()


def _evaluate(scope, evidence_set, answer_sources, cited_ids, answer_kind, index_versions,
              auth_enabled, basis_sources, degraded, expected_cache_scope) -> GateResult:
    if type(auth_enabled) is not bool:
        raise TypeError("auth_enabled must be a bool")
    reasons: list[str] = []
    sc, scope_err = _coerce_scope(scope)
    if scope_err:
        reasons.append(scope_err)
    elif auth_enabled and not sc.auth_protected:
        reasons.append("scope_public_with_auth")
    elif expected_cache_scope is not None and sc.cache_scope != expected_cache_scope:
        reasons.append("scope_user_mismatch")

    items = _coerce_items(evidence_set, sc, reasons)
    if not items:
        # An empty in-scope set means nothing was retrieved for this question, except for
        # answers whose basis is not chunk evidence by design: a Memory Tree summary
        # answer and a cached answer have an answer but no evidence from this request,
        # which the owner rules list as UNVERIFIED, not INSUFFICIENT_EVIDENCE.
        if answer_kind == KIND_MEMORY_TREE:
            reasons.append("memory_summary_without_chunks")
        elif answer_kind == KIND_CACHE:
            reasons.append("cached_without_evidence")
        else:
            reasons.append("no_evidence")

    for code in degraded or ():
        reasons.append(code if code in REASON_CODES else "evidence_degraded")

    if answer_kind not in _KNOWN_KINDS:
        reasons.append("answer_kind_unknown")
    elif answer_kind in (KIND_FALLBACK, KIND_NO_RETRIEVAL):
        reasons.append("evidence_degraded")
    if answer_kind == KIND_MEMORY_TREE:
        reasons.append("memory_tree_answer")

    item_stems = {i.stem for i in items}

    def _scope_check(stem: Any) -> Optional[str]:
        canonical = canonical_source_stem(stem) if isinstance(stem, str) else ""
        if not canonical:
            reasons.append("evidence_unscoped")
            return None
        if sc is not None and not sc.allows(canonical):
            reasons.append("cited_source_outside_scope")
            return None
        return canonical

    for stem in basis_sources or ():
        _scope_check(stem)
    for stem in answer_sources or ():
        canonical = _scope_check(stem)
        if canonical is not None and canonical not in item_stems:
            reasons.append("source_not_in_evidence")

    cited_any = False
    for cited in cited_ids or ():
        if cited == UNPARSED_CITATION:
            reasons.append("citation_unparsed")
            continue
        stem, cid = _split_citation(cited)
        canonical = None
        if stem is not None:
            canonical = _scope_check(stem)
            if canonical is None:
                continue
        matches = [i for i in items if _same_id(cid, i.chunk_id)
                   or (i.legacy_id is not None and _same_id(cid, str(i.legacy_id)))]
        if not matches:
            reasons.append("cited_id_unknown")
            continue
        cited_any = True
        if canonical is not None and all(m.stem != canonical for m in matches):
            reasons.append("citation_stem_mismatch")
    if answer_kind == KIND_MEMORY_TREE and not cited_any:
        reasons.append("memory_summary_without_chunks")

    at = live = None
    if isinstance(index_versions, Mapping):
        at, live = index_versions.get("at_retrieval"), index_versions.get("live")
    if at is not None and live is not None:
        if str(at) != str(live):
            reasons.append("index_version_mismatch")
    else:
        reasons.append("index_version_unknown")
        if answer_kind in _VERSION_DEPENDENT_KINDS:
            reasons.append("index_version_required")

    ordered = _ordered(reasons)
    status = _status_for(ordered)
    allowed = tuple((i.stem, i.chunk_id) for i in items) if status == VERIFIED_PROVENANCE else ()
    return GateResult(status, ordered, allowed)


# ---- adapters from the query graph's state and the /query payload ------------------------

def answer_kind_for(state: Mapping[str, Any]) -> str:
    path = state.get("runtime_path")
    if state.get("crag_fallback") or state.get("gen_fallback"):
        return KIND_FALLBACK
    if path == KIND_MEMORY_TREE:
        return KIND_MEMORY_TREE
    if path == "cache":
        return KIND_CACHE
    if path in ("retrieval_empty", "empty_scope", "invalid_scope"):
        return KIND_NO_RETRIEVAL
    if path in (None, "", "full_retrieval", "retrieval"):
        return KIND_RETRIEVAL
    return str(path)


def is_memory_tree_answer(state: Mapping[str, Any], payload: Mapping[str, Any]) -> bool:
    """Memory Tree answers, including a Memory Tree answer served from the answer cache."""
    if state.get("runtime_path") == KIND_MEMORY_TREE:
        return True
    if state.get("runtime_path") == "cache":
        prov = state.get("evaluation_provenance")
        if isinstance(prov, Mapping) and prov.get("path") == KIND_MEMORY_TREE:
            return True
        return isinstance(payload, Mapping) and "memory_nodes" in payload
    return False


def evidence_from_state(state: Mapping[str, Any]) -> tuple[Optional[dict], list[str]]:
    """Build a to_dict()-shaped evidence set from the graph's final parallel lists.

    The legacy lists are what the model saw and what /query displays, so they are the
    evidence the gate checks. Items are not validated here (evaluate does it item by
    item), so a scope violation surfaces as INVALID_SCOPE rather than as an exception.
    """
    degraded: list[str] = []
    if "evidence_set" in state and state.get("evidence_set") is None:
        degraded.append("evidence_projection_failed")
    chunks = state.get("retrieved_chunks")
    if not isinstance(chunks, list) or not chunks:
        return None, degraded
    ids = state.get("retrieved_chunk_ids")
    stems = state.get("retrieved_stems")
    if not isinstance(ids, list) or not ids:
        degraded.append("evidence_missing_ids")
        return None, degraded
    if not isinstance(stems, list) or len(ids) != len(chunks) or len(stems) != len(chunks):
        degraded.append("evidence_misaligned")
        return None, degraded
    items = []
    for rank, (text, identifier, stem) in enumerate(zip(chunks, ids, stems), 1):
        legacy = identifier if type(identifier) is int and identifier >= 0 else None
        if legacy is not None:
            chunk_id: Any = f"legacy:{legacy}"
        elif isinstance(identifier, str):
            chunk_id = identifier
        else:
            chunk_id = None
        items.append({"chunk_id": chunk_id, "source_stem": stem, "text": text,
                      "retrieval_score": None, "rerank_score": None,
                      "legacy_embedding_id": legacy, "rank": rank})
    return {"scope": None, "items": items, "stage": "legacy",
            "rerank_status": state.get("rerank_status")}, degraded


def citations_from_payload(state: Mapping[str, Any], payload: Mapping[str, Any]
                           ) -> tuple[list[Any], list[Any], list[Any]]:
    """(answer_sources, cited_ids, basis_sources) that the payload would show."""
    if not isinstance(payload, Mapping):
        return [], [], []
    sources: list[Any] = []
    if isinstance(payload.get("sources"), list):
        sources.extend(payload["sources"])
    cited: list[Any] = []
    for c in payload.get("chunks") or []:
        if isinstance(c, Mapping):
            cited.append((c.get("stem"), c.get("chunk_id")))
        else:
            cited.append(c)
    for e in payload.get("evidence") or []:
        if isinstance(e, Mapping):
            cited.append((e.get("stem"), e.get("chunk_id")))
        else:
            cited.append(e)
    cited.extend(payload.get("evidence_chunk_ids") or [])
    answer = payload.get("answer")
    if isinstance(answer, str):
        parsed = [(m.group(1), m.group(2)) for m in _ANSWER_CITE_RE.finditer(answer)]
        cited.extend(parsed)
        unparsed = len(_ANSWER_CITE_MENTION_RE.findall(answer)) - len(parsed)
        cited.extend([UNPARSED_CITATION] * max(unparsed, 0))
    basis: list[Any] = []
    for node in payload.get("memory_nodes") or []:
        basis.append(node.get("source_stem") if isinstance(node, Mapping) else node)
    if not cited:
        # Finalize runs before /query builds payload["chunks"]: the same lists will be
        # shown, so their ids are the citations to check.
        ids = state.get("retrieved_chunk_ids")
        stems = state.get("retrieved_stems")
        if isinstance(ids, list) and isinstance(stems, list) and len(ids) == len(stems):
            cited.extend((s if isinstance(s, str) else None, i) for s, i in zip(stems, ids))
        if not sources and isinstance(state.get("retrieved_sources"), list):
            sources.extend(state["retrieved_sources"])
    return sources, cited, basis


def evaluate_query_state(state: Mapping[str, Any], payload: Optional[Mapping[str, Any]], *,
                         auth_enabled: bool, live_index_version: Any = None) -> GateResult:
    """Collect the gate's inputs from a query-graph state and payload, then evaluate.

    ``live_index_version`` is a value or a zero-argument callable; the at-retrieval
    version comes from ``evidence_set["index_version"]`` (when a producer such as
    PR-R3-05 sets it) or ``state["index_version_at_retrieval"]`` (set by the retrieval
    nodes under the flag). Either side None means ``index_version_unknown``: the gate
    cannot decide, so it never reports STALE_EVIDENCE then.
    """
    try:
        payload = payload if isinstance(payload, Mapping) else {}
        evidence, degraded = evidence_from_state(state)
        kind = answer_kind_for(state)
        sources, cited, basis = citations_from_payload(state, payload)
        at = None
        ev_state = state.get("evidence_set")
        if isinstance(ev_state, Mapping) and ev_state.get("index_version") is not None:
            at = ev_state.get("index_version")
        elif state.get("index_version_at_retrieval") is not None:
            at = state.get("index_version_at_retrieval")
        live = None
        if at is not None:
            # A callable is read only here, when there is something to compare it with.
            live = live_index_version() if callable(live_index_version) else live_index_version
        cache_scope = state.get("cache_scope")
        return evaluate(state.get("authorized_scope"), evidence, sources, cited, kind,
                        {"at_retrieval": at, "live": live}, bool(auth_enabled),
                        basis_sources=basis, degraded=degraded,
                        expected_cache_scope=cache_scope if isinstance(cache_scope, str) else None)
    except Exception as exc:  # noqa: BLE001
        _log.warning("evidence_gate_error exception=%s", type(exc).__name__)
        return _fail_closed()


def apply_to_payload(payload: dict, state: Mapping[str, Any], *, auth_enabled: bool,
                     live_index_version: Any = None) -> GateResult:
    """Mutate a /query payload: evidence stays only under VERIFIED_PROVENANCE.

    Evidence keys are removed first and put back (filtered to allowed items) only after
    a VERIFIED_PROVENANCE result, so an exception anywhere leaves them withheld. The
    answer text is not changed. Memory Tree answers get MEMORY_TREE_LABEL.
    """
    withheld = {k: payload.pop(k) for k in EVIDENCE_PAYLOAD_KEYS if k in payload}
    result = _fail_closed()
    memory = False
    try:
        memory = is_memory_tree_answer(state, {**payload, **withheld})
        result = evaluate_query_state(state, {**payload, **withheld}, auth_enabled=auth_enabled,
                                      live_index_version=live_index_version)
        result = stricter(result, state.get("evidence_gate"))
    except Exception as exc:  # noqa: BLE001
        _log.warning("evidence_gate_error exception=%s", type(exc).__name__)
        result = _fail_closed()
    payload["evidence_status"] = result.status
    if memory:
        payload["answer_label"] = MEMORY_TREE_LABEL
    if result.status != VERIFIED_PROVENANCE:
        return result
    # Memory Tree node summaries are not chunk provenance: never shown under the gate.
    for key in ("chunks", "evidence"):
        value = withheld.get(key)
        if isinstance(value, list):
            kept = [c for c in value if isinstance(c, Mapping)
                    and result.allows(c.get("stem") or "", c.get("chunk_id"))]
            if kept:
                payload[key] = kept
    if isinstance(withheld.get("evidence_chunk_ids"), list):
        allowed_ids = [cid for cid in withheld["evidence_chunk_ids"]
                       if any(_same_id(cid, a) for _, a in result.allowed_citations)]
        if allowed_ids:
            payload["evidence_chunk_ids"] = allowed_ids
    if isinstance(withheld.get("sources"), list):
        kept_sources = [s for s in withheld["sources"] if result.allows_source(s)]
        if kept_sources:
            payload["sources"] = kept_sources
    return result
