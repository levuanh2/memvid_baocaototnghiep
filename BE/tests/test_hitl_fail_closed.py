"""app.graphs.hitl.pending_review fails closed (Codex V9.6 #247 P1/P2).

The ReviewGate interrupts after the answer is generated, so "review state unknown" must never
read as "no review": the query job would finalize an unapproved answer."""
from types import SimpleNamespace as NS

import pytest

from app.graphs.hitl import INTERRUPT, ReviewStateUnknown, pending_review

REVIEW = {"question": "q", "answer": "draft"}


class Saver:
    def __init__(self, writes=(), fail=False):
        self.writes, self.fail = list(writes), fail

    def get_tuple(self, config):
        if self.fail:
            raise OSError("checkpoint database is locked")
        return NS(pending_writes=self.writes)


class Graph:
    def __init__(self, state=None, saver=None, fail=False):
        self.state, self.checkpointer, self.fail = state, saver, fail

    def get_state(self, config):
        if self.fail:
            raise OSError("checkpoint database is locked")
        return self.state


def paused(*nodes, tasks=()):
    return NS(next=nodes, tasks=list(tasks))


def write(value):
    return ("task-0.2-id", INTERRUPT, value)


def test_paused_task_interrupt_is_returned():
    task = NS(interrupts=[NS(value=REVIEW)])
    assert pending_review(Graph(paused("ReviewGate", tasks=[task]), Saver()), "t") == REVIEW


def test_finished_thread_has_no_review():
    assert pending_review(Graph(NS(next=(), tasks=[]), Saver()), "t") is None


def test_graph_without_checkpointer_has_no_review():
    assert pending_review(Graph(fail=True, saver=None), "t") is None


def test_migrated_thread_review_is_found_in_pending_writes():
    g = Graph(paused("ReviewGate"), Saver([write([NS(value=REVIEW)])]))
    assert pending_review(g, "t") == REVIEW


def test_unreadable_state_is_unknown_not_none():
    with pytest.raises(ReviewStateUnknown):
        pending_review(Graph(fail=True, saver=Saver()), "t")


def test_unreadable_checkpoint_of_a_paused_migrated_thread_is_unknown_not_none():
    """The Codex P1 case: paused, no task interrupts, get_tuple raises."""
    with pytest.raises(ReviewStateUnknown):
        pending_review(Graph(paused("ReviewGate"), Saver(fail=True)), "t")


@pytest.mark.parametrize("writes", [
    [],                                                        # paused, no interrupt anywhere
    [write([NS(value=REVIEW)]), write([NS(value={"x": 1})])],  # two interrupt writes
    [write([NS(value=REVIEW), NS(value={"x": 1})])],           # one write, two reviews
])
def test_ambiguous_or_missing_interrupt_is_unknown(writes):
    with pytest.raises(ReviewStateUnknown):
        pending_review(Graph(paused("ReviewGate"), Saver(writes)), "t")


def test_several_waiting_nodes_without_task_interrupts_are_unknown():
    with pytest.raises(ReviewStateUnknown):
        pending_review(Graph(paused("ReviewGate", "Other"), Saver([write([NS(value=REVIEW)])])), "t")


def test_query_job_does_not_finalize_when_the_review_state_is_unknown(monkeypatch):
    """main: an unknown review state propagates, so the worker records an error, never an answer."""
    import app.main as m

    monkeypatch.setattr(m, "QUERY_GRAPH", Graph(paused("ReviewGate"), Saver(fail=True)))
    with pytest.raises(ReviewStateUnknown):
        m._detect_query_interrupt(m.QUERY_GRAPH, "t")
