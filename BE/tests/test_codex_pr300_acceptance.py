"""Independent PR300 acceptance; skipped until the implementation is available."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import faiss
import numpy as np
import pytest

sf = pytest.importorskip("app.domains.retrieval.scoped_faiss", reason="acceptance requires PR300 implementation")
from app.domains.retrieval import hybrid
from app.domains.retrieval.hybrid import HybridRetriever, RetrievedChunk
from tests._codex_offline import codex_offline_network  # noqa: F401


@pytest.mark.parametrize("strategy", ["adaptive", "subset", "exact"])
@pytest.mark.parametrize("mapped", [False, True])
def test_noncontiguous_ids_with_duplicate_vectors_and_ties(strategy, mapped):
    vectors = np.array([[0., 0.], [1., 0.], [-1., 0.], [1., 0.], [4., 0.]], dtype="float32")
    ids = np.array([901, 77, 4001, 13, 808], dtype="int64") if mapped else np.arange(5)
    idx = faiss.IndexIDMap(faiss.IndexFlatL2(2)) if mapped else faiss.IndexFlatL2(2)
    if mapped:
        idx.add_with_ids(vectors, ids)
    else:
        idx.add(vectors)
    allowed = {int(ids[i]) for i in (1, 2, 3)}
    got = sf.scoped_search(idx, np.zeros((1, 2), dtype="float32"), 3, allowed, strategy=strategy)
    assert {i for _, i in got} == allowed
    assert [d for d, _ in got] == [1., 1., 1.]
    assert got == sf.scoped_search(idx, np.zeros((1, 2), dtype="float32"), 3, allowed, strategy=strategy)


def test_selector_and_numpy_have_a_declared_tie_difference():
    # Record ranking behavior without falsely reporting equally distant IDs as misses.
    idx = faiss.IndexIDMap(faiss.IndexFlatL2(1))
    idx.add_with_ids(np.ones((3, 1), dtype="float32"), np.array([99, 7, 50], dtype="int64"))
    allowed = {99, 7, 50}
    exact = sf.scoped_search(idx, [[0.]], 1, allowed, strategy="exact")
    assert exact == [(1., 7)]
    subset = sf.scoped_search(idx, [[0.]], 1, allowed, strategy="subset")
    assert subset[0][0] == 1. and subset[0][1] in allowed


def _store():
    idx = faiss.IndexFlatL2(2)
    idx.add(np.array([[1., 0.], [0., 1.]], dtype="float32"))
    documents = {"a": SimpleNamespace(page_content="allowed text", metadata={"source_stem": "doc_a", "chunk_id": 1}),
                 "b": SimpleNamespace(page_content="private text", metadata={"source_stem": "private_b", "chunk_id": 2})}
    class Store:
        def search(self, identifier):
            return documents[identifier]
    return SimpleNamespace(index=idx, index_to_docstore_id={0: "a", 1: "b"}, docstore=Store(),
                           _embed_query=lambda q: [1., 0.], _normalize_L2=False), documents


def test_live_metadata_filter_excludes_missing_and_deleted_rows():
    vs, docs = _store()
    assert set(sf.lc_allowed_positions(vs, lambda s: s == "doc_a")) == {0}
    docs["a"].metadata.pop("source_stem")
    assert sf.lc_allowed_positions(vs, lambda s: s == "doc_a") == {}
    del vs.index_to_docstore_id[0]
    assert sf.lc_allowed_positions(vs, lambda s: s == "doc_a") == {}


def test_lc_alias_and_empty_allowed_scope():
    vs, _ = _store()
    norms, bases = hybrid._selected_stem_aliases(["Doc A"])
    assert len(HybridRetriever._scoped_lc_pairs(vs, "synthetic", 1, norms, bases)) == 1
    norms, bases = hybrid._selected_stem_aliases(["nonexistent"])
    assert HybridRetriever._scoped_lc_pairs(vs, "synthetic", 1, norms, bases) == []


def test_concurrent_index_reference_replacement_keeps_captured_snapshot(monkeypatch):
    old, _ = _store()
    new, _ = _store()
    entered, release = Event(), Event()
    actual = sf.scoped_search
    def paused(index, *args, **kwargs):
        entered.set()
        assert release.wait(3)
        assert index is old.index
        return actual(index, *args, **kwargs)
    monkeypatch.setattr(sf, "scoped_search", paused)
    current = [old]
    norms, bases = hybrid._selected_stem_aliases(["doc_a"])
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(HybridRetriever._scoped_lc_pairs, current[0], "synthetic", 1, norms, bases)
        try:
            assert entered.wait(3)
            current[0] = new
        finally:
            release.set()
        pairs = future.result(3)
    assert pairs[0][0].page_content == "allowed text"


def test_final_lc_chunk_mapping_must_not_cross_scope(tmp_path, monkeypatch):
    """PR300-MAPPING-01: LC metadata says allowed but legacy by-ID map says private."""
    from app.domains.vectorstore import store
    vs, _ = _store()
    retriever = HybridRetriever(index_path=tmp_path / "unused.faiss", meta_path=tmp_path / "unused.json")
    private = RetrievedChunk(chunk_id=1, text="synthetic private payload", video_stem="private_b")
    retriever._chunks = [private]
    retriever._by_id = {1: private}
    monkeypatch.setattr(retriever, "_ensure_loaded", lambda: None)
    monkeypatch.setattr(hybrid, "_use_lc_vector_store", lambda: True)
    monkeypatch.setattr(store, "load_vectorstore", lambda **kwargs: vs)
    monkeypatch.setenv("SKIP_MODEL_LOAD", "0")
    result = retriever.retrieve_faiss_only("synthetic", selected_sources=["doc_a"], top_k=1)
    assert all(row.video_stem == "doc_a" for row in result), [(row.video_stem, row.text) for row in result]
