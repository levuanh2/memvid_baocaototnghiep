"""Default-off SEC-04 evaluation contract; trusted local synthetic runner only.

No product route, generic legacy index, real provider, automatic publishing,
cache, or report writer. Public and private entry points accept distinct plans
and return distinct results to their trusted caller. A result is NOT an egress
grant. Public query/label text must itself come from approved public inputs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
from uuid import UUID

from sqlalchemy import bindparam, text

from app.domains.retrieval.public_manifest import PublicManifest
from app.domains.retrieval.public_store import PublicStore
from evaluation.metrics import RETRIEVAL_METRIC_VERSION, retrieval_metrics
from shared.interfaces.rag import PublicRegistryScope


PLAN_IDENTITY_VERSION = "sec04.scoped-evaluation-plan.v1"
# These identify the exact elementary retrieval contracts, not a model or BM25.
# Bump the relevant policy ID whenever its ranking or tokenization changes.
PUBLIC_RETRIEVAL_POLICY = "sec04.public.keyword-overlap.v1"
PRIVATE_RETRIEVAL_POLICY = "sec04.private.keyword-overlap.v1"


class EvaluationScopeRefused(ValueError):
    """Fixed refusal; no partial metrics, identifiers or underlying diagnostics."""


def _refuse():
    raise EvaluationScopeRefused("EVALUATION_SCOPE_REFUSED") from None


def _canonical_uuid(value):
    try:
        return type(value) is str and str(UUID(value)) == value
    except ValueError:
        return False


def _selection(ids):
    if (type(ids) is not tuple or not 0 < len(ids) <= 128
            or not all(_canonical_uuid(i) for i in ids)
            or tuple(sorted(set(ids))) != ids):
        _refuse()


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    query_id: str
    question: str = field(repr=False)
    document_ids: tuple[str, ...]
    relevant_chunk_ids: tuple[int, ...]
    top_k: int = 6

    def __post_init__(self):
        _selection(self.document_ids)
        if (type(self.query_id) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", self.query_id)
                or type(self.question) is not str or not 0 < len(self.question) <= 512
                or not self.question.strip()
                or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF
                       for c in self.question)
                or type(self.top_k) is not int or not 0 < self.top_k <= 50
                or type(self.relevant_chunk_ids) is not tuple
                or any(type(i) is not int or not 0 <= i < 2**128 for i in self.relevant_chunk_ids)
                or len(set(self.relevant_chunk_ids)) != len(self.relevant_chunk_ids)):
            _refuse()


def _cases(document_ids, cases):
    _selection(document_ids)
    if (type(cases) is not tuple or not 0 < len(cases) <= 128
            or any(type(c) is not EvaluationCase for c in cases)
            or len({c.query_id for c in cases}) != len(cases)
            or any(not set(c.document_ids).issubset(document_ids) for c in cases)):
        _refuse()


@dataclass(frozen=True, slots=True)
class PublicEvaluationPlan:
    document_ids: tuple[str, ...]
    cases: tuple[EvaluationCase, ...]

    def __post_init__(self):
        _cases(self.document_ids, self.cases)


@dataclass(frozen=True, slots=True)
class PrivateEvaluationPlan:
    owner_id: str = field(repr=False)
    document_ids: tuple[str, ...] = field(repr=False)
    cases: tuple[EvaluationCase, ...] = field(repr=False)

    def __post_init__(self):
        if not _canonical_uuid(self.owner_id):
            _refuse()
        _cases(self.document_ids, self.cases)


@dataclass(frozen=True, slots=True)
class EvaluationRow:
    query_id: str
    selected_document_ids: tuple[str, ...]
    ranked_chunk_ids: tuple[int, ...]
    metrics: tuple[tuple[str, float], ...] | None


@dataclass(frozen=True, slots=True)
class EvaluationPlanIdentity:
    """Internal deterministic receipt, not an anonymous/public export token."""

    version: str
    retrieval_policy: str
    sha256: str = field(repr=False)
    eligible_count: int
    scored_count: int
    unscored_count: int


def _validate_plan(plan):
    # Recheck even reconstructed frozen instances before reads and hashing.
    plan.__post_init__()
    for case in plan.cases:
        case.__post_init__()


def _plan_identity(plan, rows):
    if type(plan) is PublicEvaluationPlan:
        mode, policy, owner = "public", PUBLIC_RETRIEVAL_POLICY, None
    elif type(plan) is PrivateEvaluationPlan:
        mode, policy, owner = "private", PRIVATE_RETRIEVAL_POLICY, plan.owner_id
    else:
        _refuse()
    _validate_plan(plan)
    # Every case is eligible only after whole-plan validation and scoring.
    # The gold order has no metric meaning; case order and exact text do.
    if (len(rows) != len(plan.cases)
            or any(r.query_id != c.query_id or r.selected_document_ids != c.document_ids
                   or (r.metrics is not None) != bool(c.relevant_chunk_ids)
                   for c, r in zip(plan.cases, rows))):
        _refuse()
    payload = {
        "version": PLAN_IDENTITY_VERSION,
        "mode": mode,
        "owner_id": owner,
        "metric_version": RETRIEVAL_METRIC_VERSION,
        "retrieval_policy": policy,
        "document_ids": plan.document_ids,
        "cases": [
            {"query_id": c.query_id, "question": c.question,
             "document_ids": c.document_ids,
             "relevant_chunk_ids": sorted(c.relevant_chunk_ids), "top_k": c.top_k}
            for c in plan.cases
        ],
    }
    digest = sha256(json.dumps(payload, ensure_ascii=True, sort_keys=True,
                               separators=(",", ":")).encode("ascii")).hexdigest()
    scored = sum(r.metrics is not None for r in rows)
    return EvaluationPlanIdentity(PLAN_IDENTITY_VERSION, policy, digest,
                                  len(rows), scored, len(rows) - scored)


@dataclass(frozen=True, slots=True)
class PublicEvaluationResult:
    scope: PublicRegistryScope
    manifest_sha256: str
    metric_version: str
    plan_identity: EvaluationPlanIdentity = field(repr=False)
    rows: tuple[EvaluationRow, ...]


@dataclass(frozen=True, slots=True)
class PrivateEvaluationResult:
    owner_id: str = field(repr=False)
    document_ids: tuple[str, ...] = field(repr=False)
    snapshot_sha256: str = field(repr=False)
    metric_version: str
    plan_identity: EvaluationPlanIdentity = field(repr=False)
    rows: tuple[EvaluationRow, ...] = field(repr=False)


def _score(case, ranked):
    # All relevant and ranked IDs have to be independently scope-validated
    # by the caller first. Empty gold is not a scored retrieval miss.
    metrics = (tuple(sorted(retrieval_metrics(list(ranked), set(case.relevant_chunk_ids),
                                               case.top_k, metric_version=RETRIEVAL_METRIC_VERSION).items()))
               if case.relevant_chunk_ids else None)
    return EvaluationRow(case.query_id, case.document_ids, tuple(ranked), metrics)


def _public_projection(service):
    snapshot, store, manifest = service.current_projection()
    if (type(store) is not PublicStore or type(manifest) is not PublicManifest
            or not manifest.matches_projection(snapshot, store)):
        _refuse()
    return snapshot, store, manifest


def _public_scope(snapshot, document_ids):
    selected = tuple((d.document_id, d.visibility_revision, d.legacy_stem)
                     for d in snapshot.documents if d.document_id in document_ids)
    if tuple(d for d, _, _ in selected) != document_ids:
        _refuse()
    return PublicRegistryScope.checked(snapshot.generation, selected)


class PublicEvaluationRunner:
    """Fresh verified public projection only, no private reader/legacy adapter."""

    def __init__(self, publication, *, enabled=False):
        self._publication = publication
        self._enabled = enabled is True

    def run(self, plan: PublicEvaluationPlan) -> PublicEvaluationResult:
        try:
            if not self._enabled or type(plan) is not PublicEvaluationPlan:
                _refuse()
            _validate_plan(plan)
            snap, store, manifest = _public_projection(self._publication)
            run_scope = _public_scope(snap, plan.document_ids)
            # Validate all case scopes and qrels BEFORE the first retrieval or
            # metric call. Gold does not select the scope, and nothing is silently
            # dropped, remapped by stem, or scored as an ordinary miss.
            validated = []
            for case in plan.cases:
                scope = _public_scope(snap, case.document_ids)
                rows = tuple(row for doc in case.document_ids for row in store.chunks(scope, doc))
                if (not rows or {r.document_id for r in rows} != set(case.document_ids)
                        or len({r.chunk_id for r in rows}) != len(rows)
                        or not all(manifest.supports(r) for r in rows)):
                    _refuse()
                by_id = {r.chunk_id: r for r in rows}
                if not set(case.relevant_chunk_ids).issubset(by_id):
                    _refuse()
                validated.append((case, scope, by_id))
            results = []
            for case, scope, by_id in validated:
                hits = store.keyword_search(scope, case.question, top_k=case.top_k)
                ranked = tuple(r.chunk_id for r in hits)
                if (len(ranked) > case.top_k or len(set(ranked)) != len(ranked)
                        or any(by_id.get(r.chunk_id) != r for r in hits)):
                    _refuse()
                results.append(_score(case, ranked))
            # No partial results escape if the publication changed during this
            # batch. Internal freshness check only, not a transport lease.
            fresh, _, current = _public_projection(self._publication)
            if current != manifest or _public_scope(fresh, plan.document_ids) != run_scope:
                _refuse()
            return PublicEvaluationResult(run_scope, manifest.manifest_sha256,
                                          RETRIEVAL_METRIC_VERSION, _plan_identity(plan, results),
                                          tuple(results))
        except Exception:
            _refuse()


# A dedicated, read-only owner/UUID/private filter, not the legacy index.
# Owner identity and engine are supplied by the trusted local composition root.
_PRIVATE_ROWS = text("""
    SELECT d.id AS document_id, d.user_id AS owner_id, c.id AS chunk_id, c.text
    FROM public.documents d
    LEFT JOIN public.document_chunks c ON c.document_id=d.id
    WHERE d.user_id=:owner AND d.id IN :document_ids
      AND d.visibility='private' AND d.status='completed'
    ORDER BY d.id, c.id
""").bindparams(bindparam("document_ids", expanding=True))


class PrivateEvaluationRunner:
    """Trusted owner-bound local DB reader; never uses public/legacy cache.

    Not an authenticated API. The composition root must establish the owner
    before construction and supply an independently authorized isolated engine.
    """

    def __init__(self, engine, *, owner_id: str, enabled=False):
        self._engine = engine
        self._owner_id = owner_id
        self._enabled = enabled is True

    def _read(self, document_ids):
        if self._engine.dialect.name != "postgresql":
            _refuse()
        with self._engine.begin() as conn:
            if (not conn.in_transaction()
                    or getattr(conn.connection.driver_connection, "autocommit", None) is not False):
                _refuse()
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout='10s'"))
            rows = tuple((str(r.document_id), str(r.owner_id), UUID(str(r.chunk_id)).int, r.text)
                         for r in conn.execute(_PRIVATE_ROWS, {
                             "owner": self._owner_id, "document_ids": document_ids
                         }))
        if ({r[0] for r in rows} != set(document_ids)
                or any(r[1] != self._owner_id or type(r[3]) is not str or not r[3].strip() for r in rows)
                or len({r[2] for r in rows}) != len(rows)):
            _refuse()
        return rows

    def run(self, plan: PrivateEvaluationPlan) -> PrivateEvaluationResult:
        try:
            if (not self._enabled or type(plan) is not PrivateEvaluationPlan
                    or not _canonical_uuid(self._owner_id) or plan.owner_id != self._owner_id):
                _refuse()
            _validate_plan(plan)
            rows = self._read(plan.document_ids)
            validated = []
            for case in plan.cases:
                chosen = tuple(r for r in rows if r[0] in case.document_ids)
                if (not chosen or {r[0] for r in chosen} != set(case.document_ids)
                        or not set(case.relevant_chunk_ids).issubset({r[2] for r in chosen})):
                    _refuse()
                validated.append((case, chosen))
            results = []
            for case, chosen in validated:
                terms = set(re.findall(r"\w+", case.question.casefold()))
                scored = [(len(terms & set(re.findall(r"\w+", r[3].casefold()))), r[2]) for r in chosen]
                ranked = tuple(cid for count, cid in sorted(scored, key=lambda r: (-r[0], r[1]))
                               if count)[:case.top_k]
                results.append(_score(case, ranked))
            if self._read(plan.document_ids) != rows:
                _refuse()
            digest = sha256(json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()
            return PrivateEvaluationResult(self._owner_id, plan.document_ids, digest,
                                           RETRIEVAL_METRIC_VERSION, _plan_identity(plan, results),
                                           tuple(results))
        except Exception:
            _refuse()
