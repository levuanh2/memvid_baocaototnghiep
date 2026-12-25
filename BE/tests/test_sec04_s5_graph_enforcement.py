"""SEC-04 S5: the query graph enforces the S4 registry scope and, in the production
build, refuses a request that carries no scope.

Real graph (tests/_qg_build) with stub retriever and generator; no HTTP, no database,
no provider. Default-off: the registry scope only exists when the route builds it with
SEC04_ANONYMOUS_PUBLIC_SCOPE on, and legacy auth-off scopes are unchanged.
"""
from __future__ import annotations

import pytest

from app.domains.auth import query_scope as qs
from app.domains.documents.public_registry import PublicDocument, PublicSnapshot
from tests._qg_build import StubChunk, base_env, build, init_state, run

DOC_ID = "00000000-0000-0000-0000-0000000000a1"
SNAP = PublicSnapshot(3, (PublicDocument(DOC_ID, 2, "pub_a"),))


def _registry_state(selected, **over):
    scope = qs.build_query_scope(user_id=None, raw_sources=[], resolved_sources=["pub_a"],
                                 auth_protected=False, public_snapshot=SNAP,
                                 public_selection=SNAP.documents)
    return init_state("synthetic question", authorized_scope=scope.to_dict(),
                      cache_scope="public", selected_sources=selected, **over)


def _recorder():
    seen = []

    def summarize(*a, **k):
        seen.append(1)
        return "generated answer"
    return seen, summarize


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    base_env(monkeypatch)
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "0")


def test_registry_scope_inside_runs():
    seen, summarize = _recorder()
    graph, _ = build(retriever_chunks=[StubChunk("public text", "pub_a", 1)], summarize=summarize,
                     scope_required=True)
    out = run(graph, _registry_state(["pub_a"]))
    assert out["status_code"] == 200 and len(seen) == 1


@pytest.mark.parametrize("selected", [["private_b"], ["pub_a", "private_b"], []])
def test_registry_scope_selection_outside_or_widened_is_refused_before_retrieval(selected):
    seen, summarize = _recorder()
    graph, _ = build(retriever_chunks=[StubChunk("private text", "private_b", 1)],
                     summarize=summarize, scope_required=True)
    out = run(graph, _registry_state(selected))
    assert out["status_code"] == 403 and out["payload"]["scope_status"] == "INVALID_SCOPE"
    assert seen == [] and out["retrieved_chunks"] == []


def test_registry_scope_evidence_outside_is_refused():
    # A retriever that ignores the filter returns a private chunk: the evidence check
    # refuses the answer instead of generating from it.
    seen, summarize = _recorder()
    graph, _ = build(retriever_chunks=[StubChunk("private text", "private_b", 1)],
                     summarize=summarize, scope_required=True)
    out = run(graph, _registry_state(["pub_a"]))
    assert out["status_code"] == 403 and seen == []


def test_production_build_refuses_a_request_without_scope():
    seen, summarize = _recorder()
    graph, _ = build(summarize=summarize, scope_required=True)
    out = run(graph, init_state("synthetic question", cache_scope="public"))
    assert out["status_code"] == 403 and out["payload"]["scope_status"] == "INVALID_SCOPE"
    assert seen == []


def test_legacy_build_without_scope_is_unchanged():
    seen, summarize = _recorder()
    graph, _ = build(summarize=summarize)
    out = run(graph, init_state("synthetic question", cache_scope="public"))
    assert out["status_code"] == 200 and len(seen) == 1


def test_scope_required_must_be_a_bool():
    with pytest.raises(TypeError):
        build(scope_required="yes")
