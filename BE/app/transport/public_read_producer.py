"""Qualified, default-off public catalog/chunk/keyword producers.

Only the publisher's complete verified PostgreSQL projection is a data source.
The legacy app, mixed indexes, graph/job/history/cache and file producers
remain unqualified and cannot be reached through this dispatcher.
"""
from __future__ import annotations

import json
from uuid import UUID

from app.transport.public_reply import PublicReply
from app.transport.public_request import PublicRequest
from shared.interfaces.rag import PublicRegistryScope


class PublicReadProducer:
    """Trusted concrete producer; no callbacks to arbitrary app handlers."""

    def __init__(self, service, *, enabled: bool = False):
        self._service = service
        self._enabled = enabled is True

    def __call__(self, request: PublicRequest) -> PublicReply | None:
        if (not self._enabled or type(request) is not PublicRequest
                or request.operation not in ("catalog", "chunks", "keyword")):
            return None
        snapshot, store, manifest = self._service.current_projection()
        selected = tuple(
            (d.document_id, d.visibility_revision, d.legacy_stem)
            for d in snapshot.documents
            if request.operation != "chunks" or d.document_id == request.document_id
        )
        scope = PublicRegistryScope.checked(snapshot.generation, selected)
        if not scope.documents:
            return None
        catalog = store.catalog(scope)
        # Counts, pagination, membership, ranking and even no-hit results depend
        # on documents beyond the displayed rows. Lease the entire selected
        # dependency set. An empty document cannot be covered by today's
        # chunk-only grant contract, so refuse rather than invent provenance.
        by_doc = tuple((d, store.chunks(scope, d.document_id)) for d in catalog)
        if not by_doc or len(by_doc) != len(selected) or any(not rows for _, rows in by_doc):
            return None
        evidence = tuple(row for _, rows in by_doc for row in rows)
        if request.operation == "catalog":
            data = {"documents": [{"document_id": d.document_id, "source_stem": d.legacy_stem}
                                  for d, _ in by_doc]}
        elif request.operation == "chunks":
            rows = by_doc[0][1]
            data = {"document_id": request.document_id, "total": len(rows),
                    "limit": request.limit, "offset": request.offset,
                    "chunks": [_chunk(r) for r in rows[request.offset:request.offset + request.limit]]}
        else:
            rows = store.keyword_search(scope, request.query, top_k=request.limit)
            data = {"results": [_chunk(r) for r in rows]}
        # Fixed, bounded JSON bytes, generated exclusively from this projection.
        # No raw output callbacks, arbitrary headers or file handles.
        body = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")
        if not 0 < len(body) <= 128 * 65536:
            return None
        units = tuple(body[i:i + 65536] for i in range(0, len(body), 65536))
        return PublicReply(scope, manifest.manifest_sha256, evidence, units)


def _chunk(row):
    # The canonical UUID is not a legacy FAISS positional chunk ID.
    return {"chunk_id": str(UUID(int=row.chunk_id)),
            "document_id": row.document_id, "text": row.text}
