"""M1 #365: new chunk ids never reuse an id that a PostgreSQL chunk row holds.

After an EC2 data restore the index is older than PostgreSQL; numbering from the index's own
maximum gave a new upload the id of an old row, and search credited it to the old document
(scratch runs 51393013024, 51394128432). Raw-FAISS path with precomputed embeddings: no model,
no database (the PostgreSQL maximum is stubbed).
"""
from __future__ import annotations

import json

import numpy as np
import pytest


@pytest.fixture()
def vs(tmp_path, monkeypatch):
    monkeypatch.setenv("SKIP_MODEL_LOAD", "1")
    monkeypatch.delenv("USE_LC_VECTOR_STORE", raising=False)
    import app.domains.vectorstore.store as store
    import app.domains.vectorstore.chunk_text_store as cts
    store.META_PATH = str(tmp_path / "index.json")
    store.INDEX_PATH = str(tmp_path / "index.faiss")
    store.INDEX_DIR = tmp_path
    cts.reset_cache()
    return store


def _append(vs, n=2, dim=8):
    vs.append_to_index(chunks=[f"chunk {i}" for i in range(n)], source_name="doc",
                       embeddings=np.random.RandomState(0).rand(n, dim).astype("float32"),
                       custom_metadata=[{"source_stem": "doc"}] * n)
    meta = json.load(open(vs.META_PATH, encoding="utf-8"))
    return sorted(int(k) for k in meta if k.isdigit())


def _pg_max(monkeypatch, value):
    from app.domains.documents import repository
    monkeypatch.setattr(repository, "max_numeric_embedding_id", lambda: value)


def test_restored_index_does_not_reuse_postgres_ids(vs, monkeypatch):
    # The restored index is empty; PostgreSQL still holds rows up to id 7.
    _pg_max(monkeypatch, 7)
    assert _append(vs) == [8, 9]


def test_index_ahead_of_postgres_keeps_counting_from_the_index(vs, monkeypatch):
    _pg_max(monkeypatch, None)
    assert _append(vs) == [0, 1]
    _pg_max(monkeypatch, 0)
    assert _append(vs) == [0, 1, 2, 3]


def test_no_database_configured_numbers_from_the_index(vs, monkeypatch):
    from app.db import DatabaseNotConfigured
    from app.domains.documents import repository

    def no_db():
        raise DatabaseNotConfigured("none")
    monkeypatch.setattr(repository, "max_numeric_embedding_id", no_db)
    assert _append(vs) == [0, 1]


def test_unreadable_database_refuses_the_append(vs, monkeypatch):
    from app.domains.documents import repository

    def broken():
        raise RuntimeError("connection refused")
    monkeypatch.setattr(repository, "max_numeric_embedding_id", broken)
    with pytest.raises(RuntimeError):
        _append(vs)
    import os
    assert not os.path.exists(vs.INDEX_PATH)


# Dot Business 8004044106: the whole new batch must fit in int64, checked before any write.
INT64_MAX = 2**63 - 1


def test_raw_path_last_int64_id_fits_one_chunk(vs, monkeypatch):
    _pg_max(monkeypatch, INT64_MAX - 1)
    assert _append(vs, n=1) == [INT64_MAX]


@pytest.mark.parametrize("pg_max, n", [(INT64_MAX - 1, 2), (INT64_MAX, 1)])
def test_raw_path_batch_past_int64_refuses_before_writing(vs, monkeypatch, pg_max, n):
    import os
    _pg_max(monkeypatch, pg_max)
    with pytest.raises(ValueError):
        _append(vs, n=n)
    assert not os.path.exists(vs.INDEX_PATH) and not os.path.exists(vs.META_PATH)


def test_raw_path_index_metadata_at_the_edge_refuses(vs, monkeypatch, tmp_path):
    _pg_max(monkeypatch, None)
    json.dump({str(INT64_MAX): {"text": "x"}}, open(vs.META_PATH, "w", encoding="utf-8"))
    import os
    with pytest.raises(ValueError):
        _append(vs, n=1)
    # _load_meta itself may add its __meta__ block; no chunk, vector or text is added.
    meta = json.load(open(vs.META_PATH, encoding="utf-8"))
    assert [k for k in meta if k.isdigit()] == [str(INT64_MAX)]
    assert not os.path.exists(vs.INDEX_PATH) and not (tmp_path / "chunks.sqlite").exists()


def _lc(vs, tmp_path, monkeypatch):
    from langchain_core.embeddings import Embeddings

    class FakeEmb(Embeddings):
        def embed_documents(self, texts):
            return [[float(i + 1), 0.0, 0.0] for i, _ in enumerate(texts)]

        def embed_query(self, text):
            return [1.0, 0.0, 0.0]

    monkeypatch.setenv("USE_LC_VECTOR_STORE", "1")
    monkeypatch.setattr(vs, "get_embeddings", lambda: FakeEmb())
    monkeypatch.setattr(vs, "_skip_faiss_in_ci", lambda: False)


def test_lc_path_last_int64_id_fits_one_chunk(vs, tmp_path, monkeypatch):
    _lc(vs, tmp_path, monkeypatch)
    _pg_max(monkeypatch, INT64_MAX - 1)
    assert list(vs.append_chunks_to_lc_index(["a"], custom_metadata=[{"source_id": "s"}])) == [INT64_MAX]


@pytest.mark.parametrize("pg_max, n", [(INT64_MAX - 1, 2), (INT64_MAX, 1)])
def test_lc_path_batch_past_int64_refuses_before_writing(vs, tmp_path, monkeypatch, pg_max, n):
    import os
    _lc(vs, tmp_path, monkeypatch)
    _pg_max(monkeypatch, pg_max)
    with pytest.raises(ValueError):
        vs.append_chunks_to_lc_index([f"c{i}" for i in range(n)], custom_metadata=[{"source_id": "s"}] * n)
    assert not os.path.exists(vs.INDEX_PATH) and not os.path.exists(vs.META_PATH)
    assert not (tmp_path / "chunks.sqlite").exists()
