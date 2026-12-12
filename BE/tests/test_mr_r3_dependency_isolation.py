"""Round 3 PR-R3-04 — evaluation never touches production dependencies.

Negative controls rebuild the pre-Round-3 behaviour (process-wide store path mutation,
module-object cache default) and show that the same tests detect it.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

import pytest

from app.domains.cache import llm_cache
from app.domains.retrieval.hybrid import HybridRetriever
from app.domains.vectorstore import chunk_text_store, store
from app.graphs import query_graph as qg
from evaluation import graph_adapter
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


def _write_index(d: Path, text: str, stem: str = "doc") -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.json").write_text(json.dumps({"1": {"text": text, "source_stem": stem}}),
                                  encoding="utf-8")
    return d


def _snapshot(d: Path) -> dict:
    out = {}
    for p in sorted(d.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(d))] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
    return out


@pytest.fixture()
def prod_index(tmp_path, monkeypatch):
    """A stand-in production index directory with its own chunks.sqlite."""
    prod = _write_index(tmp_path / "prod-index", "production text", "prod_doc")
    monkeypatch.setattr(store, "INDEX_DIR", prod)
    monkeypatch.setattr(store, "META_PATH", str(prod / "index.json"))
    monkeypatch.setattr(store, "INDEX_PATH", str(prod / "index.faiss"))
    chunk_text_store.reset_cache()
    chunk_text_store.put_many([(1, "production text")])
    yield prod
    chunk_text_store.reset_cache()


def _run_eval_with_probe(tmp_path, probe, name="frozen"):
    """Run a real-retriever evaluation; `probe` is called inside the graph's retrieve."""
    index = _write_index(tmp_path / name, f"{name} text", f"{name}_doc")
    run_dir = tmp_path / f"run-{name}"
    run_dir.mkdir()
    return index, run_dir, GraphEvaluationAdapter(index, run_dir, generator=lambda *a, **k: "answer")


def _patch_retrieve(monkeypatch, probe):
    def retrieve(self, query, **kw):
        probe(self)
        return []
    monkeypatch.setattr(HybridRetriever, "retrieve", retrieve)


def test_concurrent_production_reader_keeps_production_paths(tmp_path, monkeypatch, prod_index):
    base_env(monkeypatch)
    inside, release = threading.Event(), threading.Event()
    seen = {}

    def probe(_r):
        seen["eval_db"] = chunk_text_store._db_path()
        seen["eval_meta"] = store.load_meta()
        inside.set()
        release.wait(5)

    _patch_retrieve(monkeypatch, probe)
    index, run_dir, adapter = _run_eval_with_probe(tmp_path, probe)
    t = threading.Thread(target=lambda: adapter.run(
        {"query": "q", "selected_sources": ["frozen_doc"]}, _cfg(), _trace()))
    t.start()
    assert inside.wait(5)
    # A "production request" on another thread while the evaluation is paused mid-graph.
    prod_db = chunk_text_store._db_path()
    prod_meta = store.load_meta()
    prod_text = chunk_text_store.get_text(1)
    release.set()
    t.join(5)
    assert str(run_dir) in seen["eval_db"] and seen["eval_meta"]["1"]["text"] == "frozen text"
    assert prod_db == str(prod_index / "chunks.sqlite")
    assert prod_meta["1"]["text"] == "production text"
    assert prod_text == "production text"


def test_negative_control_global_mutation_leaks_to_other_threads(tmp_path, monkeypatch, prod_index):
    """The pre-Round-3 approach (mutate store globals) is caught by the same probe."""
    import contextlib

    @contextlib.contextmanager
    def old_style(index_dir):
        saved = (store.INDEX_DIR, store.META_PATH)
        store.INDEX_DIR, store.META_PATH = Path(index_dir), str(Path(index_dir) / "index.json")
        try:
            yield Path(index_dir)
        finally:
            store.INDEX_DIR, store.META_PATH = saved

    monkeypatch.setattr(store, "read_only_index_override", old_style)
    base_env(monkeypatch)
    inside, release = threading.Event(), threading.Event()
    _patch_retrieve(monkeypatch, lambda _r: (inside.set(), release.wait(5)))
    index, run_dir, adapter = _run_eval_with_probe(tmp_path, None)
    t = threading.Thread(target=lambda: adapter.run(
        {"query": "q", "selected_sources": ["frozen_doc"]}, _cfg(), _trace()))
    t.start()
    assert inside.wait(5)
    leaked = chunk_text_store._db_path()
    release.set()
    t.join(5)
    assert str(run_dir) in leaked  # the other thread read the evaluation copy


def test_production_index_files_unchanged(tmp_path, monkeypatch, prod_index):
    base_env(monkeypatch)
    chunk_text_store.reset_cache()
    before = _snapshot(prod_index)
    _patch_retrieve(monkeypatch, lambda r: r._ensure_loaded())
    index, run_dir, adapter = _run_eval_with_probe(tmp_path, None)
    frozen_before = _snapshot(index)
    for _ in range(2):
        adapter.run({"query": "q", "selected_sources": ["frozen_doc"]}, _cfg(), _trace())
    assert _snapshot(prod_index) == before
    assert _snapshot(index) == frozen_before  # the frozen evaluation index is copied, not opened
    assert not any(str(run_dir) in p for p in chunk_text_store.open_paths())


def test_writes_refused_under_override(tmp_path):
    d = _write_index(tmp_path / "ro", "x")
    with store.read_only_index_override(d):
        with pytest.raises(RuntimeError):
            chunk_text_store.put_many([(9, "y")])
        with pytest.raises(RuntimeError):
            store._save_meta({"9": {"text": "y"}})
    assert json.loads((d / "index.json").read_text(encoding="utf-8")) == {"1": {"text": "x", "source_stem": "doc"}}


def test_two_concurrent_evaluations_get_their_own_index(tmp_path, monkeypatch, prod_index):
    base_env(monkeypatch)
    seen = {}

    def probe(r):
        seen.setdefault(threading.current_thread().name, []).append(
            (store.load_meta()["1"]["text"], os.environ.get("USE_LC_VECTOR_STORE")))

    _patch_retrieve(monkeypatch, probe)
    adapters = {}
    for name in ("alpha", "beta"):
        adapters[name] = _run_eval_with_probe(tmp_path, None, name)[2]
    threads = [threading.Thread(name=n, target=lambda n=n: [adapters[n].run(
        {"query": "q", "selected_sources": [f"{n}_doc"]}, _cfg(), _trace()) for _ in range(5)])
        for n in adapters]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert seen["alpha"] == [("alpha text", "0")] * 5
    assert seen["beta"] == [("beta text", "0")] * 5


def test_runs_are_serialized(tmp_path, monkeypatch):
    base_env(monkeypatch)
    active, overlap = {"n": 0}, {"max": 0}
    lock = threading.Lock()

    def gen(*a, **k):
        with lock:
            active["n"] += 1
            overlap["max"] = max(overlap["max"], active["n"])
        threading.Event().wait(0.05)
        with lock:
            active["n"] -= 1
        return "answer"

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    ad = GraphEvaluationAdapter(tmp_path, run_dir, retriever=StubRetriever([StubChunk("t", "doc", 1)]),
                                generator=gen)
    ts = [threading.Thread(target=lambda: ad.run({"query": "q", "selected_sources": ["doc"]},
                                                 _cfg(), _trace())) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    assert overlap["max"] == 1
    assert graph_adapter._RUN_LOCK.locked() is False


def test_cache_facade_default_is_late_bound(monkeypatch):
    base_env(monkeypatch)
    g, _ = build()

    class Metrics(dict):
        def __missing__(self, k):
            return 0

    m = Metrics()
    monkeypatch.setattr(llm_cache, "METRICS", m)
    run(g, init_state("một câu hỏi độc lập rõ ràng", conversation_history=[{"role": "user", "content": "x"}]))
    assert sum(m.values()) > 0  # the graph built earlier used the patched module attribute


def test_negative_control_module_default_is_frozen(monkeypatch):
    """A module-object default captured at build time ignores a later rebinding."""
    captured = llm_cache

    class Fake:
        METRICS = {}

    monkeypatch.setattr(qg, "llm_cache", Fake)
    assert qg._LateBoundCacheFacade().METRICS is Fake.METRICS
    assert captured.METRICS is not Fake.METRICS
