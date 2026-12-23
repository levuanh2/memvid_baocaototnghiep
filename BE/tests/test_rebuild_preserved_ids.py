"""Existing-ID rebuilds never allocate fresh IDs; a PG floor must not renumber them."""
import json

import faiss
import numpy as np
import pytest


@pytest.mark.parametrize("use_lc", [False, True])
def test_meta_rebuild_preserves_existing_ids_and_text(tmp_path, monkeypatch, use_lc):
    from langchain_core.embeddings import Embeddings
    from langchain_community.vectorstores import FAISS
    from app.domains.vectorstore import store, chunk_text_store

    class FakeEmbeddings(Embeddings):
        def embed_documents(self, texts):
            return [self.embed_query(text) for text in texts]

        def embed_query(self, text):
            return [1.0, 0.0] if text == "alpha" else [0.0, 1.0]

        def encode(self, texts, **kwargs):
            return np.asarray(self.embed_documents(texts), dtype="float32")

    def unexpected_allocation(*args):
        pytest.fail("existing metadata rebuild must not allocate business IDs")

    emb = FakeEmbeddings()
    monkeypatch.setattr(store, "INDEX_DIR", tmp_path)
    monkeypatch.setattr(store, "INDEX_PATH", str(tmp_path / "index.faiss"))
    monkeypatch.setattr(store, "META_PATH", str(tmp_path / "index.json"))
    monkeypatch.setattr(store, "_skip_faiss_in_ci", lambda: False)
    monkeypatch.setattr(store, "_use_lc_vector_store", lambda: use_lc)
    monkeypatch.setattr(store, "get_embeddings", lambda: emb)
    monkeypatch.setattr(store, "_require_embedding_model", lambda: emb)
    monkeypatch.setattr(store, "embedding_identity", lambda: {})
    monkeypatch.setattr(store, "_next_chunk_id", unexpected_allocation)
    monkeypatch.setattr(store, "_chunk_id_floor", unexpected_allocation)
    monkeypatch.setattr(chunk_text_store, "get_text", lambda cid: None)
    meta = {"42": {"text": "alpha", "source_stem": "a"},
            "7": {"text": "beta", "source_stem": "b"}}

    store.rebuild_chunk_index(meta)
    result = json.loads((tmp_path / "index.json").read_text())
    assert {k: result[k]["text"] for k in result if k.isdigit()} == {
        "42": "alpha", "7": "beta"}
    if use_lc:
        vs = FAISS.load_local(str(tmp_path), emb, allow_dangerous_deserialization=True)
        docs = {d.metadata["chunk_id"]: d.page_content for d in vs.similarity_search("alpha", k=2)}
        assert docs == {42: "alpha", 7: "beta"}
    else:
        index = faiss.read_index(str(tmp_path / "index.faiss"))
        _, ids = index.search(np.asarray([[1., 0.]], dtype="float32"), 2)
        assert ids.tolist() == [[42, 7]]
