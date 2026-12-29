"""Observation only. A/B labels are test oracles, never production provenance."""
import json
import os
import sqlite3

import faiss
import numpy as np
import pytest
from langchain_core.embeddings import Embeddings

from tests.test_mr_r3_evidence_gate_delivery import (
    _wait_for_query_workers,
    query_workers,  # noqa: F401
)
from tests.test_post_upload_tree_freshness import isolated_epoch  # noqa: F401

pytestmark = pytest.mark.usefixtures("isolated_epoch")
_IDS = (5, 6, 7)
_WINNER = {"A": 5, "B": 6}


class _LocalVectors(Embeddings):
    def embed_query(self, text):
        return [1.0, 0.0]

    def embed_documents(self, texts):
        raise AssertionError("vectors are supplied by the fixture")


def _bundle(root, meta, text, dense, lc=False):
    # Same IDs and owner across generations. Metadata, SQL text and vector
    # ranking carry independent markers. Inline text is deliberately distinct.
    rows = {i: {"category": meta, "source_stem": "doc_a", "chunk_id": i,
                "text": f"inline {meta}"} for i in _IDS}
    (root / "index.json").write_text(json.dumps(rows), encoding="utf-8")
    db = sqlite3.connect(root / "chunks.sqlite")
    try:
        db.execute("CREATE TABLE chunks (chunk_id INTEGER PRIMARY KEY, text TEXT)")
        db.executemany("INSERT INTO chunks VALUES (?, ?)", [
            (i, f"sql {text} " + ("needle" if i == _WINNER[text] else "other"))
            for i in _IDS])
        db.commit()
    finally:
        db.close()
    _dense(root, rows, dense, lc)


def _dense(root, rows, dense, lc):
    if dense is None:
        return
    vectors = [[1., 0.] if i == _WINNER[dense] else [0., 1.] for i in _IDS]
    if lc:
        from langchain_community.vectorstores import FAISS
        vs = FAISS.from_embeddings(
            [(f"docstore {dense} {i}", v) for i, v in zip(_IDS, vectors)],
            _LocalVectors(), metadatas=list(rows.values()))
        vs.save_local(str(root))
    else:
        index = faiss.IndexIDMap(faiss.IndexFlatL2(2))
        index.add_with_ids(np.array(vectors, dtype="float32"), np.array(_IDS, dtype="int64"))
        faiss.write_index(index, str(root / "index.faiss"))


@pytest.fixture
def observed(tmp_path, monkeypatch):
    from app.domains.retrieval import hybrid
    from app.domains.vectorstore import chunk_text_store, store
    from tests import _qg_build as qb

    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE="1")
    monkeypatch.setenv("INDEX_DIR", str(tmp_path))
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path))
    monkeypatch.setenv("USE_LC_VECTOR_STORE", "0")
    monkeypatch.setattr(store, "INDEX_DIR", tmp_path)
    monkeypatch.setattr(store, "META_PATH", str(tmp_path / "index.json"))
    monkeypatch.setattr(store, "get_embeddings", _LocalVectors)
    monkeypatch.setattr(store, "embedding_identity", lambda: {"embedding_provider": "local"})
    monkeypatch.setattr(hybrid, "encode_query_cached",
                        lambda *args: np.array([[1., 0.]], dtype="float32"))
    # Exercise real retrieval with the local vector fixture only.
    monkeypatch.setenv("SKIP_MODEL_LOAD", "0")
    retriever = hybrid.HybridRetriever(index_path=tmp_path / "index.faiss",
                                       meta_path=tmp_path / "index.json")
    ranks = []
    merge = hybrid._rrf_merge

    def capture(dense, lexical, **kwargs):
        ranks.append((dense[:1], lexical[:1]))
        return merge(dense, lexical, **kwargs)

    monkeypatch.setattr(hybrid, "_rrf_merge", capture)
    try:
        yield retriever, ranks
    finally:
        chunk_text_store.reset_cache(tmp_path)


@pytest.mark.parametrize("meta,text,dense", [
    ("A", "A", "A"), ("B", "B", "B"), ("A", "B", "A"),
    ("B", "A", "B"), ("A", "A", "B"), ("B", "B", None),
])
@pytest.mark.parametrize("lc", [False, True], ids=["legacy", "langchain"])
def test_reader_inputs(tmp_path, monkeypatch, observed, meta, text, dense, lc):
    from app.domains.vectorstore import store

    _bundle(tmp_path, meta, text, dense, lc)
    monkeypatch.setenv("USE_LC_VECTOR_STORE", str(int(lc)))
    retriever, ranks = observed
    # The read-only override keeps LC loading local, including the fixture pickle.
    docs = []
    pairs = retriever._scoped_lc_pairs

    def observe_pairs(*args, **kwargs):
        result = pairs(*args, **kwargs)
        docs.extend(doc.page_content for doc, _ in result)
        return result

    monkeypatch.setattr(retriever, "_scoped_lc_pairs", observe_pairs)
    with store.read_only_index_override(tmp_path):
        chunks = retriever.retrieve("needle", selected_sources=["doc_a"], top_k=3)
    if meta != text or text != dense:
        assert all(c.video_stem == "doc_a" and c.chunk_id in _IDS for c in chunks)
        print("diagnostic", meta, text, dense, ranks, docs[:1], [c.text for c in chunks])
        return
    if lc and dense:
        assert docs[0] == f"docstore {dense} {_WINNER[dense]}"
    else:
        assert not docs
    assert ranks == [([_WINNER[dense]] if dense else [], [_WINNER[text]])]
    assert {c.category for c in chunks} == {meta}
    assert {c.text.split()[0] for c in chunks} == {"sql"}
    assert {c.text.split()[1] for c in chunks} == {text}


@pytest.mark.parametrize("generation", ["A", "B"])
def test_retrieval_cache_round_trip(tmp_path, monkeypatch, observed, generation):
    from app.domains.cache import llm_cache
    from tests.test_llm_cache import FakeRedis

    _bundle(tmp_path, generation, generation, generation)
    redis = FakeRedis()
    monkeypatch.setattr(llm_cache.redis_client, "get_redis", lambda: redis)
    monkeypatch.setattr(llm_cache, "_RETRIEVAL_ENABLED", True)
    retriever, ranks = observed
    version = llm_cache.data_version("owner")
    assert version is not None
    key = ("needle", ["doc_a"], 3, None, None)
    assert llm_cache.retrieval_get(*key, "owner", version) is None
    chunks = retriever.retrieve("needle", selected_sources=["doc_a"], top_k=3)
    llm_cache.retrieval_put(*key, chunks, "owner", version)
    hit = llm_cache.retrieval_get(*key, "owner", version)
    assert hit == chunks and hit[0].text == f"sql {generation} needle"
    assert ranks == [([_WINNER[generation]], [_WINNER[generation]])]
    llm_cache.bump_epoch("owner")
    assert llm_cache.retrieval_get(*key, "owner", version) is None


def test_observe_channel_visibility(tmp_path, observed, record_property):
    from app.domains.cache import llm_cache

    _bundle(tmp_path, "A", "A", None)
    retriever, ranks = observed
    version = llm_cache.data_version("owner")
    assert version is not None
    lexical = retriever.retrieve("needle", selected_sources=["doc_a"], top_k=3)
    _dense(tmp_path, {}, "A", False)
    both = retriever.retrieve("needle", selected_sources=["doc_a"], top_k=3)
    assert ranks == [([], [5]), ([5], [5])]
    assert lexical and both
    print("channel visibility", lexical == both, llm_cache.data_version("owner") == version)
    record_property("same_chunks", lexical == both)
    record_property("same_token", llm_cache.data_version("owner") == version)


@pytest.mark.parametrize("generation", ["A", "B"])
def test_query_stable_generation(client, monkeypatch, tmp_path, query_workers, observed, generation):
    import app.main as be
    from app.domains.auth import tokens, users_store
    from tests import _qg_build as qb

    _bundle(tmp_path, generation, generation, generation)
    retriever, ranks = observed
    owner = "fixture-owner"
    user = {"user_id": owner, "token_version": 1}
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "1")
    monkeypatch.setattr(users_store, "get_by_id", {owner: user}.get)
    monkeypatch.setattr(be, "owned_stems", lambda uid: {"doc_a"} if uid == owner else set())
    monkeypatch.setattr(be, "_load_source_registry", lambda: {
        "doc": {"source_stem": "doc_a", "user_id": owner, "status": "index_ready"}})
    headers = {"Authorization": f"Bearer {tokens.make_token(user)}"}
    winner = _WINNER[generation]
    graph, cache = qb.build(
        retriever=retriever, check_sources_status=lambda sources: {"doc_a": "index_ready"},
        summarize=lambda *a, **k: f"Một (Nguồn: doc_a, đoạn {winner}).")
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    response = client.post("/query", headers=headers, json={
        "q": "needle", "sources": ["doc_a"], "use_memory_tree": False})
    assert response.status_code == 202, response.get_json()
    jid = response.get_json()["job_id"]
    _wait_for_query_workers(query_workers)
    data = client.get(f"/query-status/{jid}", headers=headers).get_json()
    assert ranks == [([winner], [winner])]
    assert not cache
    assert data["result"]["status"] == 200, data
    assert data["result"]["payload"]["answer_citations"] == [
        {"stem": "doc_a", "chunk_id": str(winner)}]


@pytest.mark.skipif(os.name != "posix", reason="rename over an open SQLite file requires POSIX")
def test_observe_sqlite_handle_refresh(tmp_path, observed, record_property):
    """Use fresh retrievers to isolate the connection cache from BM25 memoization."""
    from app.domains.cache import llm_cache
    from app.domains.retrieval.hybrid import HybridRetriever
    from app.domains.vectorstore import chunk_text_store, store

    _bundle(tmp_path, "A", "A", "A")
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    _bundle(incoming, "B", "B", "B")
    _, ranks = observed

    def read():
        reader = HybridRetriever(index_path=tmp_path / "index.faiss",
                                 meta_path=tmp_path / "index.json")
        return {c.text.split()[1] for c in reader.retrieve(
            "needle", selected_sources=["doc_a"], top_k=3)}

    with store.read_only_index_override(tmp_path):
        assert read() == {"A"}
        for name in ("index.faiss", "index.json", "chunks.sqlite"):
            (incoming / name).replace(tmp_path / name)
        version = llm_cache.data_version("owner")
        assert version is not None
        record_property("before_reopen", sorted(read()))
        chunk_text_store.reset_cache(tmp_path)
        assert read() == {"B"}
        record_property("same_token", llm_cache.data_version("owner") == version)
    print("SQLite refresh", ranks, llm_cache.data_version("owner") == version)
    record_property("channel_winners", ranks)
    assert ranks[0] == ([5], [5]) and ranks[-1] == ([6], [6])
