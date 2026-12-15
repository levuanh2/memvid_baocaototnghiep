from dataclasses import replace

import pytest

from evaluation.round4_isolated_graph import FixturePort, compile_fixture_graph
from evaluation.round4_pipeline_fixture import FixtureDraft, FixtureEvidence, FixtureTerminalStatus as Status
from evaluation.round4_verification_fixture import ClaimAssessment, ClaimFixture, ContradictionVerdict
from shared.interfaces.rag import AuthorizedScope


ROW = FixtureEvidence("moon-1", "moon", "orbit", "passage", "The moon bell rings twice.")
CLAIM = ClaimFixture(ClaimAssessment.SUPPORTED, ("moon-1",), ContradictionVerdict.ABSENT)
QUERIES = {"B": "Định nghĩa chuông trăng là gì?", "D": "Tóm tắt chương 2 của tài liệu này"}


def scope(stems=("moon",)):
    return AuthorizedScope.from_authorized("fixture-user", stems, all_sources=False, auth_protected=True)


class Harness:
    def __init__(self):
        self.calls = []
        self.now = 1.0
        self.cancelled = False
        self.rows = (ROW,)
        self.draft = FixtureDraft("Two rings.", (CLAIM,))
        self.after = lambda stage: None

    def port(self, label):
        def retrieve(request):
            self.calls.append((label, "retrieve"))
            self.after("retrieve")
            return self.rows

        def generate(request, context, evidence):
            assert context == ROW.text and evidence == (ROW,)
            self.calls.append((label, "generate"))
            self.after("generate")
            return self.draft

        return FixturePort(retrieve, generate, frozenset({ROW.evidence_id}))

    def run(self, branch="B", fast=None, **overrides):
        graph = compile_fixture_graph(fast=fast or self.port("B"), hierarchical=self.port("D"),
                                      catalog={ROW.evidence_id: ROW}, clock=lambda: self.now,
                                      cancelled=lambda: self.cancelled)
        return graph.invoke(dict(query=QUERIES[branch], scope=scope(), deadline=5.0,
                                 budget=2) | overrides)["result"]


@pytest.mark.parametrize("route", ["B", "D"])
def test_selected_branch_with_replaced_fast_port(route):
    h = Harness()
    result = h.run(route, fast=h.port("replacement"))
    assert (result.pipeline_id, result.answer) == (route, "Two rings.")
    label = "replacement" if route == "B" else "D"
    assert h.calls == [(label, "retrieve"), (label, "generate")]


def test_scope_precedes_all_callbacks():
    h = Harness()
    denied = h.run(scope=None)
    assert (denied.status_code, denied.answer, denied.pipeline_id) == (403, None, None)
    empty = h.run(scope=scope(()))
    assert (empty.pipeline_id, empty.answer) == ("A", None)
    assert h.calls == []


def test_successful_empty_retrieval_terminates_without_fallback():
    h = Harness()
    h.rows = ()
    result = h.run("D")
    assert (result.pipeline_id, result.enough_evidence, result.answer) == ("G", False, None)
    assert h.calls == [("D", "retrieve")]


@pytest.mark.parametrize("stage", ["retrieve", "generate"])
@pytest.mark.parametrize("event,status", [("late", Status.TIMEOUT), ("cancel", Status.CANCELLED),
                                          ("backwards", Status.EXECUTION_STOPPED)])
def test_inflight_stop_discards_output(stage, event, status):
    h = Harness()

    def change(current):
        if current == stage:
            if event == "cancel":
                h.cancelled = True
            else:
                h.now = 5.0 if event == "late" else 0.0

    h.after = change
    result = h.run()
    assert (result.status, result.answer, result.pipeline_id) == (status, None, None)
    assert h.calls[-1] == ("B", stage)


@pytest.mark.parametrize("budget,count", [(0, 0), (1, 1)])
def test_budget_charged_per_callback(budget, count):
    h = Harness()
    result = h.run(budget=budget)
    assert result.status == Status.EXECUTION_STOPPED and result.answer is None
    assert len(h.calls) == count


def test_malformed_and_withheld_have_no_answer():
    h = Harness()
    h.rows = [ROW]
    result = h.run()
    assert result.status == Status.RETRIEVAL_ERROR and result.answer is None
    assert h.calls == [("B", "retrieve")]
    h.rows = (ROW,)
    h.draft = FixtureDraft("Provisional.", (replace(CLAIM, citation_ids=()),))
    result = h.run()
    assert result.status == Status.VERIFICATION_WITHHELD and result.answer is None
    h.draft = "unfinished"
    result = h.run()
    assert result.status == Status.EXECUTION_STOPPED and result.answer is None
