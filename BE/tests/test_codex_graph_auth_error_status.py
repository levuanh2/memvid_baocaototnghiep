"""Authorization failures are invalid evaluations, never zero-recall quality runs."""
import json

import pytest

from tests._codex_offline import codex_offline_network  # noqa: F401
from tests._qg_build import StubChunk, StubRetriever, base_env
from tests.test_evaluation_integrity import _fixture


def _prepare(tmp_path, monkeypatch):
    from evaluation import graph_adapter
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="false")
    runner, config, dataset, reports = _fixture(tmp_path, monkeypatch, fail=False)
    config.write_text(config.read_text().replace("mode: bm25", "mode: hybrid"))
    real = graph_adapter.GraphEvaluationAdapter
    def isolated(index_dir, run_dir):
        return real(index_dir, run_dir,
                    retriever=StubRetriever([StubChunk("synthetic evidence", "a", 1)]),
                    generator=lambda *a, **k: "synthetic answer")
    monkeypatch.setattr(graph_adapter, "GraphEvaluationAdapter", isolated)
    return runner, config, dataset, reports


@pytest.mark.xfail(strict=True, reason="EVAL-GRAPH-AUTH-01: graph authorization status is not propagated into invalid run")
def test_graph_403_never_publishes_official_aggregate(tmp_path, monkeypatch):
    from app.graphs import query_graph
    runner, config, dataset, reports = _prepare(tmp_path, monkeypatch)
    class RejectedGraph:
        def invoke(self, *args, **kwargs):
            return {"payload": {"error": "synthetic scope rejected", "scope_status": "INVALID_SCOPE"},
                    "status_code": 403, "done": True, "runtime_path": "invalid_scope"}
    monkeypatch.setattr(query_graph, "build_query_graph", lambda **kwargs: RejectedGraph())
    rc = runner.main(["run", "--pipeline", "graph", "--config", str(config), "--dataset", str(dataset),
                      "--reports-root", str(reports), "--run-id", "graph-auth-rejection"])
    root = reports / "runs" / "graph-auth-rejection"
    assert rc != 0
    assert json.loads((root / "run_status.json").read_text())["status"] in {"INVALID", "FAILED"}
    assert not (root / "aggregate.json").exists()
    assert not (root / "aggregate_metrics.json").exists()


def test_raised_authorization_error_negative_control_invalidates_run(tmp_path, monkeypatch):
    from evaluation import graph_adapter
    runner, config, dataset, reports = _prepare(tmp_path, monkeypatch)
    class RaisesPermission:
        def run(self, *args, **kwargs):
            raise PermissionError("synthetic authorization failure")
    monkeypatch.setattr(graph_adapter, "GraphEvaluationAdapter", lambda *args: RaisesPermission())
    rc = runner.main(["run", "--pipeline", "graph", "--config", str(config), "--dataset", str(dataset),
                      "--reports-root", str(reports), "--run-id", "raised-auth-rejection"])
    root = reports / "runs" / "raised-auth-rejection"
    assert rc != 0 and json.loads((root / "run_status.json").read_text())["status"] == "INVALID"
    assert not (root / "aggregate.json").exists()
