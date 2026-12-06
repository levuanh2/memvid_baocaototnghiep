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


def review_task(*values):
    return NS(interrupts=[NS(value=v) for v in values])


@pytest.mark.parametrize("state", [
    paused("ReviewGate", "Other", tasks=[review_task(REVIEW)]),       # task review, two nodes
    paused("ReviewGate", tasks=[review_task(REVIEW), review_task({"x": 1})]),  # two tasks
    paused("ReviewGate", tasks=[review_task(REVIEW, {"x": 1})]),      # one task, two reviews
])
def test_ambiguous_task_attached_review_is_unknown(state):
    """Codex V9.6 round 4 P2: the checks hold for task-attached interrupts too."""
    with pytest.raises(ReviewStateUnknown):
        pending_review(Graph(state, Saver()), "t")


def test_resume_worker_records_an_error_and_never_finalizes_when_the_review_state_is_unknown(
        monkeypatch):
    """Codex round 4 P3: run the real /query-resume worker, not only the helper."""
    import app.main as m

    finalized = []
    monkeypatch.setattr(m, "_require_app_user", lambda: (None, None))
    monkeypatch.setattr(m, "_auth_protect_enabled", lambda: False)
    monkeypatch.setattr(m, "_jobs_update_job", None)
    monkeypatch.setattr(m, "QUERY_GRAPH", Graph(paused("ReviewGate"), Saver(fail=True)))
    monkeypatch.setattr(m, "_langgraph_invoke", lambda *a, **k: {"answer": "unapproved draft"})
    monkeypatch.setattr(m, "_finalize_query_job", lambda *a, **k: finalized.append(a))

    class InlineThread:  # run the worker before the response returns
        def __init__(self, target, daemon=None, **_):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(m.threading, "Thread", InlineThread)
    jid = "hitl-unknown-job"
    monkeypatch.setitem(m.query_jobs, jid, {"status": "interrupted", "thread_id": jid,
                                            "session_id": "", "question": "q"})

    r = m.app.test_client().post(f"/query-resume/{jid}", json={"action": "approve"})

    assert r.status_code == 202
    assert finalized == []
    assert m.query_jobs[jid]["status"] == "error"


def test_paused_graph_that_exposes_no_checkpointer_attribute_still_returns_its_review():
    """Regression (CI on 4db4eea): a readable paused state is a review, whatever the graph
    object exposes. Only an unreadable state of a graph without a checkpointer means 'none'."""
    class NoAttrGraph:
        def get_state(self, config):
            return paused("ReviewGate", tasks=[review_task(REVIEW)])

    assert pending_review(NoAttrGraph(), "t") == REVIEW
