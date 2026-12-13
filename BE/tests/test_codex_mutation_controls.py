"""In-memory mutants demonstrate that important assertions actually kill a defect."""
import pytest


def test_source_alignment_assertion_kills_unpermuted_stems(monkeypatch):
    from app.graphs import query_graph as graph
    state = {"retrieved_chunks": ["a", "b"], "retrieved_chunk_ids": [1, 2],
             "retrieved_stems": ["source_a", "source_b"], "rerank_scores": []}
    original = graph._project_parallel
    def assert_invariant(project):
        result = project(state, [1, 0])
        assert list(zip(result["retrieved_chunks"], result["retrieved_stems"])) == [("b", "source_b"), ("a", "source_a")]
    assert_invariant(original)
    def mutant(state, order):
        return {**original(state, order), "retrieved_stems": state["retrieved_stems"]}
    monkeypatch.setattr(graph, "_project_parallel", mutant)
    with pytest.raises(AssertionError):
        assert_invariant(graph._project_parallel)


def test_cache_generation_assertion_kills_disabled_check(client, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main.llm_cache, "semantic_store", lambda *a: None)
    value = {"payload": {"answer": "synthetic stale answer"}}
    key = main._make_query_cache_key("mutation fixture", ["a"], False)
    main.invalidate_query_caches("codex_mutation_fixture")
    main._set_cached_query(key, value)
    assert key not in main._query_cache
    monkeypatch.setattr(main, "_cache_key_is_current", lambda key: True)
    try:
        main._set_cached_query(key, value)
        with pytest.raises(AssertionError):
            assert key not in main._query_cache
    finally:
        with main._query_cache_lock:
            main._query_cache.pop(key, None)


from tests._codex_offline import codex_offline_network  # noqa: F401, E402
