"""Round 3 PR-R3-10 — node_logs root cause and the local opt-in query trace.

Part A proves where the query graph's node log goes and when it stays empty:
- the production composition (main.py -> wiring.build_graphs -> build_query_graph) passes
  no ``log_sink``, so the default late-bound ``log_node_event`` writes ``LOG_DB_PATH``;
- every graph run writes at least ``CheckSources``; a broken log file makes the run FAIL
  (loud), only ``flush_llm_count`` swallows the error;
- every query job thread writes an ``LLMCalls`` row, even with 0 calls;
- a request rejected before the job thread writes nothing, and rows older than
  ``LOG_RETENTION_DAYS`` are deleted.
So an empty ``node_logs`` means: no query job thread ran inside the retention window (or
the reader opened another file). It is not a broken sink.

Part B covers ``app.graphs.local_trace`` (RAG_LOCAL_TRACE=1): off by default, record
fields per runtime path, and a redaction test with a distinctive marker.
"""
from __future__ import annotations

import ast
import json
import logging
import sqlite3
import time
from pathlib import Path

import pytest

from app.domains.auth import query_scope as qs
from app.graphs import local_trace as lt
from app.graphs import logger as lg
from shared.interfaces.rag import AuthorizedScope
from tests import _qg_build as qb

BE_ROOT = Path(__file__).resolve().parents[1]
GRAPH_NODES = ["CheckSources", "CacheLookup", "RetrieveFAISS", "ContextBuilder",
               "GenerateAnswer", "Finalize"]


def _rows(db: Path, job_id: str | None = None) -> list[tuple]:
    if not db.is_file():
        return []
    conn = sqlite3.connect(str(db))
    try:
        if not conn.execute("SELECT name FROM sqlite_master WHERE name='node_logs'").fetchall():
            return []
        sql, args = "SELECT job_id, node, status, metadata FROM node_logs", ()
        if job_id is not None:
            sql, args = sql + " WHERE job_id=?", (job_id,)
        return conn.execute(sql + " ORDER BY id", args).fetchall()
    finally:
        conn.close()


@pytest.fixture()
def log_db(tmp_path, monkeypatch):
    data_dir = tmp_path / "app"
    data_dir.mkdir()
    db = data_dir / "memory" / "logs.sqlite"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("LOG_DB_PATH", str(db))
    return db


@pytest.fixture()
def no_trace(monkeypatch):
    monkeypatch.delenv(lt.ENV_FLAG, raising=False)
    monkeypatch.delenv(lt.ENV_PATH, raising=False)


# =========================== Part A: node_logs root cause ===============================

def test_main_composition_passes_no_log_sink():
    """main.py builds the graphs through wiring.build_graphs with no log_sink and no
    query_deps, so production uses build_query_graph's default sink."""
    tree = ast.parse((BE_ROOT / "app" / "main.py").read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "_build_graphs"]
    assert len(calls) == 1
    kws = {k.arg for k in calls[0].keywords}
    assert "log_sink" not in kws and "query_deps" not in kws

    wiring = ast.parse((BE_ROOT / "app" / "wiring.py").read_text(encoding="utf-8"))
    bq = [n for n in ast.walk(wiring) if isinstance(n, ast.Call)
          and isinstance(n.func, ast.Name) and n.func.id == "build_query_graph"]
    assert len(bq) == 1 and "log_sink" not in {k.arg for k in bq[0].keywords if k.arg}


def test_wiring_graph_writes_node_logs_through_default_sink(monkeypatch, log_db, no_trace):
    """Same chain as production, executed: wiring.build_graphs -> build_query_graph ->
    default sink -> log_node_event -> LOG_DB_PATH. The DATA_DIR fallback file stays absent."""
    from app.wiring import build_graphs

    qb.base_env(monkeypatch)
    stub = lambda *a, **k: None  # noqa: E731
    g = build_graphs(
        data_dir=Path(log_db).parent.parent, index_meta_path=Path(log_db).parent / "meta.json",
        update_source_status=stub, extract_text=stub, split_text=stub, append_to_index=stub,
        build_memory_tree_for_sources=stub, jobs_update=None,
        make_cache_key=lambda q, s, m, f=None, cs="public": f"ck::{cs}::{q}",
        get_cached=lambda k: None, set_cached=lambda k, v: None,
        check_sources_status=lambda s: {}, get_source_status_by_stem=lambda s: None,
        summarize_results=lambda *a, **k: "generated answer",
        query_with_memory_tree=stub, retriever=qb.StubRetriever([qb.StubChunk("text", "doc", 1)]),
        collect_mindmap_input=lambda *a, **k: {}, mindmap_pipeline=None, persist_mindmap=stub,
    )
    assert g.query is not None and g.query_build_error is None
    # The production graph requires a route-built scope (SEC-04 S5): the auth-off
    # legacy corpus scope, as /query builds it with nothing picked.
    corpus = AuthorizedScope.from_authorized(None, [], all_sources=True, auth_protected=False).to_dict()
    out = qb.run(g.query, qb.init_state("q", job_id="wired-1", authorized_scope=corpus,
                                        cache_scope="public"), thread_id="wired-1")
    assert out["status_code"] == 200
    assert [r[1] for r in _rows(log_db, "wired-1")] == GRAPH_NODES
    assert not (Path(log_db).parent.parent / "logs.sqlite").exists()


def test_every_graph_run_writes_check_sources_even_when_it_short_circuits(monkeypatch, log_db, no_trace):
    qb.base_env(monkeypatch)
    g, _ = qb.build()
    empty = AuthorizedScope.from_authorized("A", [], all_sources=False, auth_protected=True).to_dict()
    qb.run(g, qb.init_state("q", job_id="empty-1", authorized_scope=empty, cache_scope="A",
                            selected_sources=[qs.NO_OWNED_SOURCES_SENTINEL]), thread_id="empty-1")
    assert [r[1] for r in _rows(log_db, "empty-1")] == ["CheckSources", "Finalize"]


def test_broken_log_file_fails_the_query_loudly_but_flush_is_silent(monkeypatch, tmp_path, no_trace):
    """A write failure cannot leave node_logs silently empty for graph runs: the run raises.
    Only flush_llm_count (the per-job LLMCalls row) swallows it."""
    bad = tmp_path / "is_a_dir"
    bad.mkdir()
    monkeypatch.setenv("LOG_DB_PATH", str(bad))
    qb.base_env(monkeypatch)
    g, _ = qb.build()
    with pytest.raises(sqlite3.OperationalError):
        qb.run(g, qb.init_state("q", job_id="bad-1"), thread_id="bad-1")
    lg.flush_llm_count("bad-2", {"calls": 3})  # returns normally, nothing written


def test_every_job_thread_writes_llmcalls_even_with_zero_calls(log_db):
    """process_query_job always calls flush_llm_count in finally, also for a
    single-flight cache serve that never reaches the graph."""
    lg.flush_llm_count("sf-1", lg.begin_llm_count())
    assert _rows(log_db, "sf-1") == [("sf-1", "LLMCalls", "ok", '{"llm_calls": 0}')]


def test_pre_thread_rejection_writes_no_rows(client, log_db):
    r = client.post("/query", json={"q": "   ", "sources": []})
    assert r.status_code == 400
    assert _rows(log_db) == []


def test_retention_deletes_rows_older_than_the_window(log_db):
    lg.log_node_event("old-1", "CheckSources", "ok", 1.0)
    conn = sqlite3.connect(str(log_db))
    conn.execute("UPDATE node_logs SET ts = datetime('now', '-8 days')")
    conn.commit()
    conn.close()
    assert lg.cleanup_old_node_logs(retention_days=7) == 1
    assert _rows(log_db) == []


# =========================== Part B: local trace ========================================

@pytest.fixture()
def trace_file(tmp_path, monkeypatch, log_db):
    p = tmp_path / "trace" / "rag.jsonl"
    monkeypatch.setenv(lt.ENV_FLAG, "1")
    monkeypatch.setenv(lt.ENV_PATH, str(p))
    monkeypatch.setenv(lt.ENV_SALT, "test-salt")
    return p


def _records(p: Path) -> list[dict]:
    if not p.is_file():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_trace_is_off_by_default(monkeypatch, tmp_path, log_db, no_trace):
    qb.base_env(monkeypatch)
    g, _ = qb.build()
    assert not isinstance(g, lt.TracedGraph)
    qb.run(g, qb.init_state("q"), thread_id="off-1")
    assert list(tmp_path.rglob("*.jsonl")) == []


def test_trace_needs_a_local_path(monkeypatch, log_db, no_trace):
    monkeypatch.setenv(lt.ENV_FLAG, "1")
    assert lt.enabled() is False
    monkeypatch.setenv(lt.ENV_PATH, "https://collector.example/ingest")
    assert lt.enabled() is False


def test_trace_full_retrieval_record(monkeypatch, trace_file, log_db):
    qb.base_env(monkeypatch)

    class CountingRetriever(qb.StubRetriever):
        def retrieve(self, q, **kw):
            lt.note_provider_call("embedding")
            return super().retrieve(q, **kw)

    def summarize(*a, **k):
        lg.note_llm_call()
        return "generated answer"

    g, _ = qb.build(retriever=CountingRetriever([qb.StubChunk("a", "doc", 1),
                                                  qb.StubChunk("b", "doc", 2)]),
                    summarize=summarize)
    assert isinstance(g, lt.TracedGraph)
    out = qb.run(g, qb.init_state("q", job_id="full-1"), thread_id="full-1")
    assert out["status_code"] == 200
    [rec] = _records(trace_file)
    assert rec["schema"] == lt.SCHEMA and rec["runtime_path"] == "full_retrieval"
    assert rec["status_code"] == 200 and rec["evidence_count"] == 2
    assert rec["job"] == lt.job_hash("full-1") and rec["job"] != "full-1"
    names = [n["node"] for n in rec["nodes"]]
    for node in GRAPH_NODES:
        assert node in names
    assert all(isinstance(n["ms"], float) and n["status"] == "ok" for n in rec["nodes"])
    assert rec["cache"] == {"answer": "miss", "retrieval": "miss", "layer": None}
    assert rec["provider_calls"] == {"llm": 1, "embedding": 1, "embedding_cache_hit": 0, "rerank": 0}
    assert rec["rerank"]["status"] == "not_run"
    assert rec["scope"] == {"status": "OK", "invalid_scope_count": 0, "reason": None}
    assert rec["fallback_codes"] == [] and rec["timeouts"] == [] and rec["cancelled"] is False
    assert isinstance(rec["app_version"], str) and rec["app_version"]
    # node_logs still written exactly as without the trace
    assert [r[1] for r in _rows(log_db, "full-1")] == GRAPH_NODES


def test_trace_answer_cache_hit(monkeypatch, trace_file):
    qb.base_env(monkeypatch)
    g, _ = qb.build()
    qb.run(g, qb.init_state("same q", job_id="c-1"), thread_id="c-1")
    qb.run(g, qb.init_state("same q", job_id="c-2"), thread_id="c-2")
    first, second = _records(trace_file)
    assert first["cache"]["answer"] == "miss"
    assert second["runtime_path"] == "cache"
    assert second["cache"] == {"answer": "hit", "retrieval": "not_reached", "layer": "answer_cache"}
    assert second["provider_calls"]["llm"] == 0


def test_trace_retrieval_cache_hit(monkeypatch, trace_file):
    qb.base_env(monkeypatch)
    g, _ = qb.build(retrieval_cache_get=lambda *a, **k: [qb.StubChunk("cached", "doc", 4)])
    qb.run(g, qb.init_state("q", job_id="rc-1"), thread_id="rc-1")
    [rec] = _records(trace_file)
    assert rec["cache"] == {"answer": "miss", "retrieval": "hit", "layer": "retrieval_cache"}


def test_trace_invalid_scope_and_empty_scope(monkeypatch, trace_file):
    qb.base_env(monkeypatch)
    g, _ = qb.build()
    scope_a = AuthorizedScope.from_authorized("A", ["doc_a1"], all_sources=False,
                                              auth_protected=True).to_dict()
    out = qb.run(g, qb.init_state("q", job_id="s-1", authorized_scope=scope_a, cache_scope="A",
                                  selected_sources=["doc_b1"]), thread_id="s-1")
    assert out["status_code"] == 403
    empty = AuthorizedScope.from_authorized("A", [], all_sources=False, auth_protected=True).to_dict()
    qb.run(g, qb.init_state("q", job_id="s-2", authorized_scope=empty, cache_scope="A",
                            selected_sources=[qs.NO_OWNED_SOURCES_SENTINEL]), thread_id="s-2")
    bad, emp = _records(trace_file)
    assert bad["runtime_path"] == "invalid_scope" and bad["status_code"] == 403
    assert bad["scope"] == {"status": "INVALID_SCOPE", "invalid_scope_count": 1,
                            "reason": qs.SCOPE_SOURCE_OUTSIDE}
    assert bad["provider_calls"]["embedding"] == 0 and bad["cache"]["answer"] == "not_reached"
    assert emp["runtime_path"] == "empty_scope" and emp["scope"]["status"] == "EMPTY_SCOPE"


def test_trace_rerank_status_and_counts(monkeypatch, trace_file):
    from app.domains.retrieval import rerank

    qb.base_env(monkeypatch, RERANK_ENABLED="1")
    monkeypatch.setattr(rerank, "warmup", lambda: None)
    monkeypatch.setattr(rerank, "rerank_texts_with_status",
                        lambda q, texts, top_n=None, **k: ([(1, 3.0), (0, 1.0)][:top_n or 2],
                                                           rerank.RERANK_APPLIED, rerank.SCORE_LOGIT))
    chunks = [qb.StubChunk(f"t{i}", "doc", i) for i in range(3)]
    g, _ = qb.build(retriever_chunks=chunks)
    qb.run(g, qb.init_state("q", job_id="rr-1"), thread_id="rr-1")
    [rec] = _records(trace_file)
    assert rec["rerank"]["status"] == "applied"
    assert rec["rerank"]["candidates"] == 3 and rec["rerank"]["kept"] == 2
    assert rec["provider_calls"]["rerank"] == 1
    assert "RerankDocuments" in [n["node"] for n in rec["nodes"]]


def test_trace_memory_tree_timeout(monkeypatch, trace_file):
    qb.base_env(monkeypatch, MEMORY_TREE_TIMEOUT_SEC="1")

    def slow(*a, **k):
        time.sleep(1.6)
        return None

    g, _ = qb.build(find_memory_candidates=slow, answer_from_memory=lambda *a, **k: None)
    qb.run(g, qb.init_state("q", job_id="to-1", use_memory_tree=True), thread_id="to-1")
    [rec] = _records(trace_file)
    assert rec["timeouts"] == ["RetrieveMemory"]
    assert "retrievememory_timeout" in rec["fallback_codes"]
    assert rec["runtime_path"] == "full_retrieval"


def test_trace_memory_tree_answer_path(monkeypatch, trace_file):
    qb.base_env(monkeypatch)
    cand = {"route": "memory", "route_reason": "high_similarity", "query_type": "factoid",
            "best_similarity": 0.91}
    g, _ = qb.build(find_memory_candidates=lambda *a, **k: cand,
                    answer_from_memory=lambda *a, **k: {"answer": "from tree",
                                                        "evidence": [], "evidence_chunk_ids": [7]})
    qb.run(g, qb.init_state("q", job_id="mt-1", use_memory_tree=True), thread_id="mt-1")
    [rec] = _records(trace_file)
    assert rec["runtime_path"] == "memory_tree"


def test_trace_cancel(monkeypatch, trace_file):
    qb.base_env(monkeypatch)
    g, _ = qb.build(da_huy=lambda jid: True)
    out = qb.run(g, qb.init_state("q", job_id="cx-1"), thread_id="cx-1")
    assert out["status_code"] == 499
    [rec] = _records(trace_file)
    assert rec["runtime_path"] == "cancelled" and rec["cancelled"] is True
    assert rec["cancelled_at"] == "CheckSources"


def test_trace_error_node_and_exception(monkeypatch, trace_file, tmp_path):
    qb.base_env(monkeypatch)

    class Boom(qb.StubRetriever):
        def retrieve(self, q, **kw):
            raise RuntimeError("index exploded")

    g, _ = qb.build(retriever=Boom([]))
    out = qb.run(g, qb.init_state("q", job_id="e-1"), thread_id="e-1")
    assert out["status_code"] == 500
    # A log sink failure escapes invoke: the trace still records the run, by class name.
    bad = tmp_path / "dir_not_db"
    bad.mkdir()
    monkeypatch.setenv("LOG_DB_PATH", str(bad))
    g2, _ = qb.build()
    with pytest.raises(sqlite3.OperationalError):
        qb.run(g2, qb.init_state("q", job_id="e-2"), thread_id="e-2")
    node_err, exc = _records(trace_file)
    assert node_err["runtime_path"] == "error" and "retrievefaiss_error" in node_err["fallback_codes"]
    assert exc["runtime_path"] == "error" and exc["error_type"] == "OperationalError"


def test_trace_single_flight_pre_graph_record(trace_file):
    lt.record_pre_graph("sf-9", "single_flight_cache")
    [rec] = _records(trace_file)
    assert rec["runtime_path"] == "single_flight_cache"
    assert rec["cache"]["layer"] == "single_flight" and rec["nodes"] == []


def test_trace_write_failure_never_breaks_the_query(monkeypatch, tmp_path, log_db):
    target = tmp_path / "trace_is_dir"
    target.mkdir()
    monkeypatch.setenv(lt.ENV_FLAG, "1")
    monkeypatch.setenv(lt.ENV_PATH, str(target))
    qb.base_env(monkeypatch)
    g, _ = qb.build()
    out = qb.run(g, qb.init_state("q", job_id="wf-1"), thread_id="wf-1")
    assert out["status_code"] == 200


# --------------------------------------------------------------- redaction

MARKER = "zqxmarker7731"
MARKER_TEXT = f"Câu hỏi bí mật {MARKER} về tài liệu"


def test_redaction_marker_never_reaches_trace_or_tracer_logs(monkeypatch, tmp_path, caplog, log_db):
    """The marker is put in the question, the rewritten question, chunk text, stems, the
    answer, the job id, the user id, the session and an exception message. It must not
    appear in the trace file or in anything the tracer logs, on any path."""
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv(lt.ENV_FLAG, "1")
    monkeypatch.setenv(lt.ENV_PATH, str(trace))
    caplog.set_level(logging.DEBUG, logger=lt.__name__)
    qb.base_env(monkeypatch)
    stem = f"{MARKER}_file"
    user = f"user_{MARKER}"
    chunks = [qb.StubChunk(f"đoạn văn {MARKER} số {i}", stem, i) for i in range(2)]
    g, _ = qb.build(retriever_chunks=chunks, summarize=lambda *a, **k: f"answer {MARKER}")

    # 1) full retrieval under a user scope, 2) answer-cache hit, 3) invalid scope
    st = qb.user_state(MARKER_TEXT, user, stem, job_id=f"job-{MARKER}-1",
                       session_id=MARKER, standalone_question=MARKER_TEXT)
    qb.run(g, st, thread_id="r1")
    qb.run(g, {**st, "job_id": f"job-{MARKER}-2"}, thread_id="r2")
    bad = qb.user_state(MARKER_TEXT, user, stem, job_id=f"job-{MARKER}-3",
                        selected_sources=[f"other_{MARKER}"])
    qb.run(g, bad, thread_id="r3")

    # 4) a retriever error whose message carries the marker
    class Boom(qb.StubRetriever):
        def retrieve(self, q, **kw):
            raise ValueError(f"cannot read {MARKER} chunk {q}")

    g2, _ = qb.build(retriever=Boom([]))
    qb.run(g2, qb.user_state(MARKER_TEXT, user, stem, job_id=f"job-{MARKER}-4"), thread_id="r4")

    # 5) an exception escaping invoke, and a tracer write failure warning
    lt._warned.clear()
    bad_dir = tmp_path / f"logs_{MARKER}"
    bad_dir.mkdir()
    monkeypatch.setenv("LOG_DB_PATH", str(bad_dir))
    g3, _ = qb.build()
    with pytest.raises(sqlite3.OperationalError):
        qb.run(g3, qb.user_state(MARKER_TEXT, user, stem, job_id=f"job-{MARKER}-5"), thread_id="r5")
    trace_dir = tmp_path / "trace_dir"
    trace_dir.mkdir()
    monkeypatch.setenv(lt.ENV_PATH, str(trace_dir))
    lt.write_record({"x": 1})

    text = trace.read_text(encoding="utf-8")
    recs = _records(trace)
    assert [r["runtime_path"] for r in recs] == ["full_retrieval", "cache", "invalid_scope",
                                                  "error", "error"]
    assert MARKER not in text and MARKER.upper() not in text.upper()
    assert "bí mật" not in text and "đoạn văn" not in text
    tracer_logs = "\n".join(r.getMessage() for r in caplog.records if r.name == lt.__name__)
    assert any("trace write failed" in r.getMessage() for r in caplog.records if r.name == lt.__name__)
    assert MARKER not in tracer_logs


def test_node_logs_normal_path_holds_no_raw_text(monkeypatch, log_db, no_trace):
    qb.base_env(monkeypatch)
    chunks = [qb.StubChunk(f"đoạn văn {MARKER}", f"{MARKER}_file", 1)]
    g, _ = qb.build(retriever_chunks=chunks, summarize=lambda *a, **k: f"answer {MARKER}")
    qb.run(g, qb.user_state(MARKER_TEXT, "u1", f"{MARKER}_file", job_id="nl-1"), thread_id="nl-1")
    rows = _rows(log_db, "nl-1")
    assert rows and all(MARKER not in (r[3] or "") for r in rows)


def test_node_logs_error_metadata_holds_no_raw_text(monkeypatch, log_db, trace_file, caplog):
    qb.base_env(monkeypatch)
    document = f"{MARKER}_document"
    url = f"https://example.invalid/download?signature={MARKER}_url"
    token = f"{MARKER}_token"

    class Boom(qb.StubRetriever):
        def retrieve(self, q, **kw):
            raise ValueError(f"fixture error: {q}; {document}; {url}; {token}")

    g, _ = qb.build(retriever=Boom([]))
    out = qb.run(g, qb.init_state(MARKER_TEXT, job_id="nl-2"), thread_id="nl-2")
    rows = _rows(log_db, "nl-2")
    assert rows and all(MARKER not in (r[3] or "") for r in rows)
    assert {"error_class": "ValueError"} in [json.loads(r[3]) for r in rows]
    assert MARKER not in trace_file.read_text()
    assert out["status_code"] == 500 and MARKER not in json.dumps(out["payload"])
    assert MARKER not in caplog.text
    assert "stage=RetrieveFAISS error_class=ValueError" in caplog.text


def test_read_node_events_sanitizes_existing_metadata(monkeypatch, log_db):
    lg.log_node_event("old-job", "RetrieveFAISS", "error", 1.0, {"chunks": 2})
    with sqlite3.connect(log_db) as conn:
        conn.execute("UPDATE node_logs SET metadata=?", (
            json.dumps({"error": MARKER, "reason": MARKER, "chunks": 2}),
        ))
    assert lg.read_job_events("old-job")[0]["metadata"] == {"chunks": 2}


def test_trace_allowlist_refuses_secret_looking_like_a_code(trace_file):
    trace = lt._Trace("test", False)
    trace.add_event("RerankDocuments", "ok", 1.0, {
        "backend": MARKER,
        "status": "fallback",
        "candidates": 3,
        "kept": 2,
    })
    lt.write_record(trace.build({"status_code": 200, "error_code": MARKER}, None))
    text = trace_file.read_text()
    assert MARKER not in text
    assert _records(trace_file)[0]["rerank"]["status"] == "fallback"
