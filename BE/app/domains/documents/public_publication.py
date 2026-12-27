"""Trusted S6b PostgreSQL publication/lease transactions (unwired, default off).

Only an explicitly injected, trusted operator connection may construct this
service. The application runtime role has no ledger permissions and no route
calls it. Receipts must be supplied by the future trusted transport boundary;
this class does not prove server handoff, fencing, or actual anonymous egress.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from threading import RLock
from uuid import UUID, uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.domains.documents.public_registry import SQL, project_rows
from app.domains.retrieval.public_manifest import PublicManifest
from app.domains.retrieval.public_store import PublicStore
from shared.interfaces.rag import PublicRegistryScope
from shared.interfaces.retriever import PublicRetrievedChunk

_MAX = 2**63 - 1
_GUARDS = {
    'documents': ('sec04_freeze_document', 'sec04_freeze_public_document', 27,
        '1eedbd64d7c52694ec4b15b98d411ce76d9fc4bb484b929cf9c3888a13e393c1'),
    'document_chunks': ('sec04_freeze_chunk', 'sec04_freeze_public_chunk', 31,
        'dc9d9ab623c55abcaadc8d8acab23654a1dff1ed6c97b2ae55bbfbb5111ef165'),
}


class PublicationRefused(RuntimeError):
    """Stable fail-closed category; no external exception or content detail."""


def _uuid(value: str) -> str:
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("invalid UUID")
    return value


def _manifest_json(manifest: PublicManifest) -> str:
    return json.dumps(asdict(manifest), ensure_ascii=True, separators=(",", ":"))


def create_publication_engine(explicit_url, *, enabled: bool = False):
    """A new bounded dedicated pool, never the application's engine or env fallback.

    No startup wiring or grants. The caller owns lifecycle and supplies an
    authorized separate database credential; worker/host pool sizing remains a
    release requirement. Default-off refuses even constructing the engine.
    """
    if enabled is not True:
        raise PublicationRefused("PUBLIC_PUBLICATION_DISABLED")
    try:
        url = make_url(explicit_url)
        if url.get_backend_name() != "postgresql":
            raise ValueError("PostgreSQL required")
        return create_engine(url.set(drivername="postgresql+psycopg"),
                             pool_size=2, max_overflow=0, pool_timeout=1,
                             pool_pre_ping=True, isolation_level="READ COMMITTED",
                             connect_args={"connect_timeout": 2,
                                           "application_name": "sec04_publication"})
    except Exception:
        raise PublicationRefused("PUBLIC_REVISION_MISMATCH") from None


@dataclass(frozen=True, slots=True)
class GenerationLease:
    unit_id: str
    grant_id: str
    holder: str
    generation: int
    manifest_sha256: str
    documents: tuple[tuple[str, int], ...]


class PublicPublication:
    def __init__(self, engine, *, enabled: bool = False):
        self._engine = engine
        self._enabled = enabled is True
        # Keep the exact proposed grant, not a unit/holder alias. A new attempt
        # mints its own grant ID even if a caller supplies a repeated unit ID.
        self._non_yieldable: dict[tuple[str, str], GenerationLease] = {}
        self._inflight: set[str] = set()
        self._claims_lock = RLock()

    def _lock(self, conn) -> int:
        if (conn.dialect.name != "postgresql" or not conn.in_transaction()
                or getattr(conn.connection.driver_connection, "autocommit", None) is not False
                or conn.get_isolation_level() != "READ COMMITTED"):
            raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
        # One short transaction-scoped serialization point. No session lock,
        # clock deadline or inferred receipt. Never borrow the app's engine.
        conn.execute(text("SET LOCAL lock_timeout='2s'"))
        conn.execute(text("SET LOCAL statement_timeout='10s'"))
        guards = conn.execute(text(
            "SELECT c.relname,t.tgname,p.proname,t.tgtype,t.tgenabled,t.tgisinternal,"
            "t.tgqual IS NULL,t.tgnargs,p.prosecdef,p.proconfig,l.lanname,p.prosrc "
            "FROM pg_catalog.pg_trigger t JOIN pg_catalog.pg_class c ON c.oid=t.tgrelid "
            "JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
            "JOIN pg_catalog.pg_proc p ON p.oid=t.tgfoid "
            "JOIN pg_catalog.pg_namespace pn ON pn.oid=p.pronamespace "
            "JOIN pg_catalog.pg_language l ON l.oid=p.prolang "
            "WHERE n.nspname='public' AND pn.nspname='public' "
            "AND t.tgname IN ('sec04_freeze_document','sec04_freeze_chunk')")).all()
        if len(guards) != len(_GUARDS):
            raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
        for table, trigger, function, event, enabled, internal, unconditional, nargs, definer, config, language, src in guards:
            if (_GUARDS.get(table) != (trigger, function, event, hashlib.sha256(src.strip().encode()).hexdigest())
                    or enabled != "O" or internal or not unconditional or nargs != 0 or definer
                    or config != ["search_path=pg_catalog, public"] or language != "plpgsql"):
                raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
        generation = conn.execute(text(
            "SELECT generation FROM public.public_catalog_generation "
            "WHERE singleton=1 FOR UPDATE")).scalar_one()
        if type(generation) is not int or not 0 <= generation <= _MAX:
            raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
        return generation

    def _projection(self, conn, generation: int):
        snapshot = project_rows(conn.execute(text(SQL)).mappings())
        if snapshot.generation != generation:
            raise PublicationRefused("PUBLIC_REVISION_MISMATCH")

        def read(doc, gen):
            # Dedicated public ID namespace from canonical database chunk UUID,
            # never FAISS positional IDs or legacy stem-based filtering.
            for record in conn.execute(text(
                "SELECT c.id, c.document_id, c.text, d.visibility_revision "
                "FROM public.document_chunks c JOIN public.documents d ON d.id=c.document_id "
                "WHERE d.id=:doc AND d.visibility='public' AND d.visibility_revision=:rev "
                "ORDER BY c.id"), {"doc": doc.document_id, "rev": doc.visibility_revision}).mappings():
                yield PublicRetrievedChunk(UUID(str(record["id"])).int, record["text"],
                                           doc.legacy_stem, str(record["document_id"]),
                                           record["visibility_revision"], gen)

        store = PublicStore.build(snapshot, read)
        manifest = PublicManifest.from_projection(snapshot, store)
        return snapshot, store, manifest

    def _current(self, conn, generation: int):
        snapshot, store, manifest = self._projection(conn, generation)
        record = conn.execute(text(
            "SELECT manifest_sha256,manifest FROM public.public_projection_manifests "
            "WHERE generation=:g"), {"g": generation}).one_or_none()
        if generation == 0:
            if snapshot.documents or record is not None:
                raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
        elif (record is None or record[0] != manifest.manifest_sha256
              or json.dumps(record[1], sort_keys=True, allow_nan=False)
              != json.dumps(json.loads(_manifest_json(manifest)), sort_keys=True, allow_nan=False)):
            raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
        return snapshot, store, manifest

    def _change(self, document_id: str, operation: str) -> PublicManifest | None:
        if not self._enabled:
            raise PublicationRefused("PUBLIC_PUBLICATION_DISABLED")
        try:
            document_id = _uuid(document_id)
            with self._engine.begin() as conn:
                generation = self._lock(conn)
                self._current(conn, generation)
                row = conn.execute(text(
                    "SELECT visibility,visibility_revision,status FROM public.documents "
                    "WHERE id=:doc FOR UPDATE"), {"doc": document_id}).one_or_none()
                if row is None or generation == _MAX:
                    raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
                visibility, revision, status = row
                next_generation = generation + 1
                if revision is not None and (type(revision) is not int or not 0 <= revision < next_generation):
                    raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
                if operation == "publish" and visibility == "private" and status == "completed":
                    # Global generation is a monotone document revision allocator too:
                    # deleting/recreating a UUID cannot reuse an older revision.
                    next_visibility, next_revision = "public", next_generation
                elif operation == "withdraw_start" and visibility == "public" and revision is not None:
                    next_visibility, next_revision = "withdrawing", revision
                elif operation == "withdraw_finish" and visibility == "withdrawing" and revision is not None:
                    pending = conn.execute(text(
                        "SELECT 1 FROM public.public_generation_leases WHERE document_id=:doc "
                        "AND state='outstanding' LIMIT 1"), {"doc": document_id}).first()
                    if pending is not None:
                        return None
                    next_visibility, next_revision = "private", next_generation
                else:
                    raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
                updated = conn.execute(text(
                    "UPDATE public.documents SET visibility=:v,visibility_revision=:r "
                    "WHERE id=:doc AND visibility=:old RETURNING id"),
                    {"v": next_visibility, "r": next_revision, "doc": document_id, "old": visibility}).scalar_one()
                if str(updated) != document_id:
                    raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
                allocated = conn.execute(text(
                    "UPDATE public.public_catalog_generation SET generation=:next "
                    "WHERE singleton=1 AND generation=:previous RETURNING generation"),
                    {"next": next_generation, "previous": generation}).scalar_one()
                if allocated != next_generation:
                    raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
                _, _, manifest = self._projection(conn, next_generation)
                conn.execute(text(
                    "INSERT INTO public.public_projection_manifests "
                    "(generation,manifest_sha256,manifest,operation,document_id) "
                    "VALUES(:g,:sha,CAST(:manifest AS jsonb),:op,:doc)"),
                    {"g": next_generation, "sha": manifest.manifest_sha256,
                     "manifest": _manifest_json(manifest), "op": operation, "doc": document_id})
            # Context manager has confirmed COMMIT. Unknown commit is refusal;
            # the caller must inspect the catalog, not blindly retry.
            return manifest
        except Exception:
            raise PublicationRefused("PUBLIC_REVISION_MISMATCH") from None

    def publish(self, document_id: str) -> PublicManifest:
        return self._change(document_id, "publish")

    def begin_withdrawal(self, document_id: str) -> PublicManifest:
        return self._change(document_id, "withdraw_start")

    def finish_withdrawal(self, document_id: str) -> PublicManifest | None:
        """None: outstanding lease(s); not effective yet. No age-based expiry."""
        return self._change(document_id, "withdraw_finish")

    def current_projection(self):
        """Trusted read of current manifest + complete public store, not an egress lease."""
        if not self._enabled:
            raise PublicationRefused("PUBLIC_PUBLICATION_DISABLED")
        try:
            with self._engine.begin() as conn:
                return self._current(conn, self._lock(conn))
        except Exception:
            raise PublicationRefused("PUBLIC_REVISION_MISMATCH") from None

    def grant(self, *, unit_id: str, holder: str, generation: int, manifest_sha256: str,
              scope: PublicRegistryScope, evidence: tuple[PublicRetrievedChunk, ...]) -> GenerationLease | None:
        """Grant a unit only from current, exact provenance. Refusal yields nothing.

        A COMMIT reply lost after grant may leave an outstanding claim. Until a
        trusted closure/fence exists, it blocks withdrawal forever, safely. No
        timeout or connection replacement is evidence of a receipt.
        """
        if not self._enabled:
            return None
        attempted_commit = False
        reserved = False
        claim = None
        try:
            unit_id, holder = _uuid(unit_id), _uuid(holder)
            if (type(generation) is not int or generation <= 0 or type(evidence) is not tuple or not evidence
                    or type(scope) is not PublicRegistryScope or scope.denied
                    or scope.generation != generation or not scope.documents):
                return None
            with self._claims_lock:
                if unit_id in self._inflight or any(u == unit_id for u, _ in self._non_yieldable):
                    return None
                self._inflight.add(unit_id)
                reserved = True
            grant_id = str(uuid4())
            with self._engine.begin() as conn:
                actual = self._lock(conn)
                if (actual != generation or conn.execute(text(
                        "SELECT 1 FROM public.public_generation_leases WHERE unit_id=:unit LIMIT 1"),
                        {"unit": unit_id}).first() is not None):
                    return None
                _, store, manifest = self._current(conn, actual)
                selected = set(scope.documents)
                if (not selected.issubset(store.catalog_identity.documents)
                        or type(manifest_sha256) is not str or manifest.manifest_sha256 != manifest_sha256
                        or not all(manifest.supports(item) and
                                   (item.document_id, item.visibility_revision, item.video_stem) in selected
                                   for item in evidence)
                        or len({item.chunk_id for item in evidence}) != len(evidence)):
                    return None
                documents = tuple(sorted({(item.document_id, item.visibility_revision) for item in evidence}))
                claim = GenerationLease(unit_id, grant_id, holder, generation, manifest_sha256, documents)
                for doc, revision in documents:
                    current = conn.execute(text(
                        "SELECT visibility,visibility_revision FROM public.documents WHERE id=:doc FOR SHARE"),
                        {"doc": doc}).one_or_none()
                    if current != ("public", revision):
                        raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
                    conn.execute(text(
                        "INSERT INTO public.public_generation_leases "
                        "(unit_id,grant_id,document_id,generation,visibility_revision,holder) "
                        "VALUES(:unit,:grant,:doc,:g,:r,:holder)"),
                        {"unit": unit_id, "grant": grant_id, "doc": doc, "g": actual, "r": revision, "holder": holder})
                attempted_commit = True
            return claim
        except Exception:
            if attempted_commit and claim is not None:
                # Only a refused grant whose complete INSERT reached the commit
                # boundary can be reconciled by THIS non-yielding service instance.
                with self._claims_lock:
                    self._non_yieldable[(unit_id, holder)] = claim
            return None
        finally:
            if reserved:
                with self._claims_lock:
                    self._inflight.remove(unit_id)

    def record_boundary_receipt(self, lease: GenerationLease, *, holder: str, kind: str) -> bool:
        """Trusted boundary-only ACK after handoff or END after proven no further handoff.

        This is not called by a route/iterator, and cannot verify transport truth
        itself. A foreign, late, partial or unknown receipt changes nothing.
        """
        if not self._enabled:
            return False
        try:
            if (type(lease) is not GenerationLease or _uuid(holder) != lease.holder
                    or kind not in ("acked", "ended") or type(lease.generation) is not int
                    or type(lease.documents) is not tuple or not lease.documents
                    or any(_uuid(d) != d or type(r) is not int for d, r in lease.documents)):
                return False
            _uuid(lease.unit_id)
            _uuid(lease.grant_id)
            with self._engine.begin() as conn:
                self._lock(conn)
                rows = conn.execute(text(
                    "SELECT document_id,visibility_revision,generation,holder,state,grant_id "
                    "FROM public.public_generation_leases WHERE unit_id=:unit "
                    "ORDER BY document_id FOR UPDATE"), {"unit": lease.unit_id}).all()
                if (tuple((str(r[0]), r[1]) for r in rows) != lease.documents
                        or any(r[2] != lease.generation or str(r[3]) != holder
                               or r[4] != "outstanding" or str(r[5]) != lease.grant_id for r in rows)
                        or conn.execute(text(
                            "SELECT manifest_sha256 FROM public.public_projection_manifests WHERE generation=:g"),
                            {"g": lease.generation}).scalar_one_or_none() != lease.manifest_sha256):
                    return False
                result = conn.execute(text(
                    "UPDATE public.public_generation_leases SET state=:state,closed_at=now() "
                    "WHERE unit_id=:unit AND grant_id=:grant AND holder=:holder AND state='outstanding'"),
                    {"state": kind, "unit": lease.unit_id, "grant": lease.grant_id, "holder": holder})
                if result.rowcount != len(rows):
                    raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
            return True
        except Exception:
            return False

    def reconcile_non_yieldable_grant(self, *, unit_id: str, holder: str) -> bool:
        """Close only this instance's exact refused, never-returned grant incarnation.

        A missing row is confirmed only on a successful database transaction.
        A different persisted grant ID for the same unit/holder is a different
        claim: refuse without changing it or discarding the unresolved marker.
        No timeout, pool replacement, or unrelated incarnation closes a claim.
        Process loss leaves the claim outstanding until trusted fencing; the
        actual supervisor/transport hooks are intentionally not installed.
        """
        if not self._enabled:
            return False
        try:
            key = (_uuid(unit_id), _uuid(holder))
            with self._claims_lock:
                claim = self._non_yieldable.get(key)
                if claim is None or unit_id in self._inflight:
                    return False
                with self._engine.begin() as conn:
                    self._lock(conn)
                    rows = conn.execute(text(
                        "SELECT document_id,visibility_revision,generation,holder,state,grant_id "
                        "FROM public.public_generation_leases WHERE unit_id=:unit "
                        "ORDER BY document_id FOR UPDATE"), {"unit": unit_id}).all()
                    if rows:
                        if (tuple((str(r[0]), r[1]) for r in rows) != claim.documents
                                or any(r[2] != claim.generation or str(r[3]) != holder
                                       or r[4] not in ("outstanding", "ended")
                                       or str(r[5]) != claim.grant_id for r in rows)
                                or conn.execute(text(
                                    "SELECT manifest_sha256 FROM public.public_projection_manifests WHERE generation=:g"),
                                    {"g": claim.generation}).scalar_one_or_none() != claim.manifest_sha256):
                            return False
                        if any(r[4] == "outstanding" for r in rows):
                            # A unit is closed atomically; a mixed row state is unknown.
                            if any(r[4] != "outstanding" for r in rows):
                                return False
                            result = conn.execute(text(
                                "UPDATE public.public_generation_leases SET state='ended',closed_at=now() "
                                "WHERE unit_id=:unit AND grant_id=:grant AND holder=:holder AND state='outstanding'"),
                                {"unit": unit_id, "grant": claim.grant_id, "holder": holder})
                            if result.rowcount != len(rows):
                                raise PublicationRefused("PUBLIC_REVISION_MISMATCH")
                del self._non_yieldable[key]
            return True
        except Exception:
            return False
