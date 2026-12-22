"""Opt-in, in-memory B/D evaluation graph with synchronous fixture callbacks."""
import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from math import isfinite
from sys import float_info
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from evaluation.round4_canonical_fixture import CanonicalFixtureAdapter
from evaluation.round4_pipeline_fixture import (
    FixtureControlSignal, FixtureDraft, FixtureEvidence, FixtureRequest, FixtureResult, FixtureTerminalError,
    FixtureTerminalStatus as Status, Generator, PipelineOutcome, Provenance, Retriever,
)
from evaluation.round4_shadow import choose_route, extract_features
from evaluation.round4_verification_fixture import (
    AbstentionVerdict, ClaimAssessment, ClaimFixture, ContradictionVerdict,
    EvidenceVerification, ProvenanceVerdict, ScopeVerdict, verify_claims, verify_evidence,
)
from shared.interfaces.rag import AuthorizedScope


@dataclass(frozen=True)
class FixturePort:
    retrieve: Retriever
    generate: Generator
    required_ids: frozenset[str]


class GraphInput(TypedDict):
    query: str
    scope: AuthorizedScope | None
    deadline: float
    budget: int  # Maximum total retrieval and generation calls per invocation.


@dataclass(frozen=True)
class StageTiming:
    calls: int = 0
    elapsed_s: float | None = None


@dataclass(frozen=True)
class FixtureDiagnostics:
    retrieval: StageTiming = StageTiming()
    generation: StageTiming = StageTiming()


class GraphOutput(TypedDict):
    diagnostics: FixtureDiagnostics
    result: FixtureResult


class _State(GraphInput, GraphOutput):
    request: FixtureRequest
    route: str
    tick: float
    rows: tuple[FixtureEvidence, ...]
    proof: EvidenceVerification


def compile_fixture_graph(*, fast: FixturePort, hierarchical: FixturePort,
                          catalog: Mapping[str, FixtureEvidence], clock: Callable[[], float],
                          cancelled: Callable[[], bool]):
    """Compile one dispatcher and two bounded fake call stages; invoke with GraphInput."""
    ports = {"B": fast, "D": hierarchical}
    trusted = dict(catalog)

    def stop(status):
        return {"result": FixtureTerminalError(status)}

    def dispatch(state):
        try:
            adapter = CanonicalFixtureAdapter(state.get("scope"))
        except (TypeError, ValueError):
            return stop(Status.INVALID_SCOPE)
        request = adapter.request(state["query"])
        if not request.source_ids:
            return {"result": PipelineOutcome("A", "authorized_empty")}
        route = choose_route(extract_features(request.query),
                             selected_source_count=len(request.source_ids)).pipeline_id
        if route not in ports:
            return stop(Status.EXECUTION_STOPPED)
        return {"request": request, "route": route}

    def check(state, *, port_cancelled=False):
        now = clock()
        if (type(now) not in (float, int) or not isfinite(now)
                or now < state.get("tick", -float("inf"))
                or type(state["deadline"]) not in (float, int) or not isfinite(state["deadline"])):
            return now, Status.EXECUTION_STOPPED
        if port_cancelled or cancelled():
            return now, Status.CANCELLED
        if now >= state["deadline"]:
            return now, Status.TIMEOUT
        return now, None

    def bounded(stage, name, state, error):
        metrics = state["diagnostics"]
        try:
            before, status = check(state)
            if status:
                return stop(status)
            remaining = state["budget"]
            if type(remaining) is not int or remaining <= 0:
                return stop(Status.EXECUTION_STOPPED)
            # Each stage can enter at most once in this graph.
            metrics = replace(metrics, **{name: StageTiming(calls=1)})
            port_cancelled = False
            try:
                update = stage(state)
            except FixtureControlSignal:
                port_cancelled = True
                update = stop(Status.CANCELLED)
            except TimeoutError:
                update = stop(Status.TIMEOUT)
            except Exception:
                update = stop(error)
            after, status = check({**state, "tick": before}, port_cancelled=port_cancelled)
            if status is not Status.EXECUTION_STOPPED:
                elapsed = after - before
                if elapsed <= float_info.max:
                    metrics = replace(metrics, **{name: StageTiming(1, elapsed)})
            if status:
                return {**stop(status), "diagnostics": metrics}
            return {**update, "diagnostics": metrics, "budget": remaining - 1, "tick": after}
        except Exception:
            return {**stop(Status.EXECUTION_STOPPED), "diagnostics": metrics}

    def retrieve(state):
        request = state["request"]
        port = ports[state["route"]]
        rows = port.retrieve(request)
        if type(rows) is not tuple or any(
            type(row) is not FixtureEvidence or row.kind not in ("passage", "heading")
            or any(type(v) is not str or not v.strip() for v in
                   (row.evidence_id, row.source_id, row.section_id, row.kind, row.text))
            for row in rows
        ):
            return stop(Status.RETRIEVAL_ERROR)
        proof = verify_evidence(rows, allowed_source_ids=request.source_ids, trusted_catalog=trusted,
                                required_evidence_ids=port.required_ids,
                                structurally_sufficient=bool(rows))
        if proof.scope is not ScopeVerdict.VALID:
            return stop(Status.INVALID_SCOPE)
        if proof.provenance is ProvenanceVerdict.INVALID:
            return stop(Status.INVALID_PROVENANCE)
        canonical = request.canonical.batch(rows)
        if not proof.can_generate:
            return {"result": PipelineOutcome("G", "insufficient_fixture_evidence",
                                              enough_evidence=False,
                                              verification=verify_claims(None, evidence=proof))}
        return {"rows": canonical.fixture_rows(), "proof": proof}

    def generate(state):
        rows = state["rows"]
        context = "\n".join(row.text for row in rows)
        draft = ports[state["route"]].generate(state["request"], context, rows)
        if (type(draft) is not FixtureDraft or type(draft.text) is not str or not draft.text.strip()
                or type(draft.claims) is not tuple or any(
                    type(c) is not ClaimFixture or type(c.assessment) is not ClaimAssessment
                    or type(c.contradiction) is not ContradictionVerdict
                    or type(c.citation_ids) is not tuple or any(type(i) is not str for i in c.citation_ids)
                    for c in draft.claims)):
            return stop(Status.EXECUTION_STOPPED)
        proof = verify_claims(draft.claims, evidence=state["proof"])
        if proof.abstention is not AbstentionVerdict.NOT_REQUIRED:
            return stop(Status.VERIFICATION_WITHHELD)
        return {"result": PipelineOutcome(state["route"], "verified_fixture_answer", draft.text,
                                          Provenance.VERIFIED_FIXTURE, True, True,
                                          ClaimAssessment.SUPPORTED, proof)}

    graph = StateGraph(_State, input_schema=GraphInput, output_schema=GraphOutput)
    graph.add_node("dispatch", lambda state: {**dispatch(state), "diagnostics": FixtureDiagnostics()})
    graph.add_node("retrieve", lambda state: bounded(retrieve, "retrieval", state, Status.RETRIEVAL_ERROR))
    graph.add_node("generate", lambda state: bounded(generate, "generation", state, Status.EXECUTION_STOPPED))
    graph.add_edge(START, "dispatch")
    for node, successor in (("dispatch", "retrieve"), ("retrieve", "generate")):
        graph.add_conditional_edges(node, lambda state: "result" in state, {True: END, False: successor})
    graph.add_edge("generate", END)
    return graph.compile()


async def await_cooperative_fixture(call, *, deadline: float, cancel_event):
    """Await a cooperative fake on its event loop's absolute monotonic deadline.

    Use the graph deadline on the same clock. The adapter event signals cancellation.
    Cleanup waits for the fake to acknowledge cancellation. A callback that blocks
    the loop or suppresses cancellation cannot be forcibly stopped here.
    """
    loop = asyncio.get_running_loop()

    def check_stop():
        if cancel_event.is_set():
            raise FixtureControlSignal("fixture cancelled")
        if loop.time() >= deadline:
            raise TimeoutError("fixture deadline reached")

    if not isfinite(deadline):
        raise ValueError("fixture deadline must be finite")
    check_stop()
    worker = asyncio.create_task(call())
    stopped = asyncio.create_task(cancel_event.wait())
    try:
        done, _ = await asyncio.wait(
            (worker, stopped), timeout=max(0, deadline - loop.time()),
            return_when=asyncio.FIRST_COMPLETED,
        )
        check_stop()
        if worker not in done:
            raise TimeoutError("fixture deadline reached")
        return worker.result()
    finally:
        worker.cancel()
        stopped.cancel()
        await asyncio.gather(worker, stopped, return_exceptions=True)
