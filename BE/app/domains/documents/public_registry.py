"""Trusted registry projection; withdrawing rows never authorize new admissions."""
from dataclasses import dataclass
from uuid import UUID

from shared.source_id import canonical_source_stem


@dataclass(frozen=True)
class PublicDocument:
    document_id: str
    visibility_revision: int
    legacy_stem: str


@dataclass(frozen=True)
class PublicSnapshot:
    generation: int | None
    documents: tuple[PublicDocument, ...] = ()


DENIED = PublicSnapshot(None)

# One statement keeps generation and membership in the same MVCC snapshot,
# including a valid empty catalog. Internal private rows serve only to reject
# ambiguous legacy stems; they are never projected or returned.
SQL = """SELECT g.singleton, g.generation, d.id AS document_id,
 d.visibility, d.visibility_revision, d.status, d.title,
 d.metadata_json->>'source_stem' AS source_stem
 FROM public.public_catalog_generation AS g
 LEFT JOIN public.documents AS d ON TRUE
 ORDER BY d.id"""


def project_rows(rows) -> PublicSnapshot:
    try:
        rows = list(rows)
        if not rows:
            return DENIED
        generation = rows[0]["generation"]
        if type(generation) is not int or generation < 0:
            return DENIED
        seen, stems, public = set(), {}, []
        for row in rows:
            if (type(row["singleton"]) is not int or row["singleton"] != 1
                    or type(row["generation"]) is not int or row["generation"] != generation):
                return DENIED
            raw_id = row["document_id"]
            if raw_id is None:
                if len(rows) != 1 or any(row[k] is not None for k in (
                    "visibility", "visibility_revision", "status", "title", "source_stem"
                )):
                    return DENIED
                continue
            doc_id = str(UUID(str(raw_id)))
            if doc_id in seen:
                return DENIED
            seen.add(doc_id)
            visibility, revision = row["visibility"], row["visibility_revision"]
            if visibility not in ("private", "public", "withdrawing"):
                return DENIED
            if revision is not None and (type(revision) is not int or revision < 0):
                return DENIED
            status = row["status"]
            if status not in ("uploaded", "processing", "completed", "failed", "deleted"):
                return DENIED
            raw_stem = row["source_stem"] or row["title"]
            if not isinstance(raw_stem, str):
                return DENIED
            stem = canonical_source_stem(raw_stem)
            if not stem:
                return DENIED
            stems[stem] = stems.get(stem, 0) + 1
            if visibility == "withdrawing" and (generation == 0 or revision is None or status == "deleted"):
                return DENIED
            if visibility == "public":
                if generation == 0 or revision is None or status == "deleted":
                    return DENIED
                public.append(PublicDocument(doc_id, revision, stem))
        if any(stems[p.legacy_stem] != 1 for p in public):
            return DENIED
        return PublicSnapshot(generation, tuple(sorted(public, key=lambda p: p.document_id)))
    except (KeyError, TypeError, ValueError, AttributeError):
        return DENIED


def read_public_registry() -> PublicSnapshot:
    try:
        from sqlalchemy import text
        from app.db import session_scope

        with session_scope() as session:
            result = project_rows(session.execute(text(SQL)).mappings())
        return result
    except Exception:
        # An inaccessible or uncertain database never becomes full-corpus access.
        return DENIED
