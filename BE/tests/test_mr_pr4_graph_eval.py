"""Offline graph-evaluation isolation, parity, defaults, and runner preflight."""
from __future__ import annotations

import inspect
import json
import sys
import types

import pytest

from app.domains.cache import llm_cache
from app.domains.usage import UsageReservationContext
from app.graphs import query_graph as qg
from app.graphs.logger import log_node_event
from app.graphs.sqlite_checkpointer import sqlite_saver_from_path
from evaluation.graph_adapter import GraphEvaluationAdapter
from evaluation.trace import QueryTrace
from tests._qg_build import StubChunk, StubRetriever, base_env, build, init_state, run


def _cfg():
    return {"retrieval": {"top_k": 4}, "rerank": {"enabled": False},
            "nli": {"enabled": False}, "crag": {"enabled": False},
            "hitl": {"enabled": False}, "memory_tree": {"enabled": False},
            "source_tags": False}


def _trace():
    return QueryTrace("exp", "run", "q1", "question")


def test_graph_adapter_touches_no_production_store(tmp_path, monkeypatch):
    base_env(monkeypatch)
    touched = []

    def forbidden(*args, **kwargs):
        touched.append(True)
        raise AssertionError("production store touched")

    monkeypatch.setattr(qg, "log_node_event", forbidden)
    monkeypatch.setattr(qg, "sqlite_saver_from_path", forbidden)
    monkeypatch.setattr(llm_cache, "retrieval_get", forbidden)
    monkeypatch.setattr(llm_cache, "retrieval_put", forbidden)
    monkeypatch.setattr(UsageReservationContext, "from_dict", forbidden)
    fake_main = types.ModuleType("app.main")
    fake_main._query_cache = {"sentinel": "unchanged"}
    monkeypatch.setitem(sys.modules, "app.main", fake_main)
    from app.domains.jobs import jobs_store
    monkeypatch.setattr(jobs_store, "append_token", forbidden)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    adapter = GraphEvaluationAdapter(tmp_path, run_dir,
                                     retriever=StubRetriever([StubChunk("safe", "doc", 1)]),
                                     generator=lambda *a, **k: "answer")
    for _ in range(2):
        trace = adapter.run({"query": "question", "selected_sources": ["doc"]}, _cfg(), _trace())
        assert trace.final_evidence_ids == [1]
        assert trace.system_answer == "answer"
    assert not touched
    assert fake_main._query_cache == {"sentinel": "unchanged"}
    assert not (tmp_path / "logs.sqlite").exists()
    assert not (tmp_path / "checkpoints.sqlite").exists()
    assert len(adapter.events) > 0 and len(adapter.jobs) > 0


def test_default_retriever_uses_private_index_copy(tmp_path, monkeypatch):
    base_env(monkeypatch)
    index = tmp_path / "frozen-index"
    index.mkdir()
    (index / "index.json").write_text("{}", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in index.iterdir()}
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    adapter = GraphEvaluationAdapter(index, run_dir, generator=lambda *a, **k: "answer")
    adapter.run({"query": "q", "selected_sources": []}, _cfg(), _trace())
    assert {p.name: p.read_bytes() for p in index.iterdir()} == before
    assert (next(run_dir.iterdir()) / "index" / "index.json").exists()


def test_isolation_negative_control_would_hit_global_log(tmp_path, monkeypatch):
    base_env(monkeypatch)
    calls = []
    original = qg.build_query_graph
    defaults = dict(original.__kwdefaults__)
    defaults["log_sink"] = lambda *a: calls.append(a)
    monkeypatch.setattr(original, "__kwdefaults__", defaults)

    def without_isolation(**kwargs):
        kwargs.pop("log_sink")
        return original(**kwargs)

    monkeypatch.setattr(qg, "build_query_graph", without_isolation)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    adapter = GraphEvaluationAdapter(tmp_path, run_dir,
                                     retriever=StubRetriever([StubChunk("x", "doc", 1)]),
                                     generator=lambda *a, **k: "answer")
    adapter.run({"query": "q", "selected_sources": ["doc"]}, _cfg(), _trace())
    assert calls  # removing the injected log sink reaches the production default


def test_graph_adapter_matches_direct_graph(tmp_path, monkeypatch):
    base_env(monkeypatch, RAG_EVIDENCE_SET="1")
    chunks = [StubChunk("first", "doc_a", 1), StubChunk("second", "doc_b", 2)]
    generator = lambda *a, **k: "answer"
    g, _ = build(retriever_chunks=chunks, summarize=generator)
    direct = run(g, init_state("question", selected_sources=["doc_a", "doc_b"]))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    adapter = GraphEvaluationAdapter(tmp_path, run_dir, retriever=StubRetriever(chunks), generator=generator)
    trace = adapter.run({"query": "question", "selected_sources": ["doc_a", "doc_b"]}, _cfg(), _trace())
    assert trace.final_evidence_ids == direct["retrieved_chunk_ids"]
    assert trace.source_ids == direct["retrieved_sources"]
    assert trace.rerank_status == direct.get("rerank_status")
    assert trace.evidence_set["items"][0]["chunk_id"] == "legacy:1"


def test_production_defaults_preserve_dependencies_and_node_set(tmp_path, monkeypatch):
    base_env(monkeypatch)
    sig = inspect.signature(qg.build_query_graph)
    # Defaults are None and resolve to the production globals at CALL time.
    assert sig.parameters["log_sink"].default is None
    assert sig.parameters["retrieval_cache_get"].default is None
    assert sig.parameters["retrieval_cache_put"].default is None
    # Round 3 PR-R3-04: late-bound like log_sink (None -> llm_cache at call time).
    assert sig.parameters["cache_facade"].default is None
    g1, _ = build()
    g2, _ = build(log_sink=log_node_event, retrieval_cache_get=llm_cache.retrieval_get,
                  retrieval_cache_put=llm_cache.retrieval_put, cache_facade=llm_cache,
                  checkpointer_factory=sqlite_saver_from_path)
    assert set(g1.nodes) == set(g2.nodes)
    from app import wiring
    from app.graphs import ingest_graph, mindmap_graph
    captured = {}
    monkeypatch.setattr(ingest_graph, "build_ingest_graph", lambda **kw: object())
    monkeypatch.setattr(mindmap_graph, "build_mindmap_graph", lambda **kw: object())
    monkeypatch.setattr(qg, "build_query_graph", lambda **kw: captured.update(kw) or object())
    noop = lambda *a, **k: None
    wiring.build_graphs(
        data_dir=tmp_path, index_meta_path=tmp_path / "index.json",
        update_source_status=noop, extract_text=noop, split_text=noop,
        append_to_index=noop, build_memory_tree_for_sources=noop, jobs_update=noop,
        make_cache_key=noop, get_cached=noop, set_cached=noop,
        check_sources_status=noop, get_source_status_by_stem=noop,
        summarize_results=noop, query_with_memory_tree=noop,
        collect_mindmap_input=noop, mindmap_pipeline=object(), persist_mindmap=noop,
        retriever=object(),
    )
    assert "log_sink" not in captured and "retrieval_cache_get" not in captured
    assert captured["get_cached"] is noop and captured["summarize_results"] is noop


def test_runner_graph_pipeline_still_requires_preflight(tmp_path, monkeypatch):
    from evaluation import runner
    from evaluation.preflight import PreflightError
    dataset = tmp_path / "dataset"
    index = tmp_path / "index"
    dataset.mkdir()
    index.mkdir()
    (dataset / "queries.jsonl").write_text(json.dumps({"query_id": "q1", "query": "q", "split": "test"}) + "\n")
    config = tmp_path / "cfg.yaml"
    config.write_text("\n".join([
        "schema_version: memvid-evaluation-config-v1", "experiment_id: e", "split: test",
        f"index_dir: {index.as_posix()}", "representation_id: r",
        "retrieval: {mode: hybrid, candidate_k: 2, top_k: 2}",
        "rerank: {enabled: false}", "nli: {enabled: false}", "crag: {enabled: false}",
        "memory_tree: {enabled: false}", "hitl: {enabled: false}",
        "cache: {semantic_answer: false, retrieval: false}",
    ]), encoding="utf-8")
    started = []
    monkeypatch.setattr(GraphEvaluationAdapter, "run", lambda *a, **k: started.append(True))
    monkeypatch.setattr(runner, "run", runner._run_worker)  # injected in-process worker fixture
    monkeypatch.setattr(runner, "check_preflight", lambda *a, **k: (_ for _ in ()).throw(
        PreflightError("NOT_RUN", "blocked")))
    assert runner.main(["run", "--config", str(config), "--dataset", str(dataset),
                        "--reports-root", str(tmp_path / "reports"), "--pipeline", "graph"]) == 2
    assert not started


def test_default_sinks_are_late_bound(monkeypatch):
    """A monkeypatch of the production log/retrieval-cache functions AFTER the graph is
    built must still be honoured, as it was before the DI seam."""
    base_env(monkeypatch)
    g, _ = build(retriever_chunks=[StubChunk("alpha", "doc_alpha", 1)])
    calls = {"log": 0, "get": 0}
    monkeypatch.setattr(qg, "log_node_event", lambda *a, **k: calls.__setitem__("log", calls["log"] + 1))
    monkeypatch.setattr(llm_cache, "retrieval_get", lambda *a, **k: calls.__setitem__("get", calls["get"] + 1))
    run(g, init_state("q"))
    assert calls["log"] > 0


# ---- review agy (46377e19) -----------------------------------------------------

def test_store_paths_env_and_chunk_handle_are_restored(tmp_path, monkeypatch):
    """P2-1: INDEX_PATH, USE_LC_VECTOR_STORE and the chunk_text_store handle must not
    leak from an eval run into the process."""
    import os
    from app.domains.vectorstore import chunk_text_store, store
    base_env(monkeypatch)
    monkeypatch.setenv("USE_LC_VECTOR_STORE", "1")
    before = (store.INDEX_DIR, store.META_PATH, store.INDEX_PATH)
    index = tmp_path / "frozen-index"
    index.mkdir()
    (index / "index.json").write_text("{}", encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    seen = {}

    def gen(*a, **k):
        seen["vs"] = os.environ.get("USE_LC_VECTOR_STORE")
        seen["path"] = str(store.active_index_dir())
        return "answer"

    GraphEvaluationAdapter(index, run_dir, generator=gen).run(
        {"query": "q", "selected_sources": []}, _cfg(), _trace())
    assert (store.INDEX_DIR, store.META_PATH, store.INDEX_PATH) == before
    assert os.environ["USE_LC_VECTOR_STORE"] == "1"
    assert not any(str(run_dir) in p for p in chunk_text_store.open_paths())
    if seen:  # generator runs only when retrieval found something
        assert seen["vs"] == "0" and str(run_dir) in seen["path"]


def test_non_hybrid_mode_is_refused_and_thresholds_forwarded(tmp_path, monkeypatch):
    """P2-2a: a bm25/faiss arm must not silently run hybrid; arm thresholds win."""
    import os
    base_env(monkeypatch)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    adapter = GraphEvaluationAdapter(tmp_path, run_dir, retriever=StubRetriever([StubChunk("s", "doc", 1)]),
                                     generator=lambda *a, **k: os.environ["NLI_MAX_PAIRS"])
    cfg = _cfg()
    cfg["retrieval"] = {**cfg.get("retrieval", {}), "mode": "bm25"}
    with pytest.raises(ValueError):
        adapter.run({"query": "q", "selected_sources": ["doc"]}, cfg, _trace())
    cfg["retrieval"]["mode"] = "hybrid"
    cfg["nli"] = {**cfg.get("nli", {}), "max_pairs": 7}
    trace = adapter.run({"query": "q", "selected_sources": ["doc"]}, cfg, _trace())
    assert trace.system_answer == "7"


def test_non_numeric_evidence_ids_do_not_crash(tmp_path, monkeypatch):
    """P2-2b."""
    base_env(monkeypatch)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    # The adapter keeps non-numeric ids from a successful graph run (e.g. Memory Tree).
    class _Graph:
        def invoke(self, *args, **kwargs):
            return {"status_code": 200, "payload": {"answer": "a"}, "error": None,
                    "retrieved_chunk_ids": ["legacy:x", "7"], "retrieved_sources": ["doc"]}

    monkeypatch.setattr(qg, "build_query_graph", lambda **kwargs: _Graph())
    adapter = GraphEvaluationAdapter(tmp_path, run_dir, retriever=StubRetriever([]),
                                     generator=lambda *a, **k: "a")
    trace = adapter.run({"query": "q", "selected_sources": ["doc"]}, _cfg(), _trace())
    assert trace.final_evidence_ids == ["legacy:x", 7]
    monkeypatch.undo()
    base_env(monkeypatch)
    # The real graph's FAISS node cannot parse such an id and ends in ErrorHandler
    # (status 500). That used to become an empty trace scored as a miss; since
    # EVAL-GRAPH-AUTH-01 it is a terminal error the runner marks INVALID.
    adapter = GraphEvaluationAdapter(tmp_path, run_dir, retriever=StubRetriever([StubChunk("s", "doc", "legacy:x")]),
                                     generator=lambda *a, **k: "a")
    with pytest.raises(RuntimeError, match="terminal error"):
        adapter.run({"query": "q", "selected_sources": ["doc"]}, _cfg(), _trace())
