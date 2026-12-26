"""Explicit local maintenance library. No startup hook, CLI or service import.

Only an operator with a complete, authorized source snapshot may call stage.
Capture the parent before reading the rows. A trusted caller must fence the
source revision through commit. This module cannot provide that authority.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
from langchain_community.vectorstores import FAISS

from app.clients import llm_factory
from app.domains.vectorstore import generation_catalog as catalog
from app.domains.vectorstore import persistence, rebuild, store
from app.domains.vectorstore.generation_catalog import PublicationError


def stage(root: Path, *, expected: str, revision: int, rows: list[dict]) -> catalog.Staged:
    """Build in a private directory. Never accept an existing index or pickle."""
    store.refuse_writes("stage generation")
    catalog.check_parent(root, expected, revision)
    rows = [dict(row) for row in rows]
    fingerprints = []
    identity = llm_factory.embedding_identity()
    if (identity.get("embedding_provider") != "local"
            or set(identity) != set(store.INDEX_IDENTITY_KEYS)
            or not all(isinstance(v, str) and v.strip() for v in identity.values())):
        raise PublicationError("explicit local embedding identity required")
    if not rows or any(not all(isinstance(row.get(k), str) and row[k].strip()
                               for k in ("document_id", "chunk_id", "source_stem", "text"))
                       for row in rows):
        raise PublicationError("incomplete source rows")
    if len({row["chunk_id"] for row in rows}) != len(rows):
        raise PublicationError("duplicate source chunk")

    def embed(texts):
        if llm_factory.embedding_identity() != identity:
            raise PublicationError("embedding identity changed")
        vectors = llm_factory.get_embeddings().embed_documents(texts)
        if any(not all(math.isfinite(x) and abs(x) <= 3.4028234e38 for x in vector)
               for vector in vectors):
            raise PublicationError("invalid float32 embedding")
        fingerprints.extend(_fingerprint(v) for v in vectors)
        return vectors

    with TemporaryDirectory(dir=root, prefix="build-") as scratch:
        stage = Path(scratch) / "canonical"
        # The normal allowlist and ingest-origin checks still apply. A filtered
        # subset is not a complete publication of the submitted snapshot.
        result = rebuild.rebuild_index_tu_postgres(
            active_dir=stage, ban_ghi=rows, danh_tinh=identity, embed=embed, ghi_db=False)
        if not result["promoted"] or result["chunks"] != len(rows):
            raise PublicationError("empty or filtered rebuild")
        if {p.name for p in stage.iterdir()} != set(rebuild.FILE_CANONICAL):
            raise PublicationError("only canonical inline-text rebuilds are supported")
        if any(p.is_symlink() or not p.is_file() for p in stage.iterdir()):
            raise PublicationError("expected regular artifacts")
        files = persistence.doc_artifact(stage)
        # Only newly generated private staging files ever reach this loader.
        vs = FAISS.load_local(str(stage), llm_factory.get_embeddings(),
                              allow_dangerous_deserialization=True)
        if (vs.index.ntotal != len(rows) or vs.index.d != result["dim"]
                or len(vs.index_to_docstore_id) != len(rows)
                or len(fingerprints) != len(rows)):
            raise PublicationError("incomplete canonical vector mapping")
        if persistence.doc_artifact(stage) != files:
            raise PublicationError("staging changed during validation")
        if set(files) != set(rebuild.FILE_CANONICAL) or not all(files.values()):
            raise PublicationError("incomplete artifact set")
        meta = json.loads(files["index.json"])
        info = meta["__meta__"]
        if (info.get("vector_backend") != "langchain_faiss" or info.get("version") != "1.2"
                or info.get("num_chunks") != len(rows) or len(meta) != len(rows) + 1
                or info.get("embedding_dim") != result["dim"]
                or store.index_identity(meta) != identity
                or llm_factory.embedding_identity() != identity):
            raise PublicationError("incompatible rebuild")
        for i, row in enumerate(rows):
            if any(meta[str(i)].get(k) != row[k] for k in ("text", "source_stem")):
                raise PublicationError("inline chunk mismatch")
            doc = vs.docstore.search(vs.index_to_docstore_id[i])
            if (doc.page_content != row["text"] or doc.metadata.get("chunk_id") != i
                    or doc.metadata.get("source_stem") != row["source_stem"]
                    or _fingerprint(vs.index.reconstruct(i)) != fingerprints[i]):
                raise PublicationError("canonical reader disagrees with input")
        bundle = catalog.Bundle(uuid4().hex, revision, files["index.faiss"],
                                files["index.pkl"], files["index.json"])
        staged = catalog.Staged(expected, bundle, len(rows), "")
        return replace(staged, descriptor=staged.binding())


def _fingerprint(vector) -> bytes:
    return hashlib.sha256(np.asarray(vector, dtype="float32").tobytes()).digest()
