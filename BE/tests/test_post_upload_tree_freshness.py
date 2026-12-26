"""Synthetic index_ready chunk retrieval followed by an optional tree-only write."""
import pytest

from tests.test_mr_r3_evidence_gate_delivery import (
    _wait_for_query_workers,
    query_workers,  # noqa: F401 (pytest fixture)
)


class _KnownTreeOnlyFalseRefusal(AssertionError):
    """Only the exact stale response may be recorded as an expected failure."""


_TREE_ONLY_XFAIL = pytest.mark.xfail(
    strict=True,
    raises=_KnownTreeOnlyFalseRefusal,
    reason="Tree-only publication changes invalidate an unchanged chunk proof",
)


@pytest.fixture(autouse=True)
def isolated_epoch(monkeypatch):
    from app.domains.cache import llm_cache

    # Keep the real version and local epoch algorithms. A full CI suite may
    # configure Redis or leave an injected client and process-local counters.
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setattr(llm_cache.redis_client, "_injected", False)
    monkeypatch.setattr(llm_cache, "_local_busy", 0)
    monkeypatch.setattr(llm_cache, "_local_global_epoch", 0)
    monkeypatch.setattr(llm_cache, "_local_scope_epochs", {})
    monkeypatch.setattr(llm_cache, "_redis_bump_pending", False)
    assert llm_cache.redis_client.get_redis() is None


@pytest.mark.parametrize("build_tree", [False, pytest.param(True, marks=_TREE_ONLY_XFAIL)])
def test_index_ready_chunk_publication(tmp_path, monkeypatch, build_tree):
    from app.domains.cache import llm_cache
    from app.graphs import evidence_gate as gate
    from shared.interfaces.rag import AuthorizedScope

    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    monkeypatch.setenv("INDEX_DIR", str(tmp_path))
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path))
    (tmp_path / "index.json").write_text('{"chunks":[]}')
    scope = AuthorizedScope.from_authorized("owner", ["fixture"], all_sources=False,
                                            auth_protected=True)
    epoch = llm_cache.read_epoch("owner")
    assert epoch is not None
    state = {"authorized_scope": scope.to_dict(), "cache_scope": "owner",
             "retrieved_chunks": ["[Nguồn: fixture, đoạn 5]\nMột."],
             "retrieved_chunk_ids": [5], "retrieved_stems": ["fixture"],
             "retrieved_sources": ["fixture"], "use_memory_tree": False,
             "index_version_at_retrieval": llm_cache.data_version("owner")}
    if build_tree:
        (tmp_path / "memory_trees.json").write_text('[{"source":"fixture"}]')
    assert epoch == llm_cache.read_epoch("owner")
    _, verdict = gate.publishable_payload(
        {"answer": "Một (Nguồn: fixture, đoạn 5)."}, state, auth_enabled=True,
        live_index_version=lambda: llm_cache.data_version("owner"))
    status = 200 if verdict.status == gate.VERIFIED_PROVENANCE else gate.blocked_publication(verdict.status)[1]
    if build_tree and status == 409 and verdict.status == gate.STALE_EVIDENCE:
        raise _KnownTreeOnlyFalseRefusal(str(verdict))
    assert status == 200, verdict



@pytest.mark.parametrize("change, expected", [
    ("none", 200),
    pytest.param("tree", 200, marks=_TREE_ONLY_XFAIL),
    pytest.param("tree_after", 200, marks=_TREE_ONLY_XFAIL),
    ("index", 409),
    ("epoch", 409), ("revoke", 403), ("tree_index", 409), ("tree_epoch", 409),
])
def test_index_ready_query(client, monkeypatch, tmp_path, query_workers, change, expected):
    import app.main as be
    from tests import _qg_build as qb
    from app.domains.cache import llm_cache

    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE="1")
    monkeypatch.setenv("INDEX_DIR", str(tmp_path))
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path))
    (tmp_path / "index.json").write_text('{"chunks":[]}')
    from app.domains.auth import tokens, users_store
    owner = "fixture-owner"
    user = {"user_id": owner, "token_version": 1}
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "1")
    monkeypatch.setattr(users_store, "get_by_id", {owner: user}.get)
    monkeypatch.setattr(be, "owned_stems", lambda uid: {"doc_a"} if uid == owner else set())
    monkeypatch.setattr(be, "_load_source_registry", lambda: {
        "doc": {"source_stem": "doc_a", "user_id": owner, "status": "index_ready"}})
    headers = {"Authorization": f"Bearer {tokens.make_token(user)}"}
    epoch = llm_cache.read_epoch(owner)
    assert epoch is not None
    completed = []

    def summarize(*args, **kwargs):
        if change in ("tree", "tree_index", "tree_epoch"):
            (tmp_path / "memory_trees.json").write_text('[{"source":"doc_a"}]')
        if change in ("index", "tree_index"):
            (tmp_path / "index.json").write_text('{"chunks":[5]}')
        if change in ("epoch", "tree_epoch"):
            llm_cache.bump_epoch(owner)
        completed.append(True)
        return "Một (Nguồn: doc_a, đoạn 5)."

    graph, cache = qb.build(retriever_chunks=[qb.StubChunk("Một.", "doc_a", 5)],
                            check_sources_status=lambda sources: {"doc_a": "index_ready"},
                            summarize=summarize)
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    response = client.post("/query", headers=headers, json={"q": "nội dung chính là gì?", "sources": ["doc_a"],
                                           "use_memory_tree": False})
    assert response.status_code == 202, response.get_json()
    jid = response.get_json()["job_id"]
    _wait_for_query_workers(query_workers)
    data = client.get(f"/query-status/{jid}", headers=headers).get_json()
    assert completed == [True], data
    assert not cache
    if change not in ("epoch", "tree_epoch"):
        assert epoch == llm_cache.read_epoch(owner)
    if change in ("tree_after", "revoke"):
        assert data["result"]["status"] == 200, data
        if change == "tree_after":
            (tmp_path / "memory_trees.json").write_text('[{"source":"doc_a"}]')
        else:
            monkeypatch.setattr(be, "owned_stems", lambda uid: set())
        data = client.get(f"/query-status/{jid}", headers=headers).get_json()
    result = data["result"]
    if (change in ("tree", "tree_after") and result["status"] == 409
            and result["payload"].get("evidence_status") == "STALE_EVIDENCE"
            and not result["payload"].get("answer")):
        raise _KnownTreeOnlyFalseRefusal(change)
    assert result["status"] == expected, data
    if expected == 200:
        assert data["result"]["payload"]["answer"] == "Một."
    else:
        assert not data["result"]["payload"].get("answer")

