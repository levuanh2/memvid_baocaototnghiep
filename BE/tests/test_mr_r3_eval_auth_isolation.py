"""EVAL-GRAPH-AUTH-01: graph evaluation is isolated from the host auth policy.

The evaluation adapter builds a public AuthorizedScope. Before the fix its graph read
the process-wide AUTH_PROTECT_APP_APIS, so on an auth-protected host the graph rejected
its own scope (403 / INVALID_SCOPE) and the runner scored the empty trace as a retrieval
miss and published official aggregates. Now:

- the auth policy is injected per graph instance (``build_query_graph(auth_required=)``);
  the adapter passes False for its own graph and never touches the env var;
- a 401/403, INVALID_SCOPE or terminal graph error raises in the adapter, so the runner
  marks the run INVALID, exits nonzero and writes no aggregate files.

All tests are offline: stub retriever and generator, no sockets.
"""
from __future__ import annotations

import json
import os
import socket
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from evaluation.metrics import RETRIEVAL_METRIC_VERSION
from evaluation.trace import QueryTrace
from tests._qg_build import StubChunk, StubRetriever, base_env, build, init_state, run


@pytest.fixture(autouse=True)
def _offline_and_env_restored(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("EVAL-GRAPH-AUTH-01 tests forbid network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    # The runner writes os.environ directly (INDEX_DIR, EVALUATION_MODE, ...).
    snapshot = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(snapshot)
    import shared.config as cfg
    cfg.reload()


def _adapter(tmp_path, seen=None):
    from evaluation.graph_adapter import GraphEvaluationAdapter

    class EnvSpyRetriever(StubRetriever):
        def retrieve(self, q, **kwargs):
            if seen is not None:
                seen.append(os.environ.get("AUTH_PROTECT_APP_APIS"))
            return super().retrieve(q, **kwargs)

    return GraphEvaluationAdapter(
        tmp_path, tmp_path,
        retriever=EnvSpyRetriever([StubChunk("synthetic fact", "a", 1)]),
        generator=lambda *a, **k: "synthetic answer")


def _query():
    return {"query": "synthetic question", "selected_sources": ["a"]}


def _cfg():
    return {"retrieval": {"mode": "hybrid", "top_k": 4}}


def _trace():
    return QueryTrace("fixture", "run", "q1", "synthetic question")


# ---- the adapter no longer depends on the host auth policy -------------------------

def test_auth_env_off_evaluation_gets_evidence(tmp_path, monkeypatch):
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="false")
    trace = _adapter(tmp_path).run(_query(), _cfg(), _trace())
    assert trace.final_evidence_ids == [1]
    assert trace.system_answer == "synthetic answer"


@pytest.mark.parametrize("value", ["true", "1", "on"])
def test_auth_env_on_evaluation_still_gets_evidence_and_env_stays_on(tmp_path, monkeypatch, value):
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS=value)
    seen: list = []
    trace = _adapter(tmp_path, seen).run(_query(), _cfg(), _trace())
    assert trace.final_evidence_ids == [1]
    assert trace.system_answer == "synthetic answer"
    assert seen == [value]                        # during the run
    assert os.environ["AUTH_PROTECT_APP_APIS"] == value   # after the run


def test_adapter_passes_instance_policy_not_env(tmp_path, monkeypatch):
    from app.graphs import query_graph

    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="true")
    real = query_graph.build_query_graph
    seen_kwargs: list = []

    def spy(**kwargs):
        seen_kwargs.append(kwargs.get("auth_required", "missing"))
        return real(**kwargs)

    monkeypatch.setattr(query_graph, "build_query_graph", spy)
    _adapter(tmp_path).run(_query(), _cfg(), _trace())
    assert seen_kwargs == [False]


def test_protected_graph_rejects_public_scope_while_evaluation_runs(tmp_path, monkeypatch):
    """Concurrency control: evaluation must not switch auth off for other graphs."""
    from app.domains.auth.query_scope import build_query_scope
    from app.graphs import query_graph

    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="true")
    protected_graph, _ = build()          # production-style: no auth_required argument
    public_scope = build_query_scope(user_id=None, raw_sources=["a"], resolved_sources=["a"],
                                     auth_protected=False).to_dict()
    real = query_graph.build_query_graph
    entered, release = threading.Event(), threading.Event()

    def paused_factory(**kwargs):
        graph = real(**kwargs)

        class Paused:
            def invoke(self, *args, **kw):
                entered.set()
                assert release.wait(10)
                return graph.invoke(*args, **kw)

            def get_state(self, *args, **kw):
                return graph.get_state(*args, **kw)

        return Paused()

    monkeypatch.setattr(query_graph, "build_query_graph", paused_factory)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_adapter(tmp_path).run, _query(), _cfg(), _trace())
        try:
            assert entered.wait(10)
            assert os.environ["AUTH_PROTECT_APP_APIS"] == "true"
            rejected = run(protected_graph,
                           init_state("synthetic request", selected_sources=["a"],
                                      authorized_scope=public_scope),
                           thread_id="concurrent-protected")
            assert rejected["status_code"] == 403
            assert rejected["payload"]["scope_status"] == "INVALID_SCOPE"
            assert rejected["retrieved_chunk_ids"] == []
        finally:
            release.set()
        trace = future.result(timeout=10)
    assert trace.final_evidence_ids == [1]
    assert os.environ["AUTH_PROTECT_APP_APIS"] == "true"


# ---- build_query_graph(auth_required=...) ------------------------------------------

def _public_state():
    from app.domains.auth.query_scope import build_query_scope

    scope = build_query_scope(user_id=None, raw_sources=["doc"], resolved_sources=["doc"],
                              auth_protected=False).to_dict()
    return init_state("python testing fixtures", selected_sources=["doc"], authorized_scope=scope)


def test_default_policy_still_reads_env_per_request(monkeypatch):
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="false")
    graph, _ = build()
    assert run(graph, _public_state(), "env-off")["status_code"] == 200
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "true")
    out = run(graph, _public_state(), "env-on")
    assert out["status_code"] == 403 and out["payload"]["scope_status"] == "INVALID_SCOPE"


def test_explicit_true_policy_rejects_even_with_env_off(monkeypatch):
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="false")
    graph, _ = build(auth_required=True)
    out = run(graph, _public_state(), "forced-on")
    assert out["status_code"] == 403 and out["payload"]["scope_status"] == "INVALID_SCOPE"


def test_callable_policy_is_read_per_request(monkeypatch):
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="true")
    flag = {"on": False}
    graph, _ = build(auth_required=lambda: flag["on"])
    assert run(graph, _public_state(), "c-off")["status_code"] == 200
    flag["on"] = True
    assert run(graph, _public_state(), "c-on")["status_code"] == 403


def test_explicit_false_policy_keeps_user_scope_checks(monkeypatch):
    """Auth off for the instance does not relax a user-keyed request (cache_scope)."""
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="false")
    graph, _ = build(auth_required=False)
    state = _public_state()
    state["cache_scope"] = "user-1"
    out = run(graph, state, "user-keyed")
    assert out["status_code"] == 403


def test_invalid_policy_type_is_refused(monkeypatch):
    base_env(monkeypatch)
    with pytest.raises(TypeError):
        build(auth_required="false")


# ---- the runner treats a rejected graph as an invalid run --------------------------

def _runner_fixture(tmp_path, monkeypatch, auth_env="false"):
    from evaluation import graph_adapter, reproducibility, runner

    base_env(monkeypatch, AUTH_PROTECT_APP_APIS=auth_env)
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    (dataset / "dataset_manifest.json").write_text(json.dumps({"status": "frozen"}), encoding="utf-8")
    q = {"query_id": "q1", "query": "synthetic question", "split": "test",
         "selected_sources": ["a"], "gold_evidence_chunk_ids": [1]}
    (dataset / "queries.jsonl").write_text(json.dumps(q) + "\n", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    config = tmp_path / "config.yaml"
    config.write_text("\n".join([
        "schema_version: memvid-evaluation-config-v1", "experiment_id: E_auth_isolation",
        "split: test", f"index_dir: {index.as_posix()}", "representation_id: R1",
        "retrieval: {mode: hybrid, candidate_k: 2, top_k: 1}",
        "rerank: {enabled: false, top_n: 1}", "nli: {enabled: false}",
        "crag: {enabled: false}", "memory_tree: {enabled: false}",
        "cache: {semantic_answer: false, retrieval: false}", "hitl: {enabled: false}",
    ]), encoding="utf-8")
    monkeypatch.setattr(runner, "run", runner._run_worker)  # injected in-process worker fixture
    monkeypatch.setattr(runner, "check_preflight", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(reproducibility, "run_manifest", lambda **k: {
        "config": k["config"], "retrieval_metric_version": RETRIEVAL_METRIC_VERSION,
    })
    real = graph_adapter.GraphEvaluationAdapter

    def isolated(index_dir, run_dir):
        return real(index_dir, run_dir,
                    retriever=StubRetriever([StubChunk("synthetic evidence", "a", 1)]),
                    generator=lambda *a, **k: "synthetic answer")

    monkeypatch.setattr(graph_adapter, "GraphEvaluationAdapter", isolated)
    return runner, config, dataset, tmp_path / "reports"


def _main(runner, config, dataset, reports, run_id):
    rc = runner.main(["run", "--pipeline", "graph", "--config", str(config),
                      "--dataset", str(dataset), "--reports-root", str(reports),
                      "--run-id", run_id])
    return rc, reports / "runs" / run_id


def _assert_invalid(rc, root):
    assert rc != 0
    assert json.loads((root / "run_status.json").read_text())["status"] == "INVALID"
    assert not (root / "aggregate.json").exists()
    assert not (root / "aggregate_metrics.json").exists()
    assert not (root / "retrieval.jsonl").exists()   # nothing was scored


@pytest.mark.parametrize("auth_env", ["false", "true"])
def test_runner_positive_control_publishes_real_recall(tmp_path, monkeypatch, auth_env):
    runner, config, dataset, reports = _runner_fixture(tmp_path, monkeypatch, auth_env)
    rc, root = _main(runner, config, dataset, reports, f"ok-{auth_env}")
    assert rc == 0
    assert json.loads((root / "run_status.json").read_text())["status"] == "SUCCESS"
    aggregate = json.loads((root / "aggregate.json").read_text())
    assert aggregate["n_scored"] == 1
    recall = [v for k, v in aggregate.items() if k.startswith("recall")]
    assert recall and all(v["mean"] == 1.0 for v in recall)
    assert os.environ["AUTH_PROTECT_APP_APIS"] == auth_env


@pytest.mark.parametrize("out", [
    {"payload": {"error": "x", "scope_status": "INVALID_SCOPE"}, "status_code": 403,
     "done": True, "runtime_path": "invalid_scope"},
    {"payload": {"error": "x"}, "status_code": 401, "done": True},
    {"payload": {"answer": None, "scope_status": "INVALID_SCOPE"}, "status_code": 200, "done": True},
    {"payload": {"error": "x"}, "status_code": 500, "error": "boom", "current_node": "ErrorHandler"},
    {"payload": {"answer": None, "cancelled": True}, "status_code": 499, "cancelled": True},
], ids=["403-invalid-scope", "401", "invalid-scope-200", "terminal-500", "cancelled-499"])
def test_runner_rejected_graph_is_invalid_without_aggregates(tmp_path, monkeypatch, out):
    from app.graphs import query_graph

    runner, config, dataset, reports = _runner_fixture(tmp_path, monkeypatch)

    class RejectedGraph:
        def invoke(self, *args, **kwargs):
            return dict(out)

    monkeypatch.setattr(query_graph, "build_query_graph", lambda **kwargs: RejectedGraph())
    rc, root = _main(runner, config, dataset, reports, "rejected")
    _assert_invalid(rc, root)
    summary = json.loads((root / "error_summary.json").read_text())
    expected = "PermissionError" if out.get("status_code") in (401, 403) or \
        out["payload"].get("scope_status") == "INVALID_SCOPE" else "RuntimeError"
    assert [e["type"] for e in summary["errors"]] == [expected]


def test_runner_raised_permission_error_is_invalid_without_aggregates(tmp_path, monkeypatch):
    from evaluation import graph_adapter

    runner, config, dataset, reports = _runner_fixture(tmp_path, monkeypatch)

    class RaisesPermission:
        def run(self, *args, **kwargs):
            raise PermissionError("synthetic authorization failure")

    monkeypatch.setattr(graph_adapter, "GraphEvaluationAdapter", lambda *args: RaisesPermission())
    rc, root = _main(runner, config, dataset, reports, "raised")
    _assert_invalid(rc, root)


def test_rejection_error_message_carries_no_payload_text(tmp_path, monkeypatch):
    from evaluation.graph_adapter import _raise_on_graph_failure

    secret = "document text that must never be logged"
    with pytest.raises(PermissionError) as exc:
        _raise_on_graph_failure({"status_code": 403, "payload": {"error": secret}})
    assert secret not in str(exc.value)
    with pytest.raises(RuntimeError) as exc:
        _raise_on_graph_failure({"status_code": 500, "error": secret, "payload": {"error": secret}})
    assert secret not in str(exc.value)
    _raise_on_graph_failure({"status_code": 200, "payload": {"answer": "ok"}, "error": None})
