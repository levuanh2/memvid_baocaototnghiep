"""Isolated evaluation through the compiled production query graph."""
from __future__ import annotations

import contextlib
import logging
import os
import shutil
import tempfile
import threading
import time
import uuid
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from langgraph.checkpoint.memory import MemorySaver

from evaluation.trace import QueryTrace
from app.domains.auth.query_scope import build_query_scope


# Round 3 PR-R3-04: os.environ and shared.config are process-wide. Two evaluations in
# one process used to interleave their flag sets; they now run one at a time. Store paths
# no longer need the lock: they are overridden per context (read_only_index_override).
_RUN_LOCK = threading.RLock()  # re-entrant: a callback may call run() on the same thread


def _raise_on_graph_failure(out: Any) -> None:
    """A rejected or failed graph run is an invalid evaluation, never a retrieval miss.

    EVAL-GRAPH-AUTH-01: an auth rejection (401/403, scope_status INVALID_SCOPE) used to
    come back as an empty trace that the runner scored as zero recall and published as
    official aggregates. Raising here makes the runner mark the run INVALID. Messages
    are fixed codes: graph payloads may contain document text.
    """
    if not isinstance(out, dict):
        raise RuntimeError("graph evaluation returned no state")
    payload = out.get("payload") if isinstance(out.get("payload"), dict) else {}
    try:
        status = int(out.get("status_code") or 200)
    except (TypeError, ValueError):
        status = 500
    if status in (401, 403) or payload.get("scope_status") == "INVALID_SCOPE":
        raise PermissionError(f"graph evaluation rejected by authorization (status {status})")
    if out.get("error") or out.get("cancelled") or status >= 400:
        raise RuntimeError(f"graph evaluation ended with a terminal error (status {status})")


class GraphEvaluationAdapter:
    def __init__(self, index_dir: Path, run_dir: Path, *, retriever: Any = None,
                 generator: Callable[..., str] | None = None,
                 memory_answer: Callable[..., Any] | None = None):
        self.index_dir = Path(index_dir)
        self.run_dir = Path(run_dir)
        self.retriever = retriever
        self.generator = generator
        self.memory_answer = memory_answer
        self.events: list[tuple] = []
        self.jobs: list[tuple] = []
        self.tokens: list[tuple] = []

    def run(self, query: dict, cfg: dict, trace: QueryTrace) -> QueryTrace:
        if cfg.get("memory_tree", {}).get("enabled") and self.memory_answer is None:
            raise ValueError("graph evaluation requires an isolated memory_answer callback")
        mode = cfg.get("retrieval", {}).get("mode", "hybrid")
        if mode != "hybrid":
            # The production graph only does hybrid retrieval; a bm25/faiss arm through it
            # would silently measure hybrid (review agy P2-2a).
            raise ValueError(f"graph pipeline supports retrieval.mode=hybrid only, got {mode}")
        generator = self.generator
        if generator is None:
            from app.clients.llm_factory import summarize_results
            generator = summarize_results

        flags = {
            "USE_LC_QA_CHAIN": "0", "USE_LC_ENSEMBLE": "0", "QUERY_STREAM_TOKENS": "0",
            # CLI runs load BE/.env, which turns the LangChain vector store on; it keeps a
            # process-wide cache of production paths (review agy P2-1a).
            "USE_LC_VECTOR_STORE": "0",
            "EVAL_ENABLED": "false", "RAG_EVIDENCE_SET": "1",
            "HITL_ENABLED": "1" if cfg.get("hitl", {}).get("enabled") else "0",
            "CRAG_ENABLED": "1" if cfg.get("crag", {}).get("enabled") else "0",
            "NLI_ENABLED": "1" if cfg.get("nli", {}).get("enabled") else "0",
            "RERANK_ENABLED": "1" if cfg.get("rerank", {}).get("enabled") else "0",
            "INCLUDE_CHUNK_SOURCE_TAGS": "1" if cfg.get("source_tags", False) else "0",
            "HYBRID_TOP_K": str(cfg.get("retrieval", {}).get("top_k", 4)),
            "RERANK_TOP_N": str(cfg.get("rerank", {}).get("top_n", 4)),
            # Forward the arm's thresholds, not whatever the host env has (review agy P2-2a).
            "NLI_CONTRADICTION_THRESHOLD": str(cfg.get("nli", {}).get("threshold", 0.6)),
            "NLI_MAX_PAIRS": str(cfg.get("nli", {}).get("max_pairs", 3)),
            "CRAG_RELEVANCE_THRESHOLD": str(cfg.get("crag", {}).get("correct_threshold", 0.25)),
            "CRAG_WRONG_FLOOR": str(cfg.get("crag", {}).get("wrong_floor", 0.1)),
            "CRAG_REWRITE_MAX": str(cfg.get("crag", {}).get("rewrite_max", 2)),
            "SKIP_MODEL_LOAD": "1" if self.retriever is not None else os.getenv("SKIP_MODEL_LOAD", "0"),
        }
        with _RUN_LOCK:
            return self._run_locked(query, cfg, trace, flags, generator)

    def _run_locked(self, query: dict, cfg: dict, trace: QueryTrace, flags: dict,
                    generator: Callable[..., str]) -> QueryTrace:
        from app.graphs.query_graph import build_query_graph
        from shared import config as shared_config

        old = {key: os.environ.get(key) for key in flags}
        private_index = None
        override = contextlib.ExitStack()
        try:
            os.environ.update(flags)  # inside try: always restored (review agy Nit-1)
            shared_config.reload()
            data_dir = Path(tempfile.mkdtemp(prefix="graph-eval-", dir=self.run_dir))
            retriever = self.retriever
            if retriever is None:
                # HybridRetriever reads chunk_text_store through vectorstore's module-level
                # INDEX_DIR. Give it a private copy rather than opening a production path or
                # creating chunks.sqlite beside the frozen evaluation index.
                private_index = data_dir / "index"
                private_index.mkdir()
                for name in ("index.json", "index.faiss", "chunks.sqlite"):
                    src = self.index_dir / name
                    if src.is_file():
                        shutil.copyfile(src, private_index / name)
                from app.domains.vectorstore import store
                # Context-local and read-only: other threads keep the production paths,
                # and any write into the index refuses to run (PR-R3-04).
                override.enter_context(store.read_only_index_override(private_index))
                from app.domains.retrieval.hybrid import HybridRetriever
                retriever = HybridRetriever(index_path=private_index / "index.faiss",
                                            meta_path=private_index / "index.json")
            cache_metrics = defaultdict(int)
            cache = SimpleNamespace(METRICS=cache_metrics, logger=logging.getLogger(__name__),
                                    is_standalone_question=lambda q: True)
            saver = MemorySaver()
            graph = build_query_graph(
                data_dir=data_dir,
                jobs_update=lambda job_id, **kw: self.jobs.append((job_id, kw)),
                make_cache_key=lambda q, sources, memory, filters=None, cache_scope="public":
                    f"eval:{uuid.uuid4().hex}",
                get_cached=lambda key: None, set_cached=lambda key, value: None,
                check_sources_status=lambda sources: {}, get_source_status_by_stem=lambda source: None,
                summarize_results=generator,
                query_with_memory_tree=self.memory_answer or (lambda *args, **kwargs: None),
                retriever=retriever, da_huy=None,
                log_sink=lambda *args: self.events.append(args),
                retrieval_cache_get=lambda *args: None,
                retrieval_cache_put=lambda *args: None,
                checkpointer_factory=lambda path: saver,
                cache_facade=cache,
                usage_context_factory=lambda value: None,
                token_sink=lambda *args: self.tokens.append(args),
                # EVAL-GRAPH-AUTH-01: this isolated graph searches a frozen evaluation
                # index with a public scope, so auth is off for THIS instance only. The
                # process-wide AUTH_PROTECT_APP_APIS is never read or changed here, so
                # production graphs in the same process keep enforcing it.
                auth_required=False,
            )
            sources = list(query.get("selected_sources") or [])
            # Same factory as the /query route (PR-R3-02). Evaluation has no user, so
            # the scope is public; it is still built once here, never inside the graph.
            scope = build_query_scope(user_id=None, raw_sources=sources, resolved_sources=sources,
                                      auth_protected=False).to_dict()
            state = {
                "job_id": uuid.uuid4().hex, "session_id": "", "conversation_history": [],
                "q": query["query"], "selected_sources": sources,
                "use_memory_tree": bool(cfg.get("memory_tree", {}).get("enabled")),
                "authorized_scope": scope, "category": None, "language": None,
                "retrieved_chunks": [], "retrieved_sources": [], "context": "", "answer": "",
                "retry_count": 0, "low_confidence": False, "progress": 0,
                "current_node": "Queued", "error": None, "usage_context": None,
            }
            graph_cfg = {"configurable": {"thread_id": uuid.uuid4().hex}}
            started = time.perf_counter()
            out = graph.invoke(state, config=graph_cfg)
            if cfg.get("hitl", {}).get("enabled"):
                out = graph.get_state(graph_cfg).values
                trace.hitl = {"state": "awaiting_real_human_review", "reviewer_action": None}
            _raise_on_graph_failure(out)
            trace.timing_ms["total"] = (time.perf_counter() - started) * 1000
            trace.effective_query = out.get("rewritten_query") or query["query"]
            trace.selected_sources = sources
            trace.runtime_path = out.get("runtime_path") or "full_retrieval"
            ids = list(out.get("retrieved_chunk_ids") or [])
            # Memory answers may carry non-numeric ids; keep them rather than crash (P2-2b).
            trace.final_evidence_ids = [int(cid) if str(cid).isdigit() else cid for cid in ids]
            trace.context_ids = list(trace.final_evidence_ids)
            trace.source_ids = list(out.get("retrieved_sources") or [])
            trace.system_answer = str((out.get("payload") or {}).get("answer") or "")
            trace.rerank_status = out.get("rerank_status")
            trace.evidence_set = out.get("evidence_set")
            return trace
        finally:
            override.close()
            if private_index is not None:
                from app.domains.vectorstore import chunk_text_store
                # Close only the handle on the private copy; production handles stay open.
                chunk_text_store.reset_cache(private_index)
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            shared_config.reload()
