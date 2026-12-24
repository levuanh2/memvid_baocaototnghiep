"""Synthetic oracle checks plus RET-01 retrieval regression (no model calls)."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import faiss
import numpy as np
import json
import pytest

from evaluation.independent_qa.scoped_oracle import (
    Row, Snapshot, adaptive, cases, compare, exact, post_filter, subset,
)


@pytest.mark.parametrize("name,snapshot,query,sources,k", list(cases()))
def test_subset_matches_exact_with_no_scope_violations(name, snapshot, query, sources, k):
    report = compare(snapshot, query, sources, k, subset)
    assert report["exact_order"] and report["snapshot_match"]
    assert report["scope_violations"] == report["duplicate_results"] == 0


@pytest.mark.parametrize("metric", ["l2", "ip", "cosine"])
def test_oracle_matches_real_faiss_allowed_subset(metric):
    rng = np.random.default_rng(7281)
    vectors = rng.normal(size=(71, 8)).astype("float32")
    query = rng.normal(size=(1, 8)).astype("float32")
    if metric == "cosine":
        faiss.normalize_L2(vectors)
        faiss.normalize_L2(query)
    rows = tuple(Row(i, tuple(map(float, v)), "yes" if i % 9 == 0 else "no") for i, v in enumerate(vectors))
    snap = Snapshot("v1", rows, metric)
    allowed = [i for i in range(len(rows)) if i % 9 == 0]
    idx = faiss.IndexFlatL2(8) if metric == "l2" else faiss.IndexFlatIP(8)
    idx.add(vectors[allowed])
    _, ids = idx.search(query, 6)
    assert exact(snap, tuple(map(float, query[0])), ("yes",), 6).ids == tuple(allowed[i] for i in ids[0])


def test_equal_distances_break_ties_by_chunk_id():
    snap = Snapshot("v1", (Row(9, (1.,), "a"), Row(3, (-1.,), "a")))
    assert exact(snap, (0.,), ("a",), 2).ids == (3, 9)


def test_fraction_adaptive_overfetch_does_not_guarantee_recall():
    rows = tuple(Row(i, (float(i),), "outside") for i in range(40))
    rows += tuple(Row(40 + i, (100. + i,), "allowed") for i in range(100))
    snap = Snapshot("v1", rows)
    assert adaptive(snap, (0.,), ("allowed",), 1).ids == ()
    assert exact(snap, (0.,), ("allowed",), 1).ids == (40,)


def test_scope_validation_negative_control():
    snap = Snapshot("v1", (Row(1, (0.,), "private"), Row(2, (1.,), "allowed")))
    def no_scope(snapshot, query, sources, k):
        return exact(snapshot, query, ("private", "allowed"), k)
    report = compare(snap, (0.,), ("allowed",), 1, no_scope)
    assert report["scope_violations"] == 1 and report["recall_at_k"] == 0


def test_captured_snapshot_is_stable_during_replacement():
    captured, release = Event(), Event()
    current = [Snapshot("v1", (Row(1, (1.,), "a"),))]
    def query():
        snap = current[0]
        captured.set()
        assert release.wait(3)
        return exact(snap, (0.,), ("a",), 1)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(query)
        try:
            assert captured.wait(3)
            current[0] = Snapshot("v2", (Row(2, (0.,), "a"),))
        finally:
            release.set()
        result = future.result(3)
    assert result.version == "v1" and result.ids == (1,)


@pytest.mark.parametrize("n", [40, 1000])
def test_real_legacy_retriever_recalls_allowed_chunk(tmp_path, monkeypatch, n):
    from app.domains.retrieval import hybrid
    from app.domains.retrieval.hybrid import HybridRetriever, RetrievedChunk
    vectors = np.arange(1, n + 2, dtype="float32").reshape(-1, 1)
    idx = faiss.IndexFlatL2(1)
    idx.add(vectors)
    path = tmp_path / "index.faiss"
    faiss.write_index(idx, str(path))
    # A plain FAISS index returns positions, so the reader now requires a matching legacy
    # manifest before it maps a hit to a chunk id (90ec33e2): one entry per position.
    meta = {"__meta__": {"num_chunks": n + 1}}
    meta.update({str(i): {"text": "synthetic text"} for i in range(n + 1)})
    (tmp_path / "index.json").write_text(json.dumps(meta), encoding="utf-8")
    retriever = HybridRetriever(index_path=path, meta_path=tmp_path / "index.json")
    chunks = [RetrievedChunk(i, "synthetic text", "allowed" if i == n else "outside") for i in range(n + 1)]
    retriever._chunks = chunks
    retriever._by_id = {c.chunk_id: c for c in chunks}
    monkeypatch.setattr(retriever, "_ensure_loaded", lambda: None)
    monkeypatch.setenv("SKIP_MODEL_LOAD", "0")
    monkeypatch.setattr(hybrid, "_use_lc_vector_store", lambda: False)
    monkeypatch.setattr(hybrid, "encode_query_cached", lambda *a: np.array([[0.]], dtype="float32"))
    result = retriever.retrieve_faiss_only("synthetic", selected_sources=["allowed"], top_k=1)
    assert [c.chunk_id for c in result] == [n]
    # Negative control: the same positional index without its manifest maps no hit to an id.
    (tmp_path / "index.json").unlink()
    retriever._faiss_idx = None
    assert retriever.retrieve_faiss_only("synthetic", selected_sources=["allowed"], top_k=1) == []


@pytest.mark.parametrize("k", [0, 1, 10])
def test_no_authorized_sources_never_means_global(k):
    snap = Snapshot("v1", (Row(1, (0.,), "private"),))
    for fn in (exact, subset, post_filter, adaptive):
        assert fn(snap, (0.,), (), k).ids == ()


@pytest.mark.parametrize("vector", [(float("nan"),), (float("inf"),), ()])
def test_nonfinite_or_empty_vectors_refused(vector):
    with pytest.raises(ValueError):
        Snapshot("v1", (Row(1, vector, "a"),))


from tests._codex_offline import codex_offline_network  # noqa: F401, E402
