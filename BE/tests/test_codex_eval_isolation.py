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
