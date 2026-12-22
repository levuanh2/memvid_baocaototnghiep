import asyncio
from dataclasses import replace

import pytest

from evaluation.round4_isolated_graph import FixturePort, await_cooperative_fixture, compile_fixture_graph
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


async def run_cooperative_fake(h, signal, seen, value):
    loop = asyncio.get_running_loop()
    real_time = loop.time
    origin = real_time()
    loop.time = lambda: h.now + (real_time() - origin)
    release = asyncio.Event()
    cancellation = asyncio.Event()
    worker = None

    def signal_after_start():
        if signal == "complete":
            release.set()
        elif signal in ("cancel", "cancel_at_deadline"):
            if signal == "cancel_at_deadline":
                h.now = 5.0
            cancellation.set()
        else:
            h.now = 5.0

    async def work():
        nonlocal worker
        worker = asyncio.current_task()
        seen.append("started")
        loop.call_soon(signal_after_start)
        try:
            await release.wait()
            seen.append("completed")
            return value
        except asyncio.CancelledError:
            seen.append("acknowledged")
            raise

    # A broken wait terminates even if neither the adapter nor the signal wins.
    guard = loop.call_later(6, release.set)
    try:
        return await await_cooperative_fixture(work, deadline=5.0, cancel_event=cancellation)
    finally:
        guard.cancel()
        loop.time = real_time
        assert worker.done()
        seen.append("terminated")

@pytest.mark.parametrize("signal", ["complete", "deadline", "cancel", "cancel_at_deadline"])
def test_cooperative_retrieval_through_graph(signal):
    h = Harness()
    seen = []

    def retrieve(request):
        h.calls.append(("B", "retrieve"))
        return asyncio.run(run_cooperative_fake(h, signal, seen, (ROW,)))

    result = h.run(fast=replace(h.port("B"), retrieve=retrieve))
    if signal == "complete":
        assert seen == ["started", "completed", "terminated"]
        assert h.calls == [("B", "retrieve"), ("B", "generate")]
        assert result.answer == "Two rings."
    else:
        assert seen == ["started", "acknowledged", "terminated"]
        assert h.calls == [("B", "retrieve")]
        assert result.status == (Status.TIMEOUT if signal == "deadline" else Status.CANCELLED)
        assert result.pipeline_id is None and result.answer is None


@pytest.mark.parametrize("route", ["B", "D"])
def test_stage_measurements_are_per_invocation(route):
    from evaluation.round4_isolated_graph import FixtureDiagnostics, StageTiming

    h = Harness()
    samples = []

    def clock():
        samples.append(h.now)
        return h.now

    def advance(stage):
        h.now += 0.25 if stage == "retrieve" else 0.5

    h.after = advance
    graph = compile_fixture_graph(fast=h.port("B"), hierarchical=h.port("D"),
                                  catalog={ROW.evidence_id: ROW}, clock=clock,
                                  cancelled=lambda: h.cancelled)
    inputs = dict(query=QUERIES[route], scope=scope(), deadline=5, budget=2)
    output = graph.invoke(inputs)
    assert output["result"].pipeline_id == route
    assert output["diagnostics"] == FixtureDiagnostics(StageTiming(1, 0.25), StageTiming(1, 0.5))
    assert samples == [1, 1.25, 1.25, 1.75]
    for changes, status in [({"scope": None}, Status.INVALID_SCOPE), ({"budget": 0}, Status.EXECUTION_STOPPED)]:
        output = graph.invoke(inputs | changes)
        assert output["result"].status == status
        assert output["diagnostics"] == FixtureDiagnostics()
    assert h.calls == [(route, "retrieve"), (route, "generate")]
    assert samples == [1, 1.25, 1.25, 1.75, 1.75]


@pytest.mark.parametrize("end,cancel,status,elapsed", [
    (5, True, Status.CANCELLED, 4), (5, False, Status.TIMEOUT, 4),
    (0, False, Status.EXECUTION_STOPPED, None), (float("nan"), False, Status.EXECUTION_STOPPED, None),
])
def test_terminal_retrieval_measurement(end, cancel, status, elapsed):
    from evaluation.round4_isolated_graph import FixtureDiagnostics, StageTiming

    h = Harness()

    def finish(stage):
        h.now = end
        h.cancelled = cancel

    h.after = finish
    graph = compile_fixture_graph(fast=h.port("B"), hierarchical=h.port("D"),
                                  catalog={ROW.evidence_id: ROW}, clock=lambda: h.now,
                                  cancelled=lambda: h.cancelled)
    output = graph.invoke(dict(query=QUERIES["D"], scope=scope(), deadline=5, budget=2))
    assert output["result"].status == status and output["result"].answer is None
    assert output["diagnostics"] == FixtureDiagnostics(retrieval=StageTiming(1, elapsed))
    assert h.calls == [("D", "retrieve")]


@pytest.mark.parametrize(("route", "signal"), [
    ("B", "complete"),
    *((route, signal) for route in ("B", "D")
      for signal in ("cancel", "cancel_at_deadline", "deadline")),
])
def test_cooperative_generation_through_graph(route, signal):
    h = Harness()
    seen = []

    def generate(request, context, evidence):
        assert context == ROW.text and evidence == (ROW,)
        h.calls.append((route, "generate"))
        return asyncio.run(run_cooperative_fake(h, signal, seen, h.draft))

    ports = {label: h.port(label) for label in ("B", "D")}
    ports[route] = replace(ports[route], generate=generate)
    graph = compile_fixture_graph(fast=ports["B"], hierarchical=ports["D"],
                                  catalog={ROW.evidence_id: ROW}, clock=lambda: h.now,
                                  cancelled=lambda: h.cancelled)
    output = graph.invoke(dict(query=QUERIES[route], scope=scope(), deadline=5, budget=2))
    assert h.calls == [(route, "retrieve"), (route, "generate")]
    assert output["diagnostics"].retrieval.calls == output["diagnostics"].generation.calls == 1
    result = output["result"]
    if signal == "complete":
        assert seen == ["started", "completed", "terminated"]
        assert (result.pipeline_id, result.answer) == (route, h.draft.text)
    else:
        assert seen == ["started", "acknowledged", "terminated"]
        assert result.status is (Status.TIMEOUT if signal == "deadline" else Status.CANCELLED)
        assert result.pipeline_id is None and result.answer is None


def test_shared_compiled_graph_overlapping_authorized_invocations():
    from concurrent.futures import ThreadPoolExecutor
    from contextvars import ContextVar
    from threading import Barrier

    from evaluation.round4_isolated_graph import FixtureDiagnostics, StageTiming

    rows = {"B": ROW, "D": FixtureEvidence("fern-1", "fern", "fronds", "passage", "Fern has four fronds.")}
    budgets = {"B": 2, "D": 3}
    ticks = {"B": (1, 2, 3, 5), "D": (10, 13, 14, 18)}
    samples = ContextVar("fixture_clock_samples")
    overlap = Barrier(2, timeout=5)
    calls = {"B": [], "D": []}

    def port(route):
        row = rows[route]

        def retrieve(request):
            assert request.query == QUERIES[route]
            assert request.source_ids == frozenset({row.source_id})
            calls[route].append("retrieve")
            overlap.wait()
            return (row,)

        def generate(request, context, evidence):
            assert request.query == QUERIES[route]
            assert request.source_ids == frozenset({row.source_id})
            assert context == row.text and evidence == (row,)
            calls[route].append("generate")
            claim = replace(CLAIM, citation_ids=(row.evidence_id,))
            return FixtureDraft(row.text, (claim,))

        return FixturePort(retrieve, generate, frozenset({row.evidence_id}))

    graph = compile_fixture_graph(fast=port("B"), hierarchical=port("D"),
                                  catalog={row.evidence_id: row for row in rows.values()},
                                  clock=lambda: next(samples.get()), cancelled=lambda: False)

    def invoke(route):
        token = samples.set(iter(ticks[route]))
        try:
            inputs = dict(query=QUERIES[route], scope=scope((rows[route].source_id,)),
                          deadline=20, budget=budgets[route])
            # Include the private remaining budget only in this fixture assertion.
            return graph.invoke(inputs, output_keys=["result", "diagnostics", "budget"])
        finally:
            samples.reset(token)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {route: pool.submit(invoke, route) for route in rows}
        for route, future in futures.items():
            output = future.result(timeout=10)
            result = output["result"]
            assert (result.pipeline_id, result.answer) == (route, rows[route].text)
            assert output["budget"] == budgets[route] - 2
            start_r, end_r, start_g, end_g = ticks[route]
            assert output["diagnostics"] == FixtureDiagnostics(
                StageTiming(1, end_r - start_r), StageTiming(1, end_g - start_g))
            assert calls[route] == ["retrieve", "generate"]


def test_overlapping_principals_keep_their_own_deadlines():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Event

    from evaluation.round4_isolated_graph import FixtureDiagnostics, StageTiming

    fern = FixtureEvidence("fern-1", "fern", "fronds", "passage", "Fern has four fronds.")
    moon_scope = AuthorizedScope.from_authorized("moon-reader", ("moon",), all_sources=False, auth_protected=True)
    fern_scope = AuthorizedScope.from_authorized("fern-reader", ("fern",), all_sources=False, auth_protected=True)
    reached_tick_two = Event()
    overlap = Barrier(2, action=reached_tick_two.set, timeout=5)
    observed = {"B": [], "D": []}

    def port(route, row):
        def record(stage, request):
            observed[route].append((stage, request.canonical.scope, request.source_ids))

        def retrieve(request):
            record("retrieve", request)
            overlap.wait()
            return (row,)

        def generate(request, context, evidence):
            record("generate", request)
            assert context == row.text and evidence == (row,)
            return FixtureDraft(row.text, (replace(CLAIM, citation_ids=(row.evidence_id,)),))

        return FixturePort(retrieve, generate, frozenset({row.evidence_id}))

    graph = compile_fixture_graph(fast=port("B", ROW), hierarchical=port("D", fern),
                                  catalog={row.evidence_id: row for row in (ROW, fern)},
                                  clock=lambda: 2 if reached_tick_two.is_set() else 1,
                                  cancelled=lambda: False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        early = pool.submit(graph.invoke, dict(query=QUERIES["B"], scope=moon_scope, deadline=2, budget=2))
        later = pool.submit(graph.invoke, dict(query=QUERIES["D"], scope=fern_scope, deadline=3, budget=2))
        expired, completed = early.result(timeout=10), later.result(timeout=10)

    assert observed["B"] == [("retrieve", moon_scope, frozenset({"moon"}))]
    assert observed["D"] == [(stage, fern_scope, frozenset({"fern"})) for stage in ("retrieve", "generate")]
    assert expired["result"].status is Status.TIMEOUT
    assert expired["result"].pipeline_id is None and expired["result"].answer is None
    assert expired["diagnostics"] == FixtureDiagnostics(retrieval=StageTiming(1, 1))
    assert (completed["result"].pipeline_id, completed["result"].answer) == ("D", fern.text)
    assert completed["diagnostics"] == FixtureDiagnostics(StageTiming(1, 1), StageTiming(1, 0))


def test_retrieval_error_stays_with_its_overlapping_invocation():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from unittest.mock import Mock

    from evaluation.round4_isolated_graph import FixtureDiagnostics, StageTiming

    overlap = Barrier(2, timeout=5)
    fern = AuthorizedScope.from_authorized("fern-reader", ("fern",), all_sources=False, auth_protected=True)
    moon = scope((ROW.source_id,))
    failed_requests = []

    def fail_retrieval(request):
        failed_requests.append(request)
        overlap.wait()
        raise OSError("fixture retrieval unavailable")

    h = Harness()
    successful = h.port("D")

    def retrieve_moon(request):
        assert request.canonical.scope == moon
        assert request.source_ids == frozenset({ROW.source_id})
        overlap.wait()
        return successful.retrieve(request)

    unused_generator = Mock()
    graph = compile_fixture_graph(
        fast=FixturePort(fail_retrieval, unused_generator, frozenset({"fern-1"})),
        hierarchical=replace(successful, retrieve=retrieve_moon),
        catalog={ROW.evidence_id: ROW}, clock=lambda: 1, cancelled=lambda: False,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        b = pool.submit(graph.invoke, dict(query=QUERIES["B"], scope=fern, deadline=5, budget=2))
        d = pool.submit(graph.invoke, dict(query=QUERIES["D"], scope=moon, deadline=5, budget=2))
        failed, completed = b.result(timeout=10), d.result(timeout=10)

    assert len(failed_requests) == 1 and failed_requests[0].canonical.scope == fern
    assert failed["result"].status is Status.RETRIEVAL_ERROR
    assert failed["result"].answer is None and failed["result"].pipeline_id is None
    assert failed["diagnostics"] == FixtureDiagnostics(retrieval=StageTiming(1, 0))
    unused_generator.assert_not_called()

    # Harness.generate checks the exact context text and evidence tuple it receives.
    assert h.calls == [("D", "retrieve"), ("D", "generate")]
    assert (completed["result"].pipeline_id, completed["result"].answer) == ("D", h.draft.text)
    assert completed["diagnostics"] == FixtureDiagnostics(StageTiming(1, 0), StageTiming(1, 0))
