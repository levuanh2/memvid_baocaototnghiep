"""Graph evaluation must not inherit deployment authentication policy."""
import os
import pytest

from evaluation.graph_adapter import GraphEvaluationAdapter
from evaluation.trace import QueryTrace
from tests._qg_build import StubChunk, StubRetriever, base_env


@pytest.mark.parametrize("auth_policy", ["false", "true"])
def test_offline_evaluation_isolated_from_host_auth_policy(tmp_path, monkeypatch, auth_policy):
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS=auth_policy)
    adapter = GraphEvaluationAdapter(tmp_path, tmp_path,
                                    retriever=StubRetriever([StubChunk("synthetic fact", "a", 1)]),
                                    generator=lambda *a, **k: "synthetic answer")
    trace = adapter.run({"query": "synthetic", "selected_sources": ["a"]},
                        {"retrieval": {"mode": "hybrid"}}, QueryTrace("fixture", "run", "q1", "synthetic"))
    assert trace.final_evidence_ids == [1]
    assert trace.system_answer == "synthetic answer"
    assert os.environ["AUTH_PROTECT_APP_APIS"] == auth_policy


from tests._codex_offline import codex_offline_network  # noqa: F401, E402


def test_evaluation_does_not_disable_auth_for_concurrent_graph(tmp_path, monkeypatch):
    """Hold evaluation inside invoke while another graph enforces host auth."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    pytest.importorskip("app.domains.auth.query_scope", reason="concurrent auth control requires PR299")
    from app.graphs import query_graph
    from tests import _qg_build as qb
    base_env(monkeypatch, AUTH_PROTECT_APP_APIS="true")
    protected_graph, _ = qb.build()
    real_factory = query_graph.build_query_graph
    entered, release = Event(), Event()
    def factory(**kwargs):
        real = real_factory(**kwargs)
        class PausedGraph:
            def invoke(self, *args, **kw):
                entered.set()
                assert release.wait(5)
                return real.invoke(*args, **kw)
        return PausedGraph()
    monkeypatch.setattr(query_graph, "build_query_graph", factory)
    adapter = GraphEvaluationAdapter(tmp_path, tmp_path,
                                    retriever=StubRetriever([StubChunk("synthetic fact", "a", 1)]),
                                    generator=lambda *a, **k: "synthetic answer")
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(adapter.run, {"query": "synthetic", "selected_sources": ["a"]},
                             {"retrieval": {"mode": "hybrid"}}, QueryTrace("fixture", "run", "q1", "synthetic"))
        try:
            assert entered.wait(5)
            assert os.environ["AUTH_PROTECT_APP_APIS"] == "true"
            rejected = qb.run(protected_graph, qb.init_state("synthetic unauthenticated request"),
                              thread_id="concurrent-protected-negative-control")
            assert rejected["status_code"] == 403
            assert rejected["payload"]["scope_status"] == "INVALID_SCOPE"
        finally:
            release.set()
        future.result(timeout=5)
    assert os.environ["AUTH_PROTECT_APP_APIS"] == "true"
