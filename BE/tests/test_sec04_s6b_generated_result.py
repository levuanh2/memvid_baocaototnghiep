"""Isolated generated qualifier: actual projection and committed boundary grants."""
from __future__ import annotations

import concurrent.futures
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from app.domains.documents.public_publication import PublicPublication
from app.transport.public_generation import PublicGenerationQualifier, PublicGenerationRequest
from tests.test_sec04_s6b_gunicorn_boundary import APP, CONFIG, eventually, request
from tests.test_sec04_s6b_publication import db


def fixture_sources(engine, one, two, private):
    marker = str(uuid4())
    with engine.begin() as conn:
        for doc, idx, cid, text in (
            (one, 1, marker, "onlyone selected"),
            (one, 2, str(uuid4()), "hidden sibling"),
            (two, 1, str(uuid4()), "hidden second sibling"),
            (private, 1, str(uuid4()), "onlyone private fixture"),
        ):
            conn.execute(sa.text(
                "INSERT INTO document_chunks(id,document_id,chunk_index,text) "
                "VALUES(:id,:doc,:idx,:text)"
            ), {"id": cid, "doc": doc, "idx": idx, "text": text})
        by_doc = {
            d: {UUID(str(x)).int for x in conn.execute(sa.text(
                "SELECT id FROM document_chunks WHERE document_id=:doc"
            ), {"doc": d}).scalars()}
            for d in (one, two, private)
        }
    assert [len(by_doc[d]) for d in (one, two, private)] == [3, 2, 2]
    return marker, by_doc


@pytest.mark.parametrize("question,ids,top_k", [
    ("", ("00000000-0000-0000-0000-000000000001",), 1),
    ("q", (), 1),
    ("q", ("legacy-stem",), 1),
    ("q", ("00000000-0000-0000-0000-000000000001",) * 2, 1),
    ("q", ("00000000-0000-0000-0000-000000000002", "00000000-0000-0000-0000-000000000001"), 1),
    ("q", ("00000000-0000-0000-0000-000000000001",), True),
    ("q\n", ("00000000-0000-0000-0000-000000000001",), 1),
])
def test_request_has_explicit_canonical_scope(question, ids, top_k):
    with pytest.raises(ValueError):
        PublicGenerationRequest(question, ids, top_k)


def test_default_off_does_not_read_or_generate():
    class NeverRead:
        def current_projection(self):
            raise AssertionError("disabled read")
    calls = []
    qualifier = PublicGenerationQualifier(NeverRead(), lambda *args: calls.append(args))
    assert qualifier(PublicGenerationRequest("q", ("00000000-0000-0000-0000-000000000001",))) is None
    assert not calls


def test_real_projection_generation_carries_complete_source_manifest(db):
    engine, (one, two, private) = db
    marker, by_doc = fixture_sources(engine, one, two, private)
    svc = PublicPublication(engine, enabled=True)
    svc.publish(one)
    manifest = svc.publish(two)
    calls = []
    def generate(question, context):
        calls.append((question, context))
        return "fixture generated: " + context[0].text
    qualifier = PublicGenerationQualifier(svc, generate, enabled=True)
    ids = tuple(sorted((one, two)))
    reply = qualifier(PublicGenerationRequest("onlyone", ids, top_k=1))
    assert reply is not None
    assert len(calls) == 1 and calls[0][0] == "onlyone"
    assert [r.chunk_id for r in calls[0][1]] == [UUID(marker).int]
    assert reply.scope.generation == manifest.generation
    assert reply.manifest_sha256 == manifest.manifest_sha256
    deps = [r.chunk_id for r in reply.all_sources]
    assert len(deps) == len(set(deps)) == 5
    assert set(deps) == by_doc[one] | by_doc[two]
    assert not set(deps) & by_doc[private]
    assert all(manifest.supports(r) for r in reply.all_sources)
    assert json.loads(b"".join(reply.units)) == {
        "answer": "fixture generated: onlyone selected",
        "answer_render_mode": "plain_text",
        "context_chunk_ids": [marker],
    }
    assert qualifier(PublicGenerationRequest("absent", ids)) is None
    assert qualifier(PublicGenerationRequest("onlyone", (private,))) is None
    assert len(calls) == 1


def test_unverified_manifest_and_incomplete_sibling_stop_before_generation(db):
    engine, (one, two, private) = db
    _, by_doc = fixture_sources(engine, one, two, private)
    svc = PublicPublication(engine, enabled=True)
    svc.publish(one)
    svc.publish(two)
    snapshot, store, manifest = svc.current_projection()
    class Unverified:
        def current_projection(self):
            return snapshot, store, replace(manifest, manifest_sha256="0" * 64)
    calls = []
    req = PublicGenerationRequest("onlyone", tuple(sorted((one, two))))
    assert PublicGenerationQualifier(Unverified(), lambda *a: calls.append(a), enabled=True)(req) is None
    # Check the carrier's independent completeness oracle, not just docs.
    from app.transport.public_generation import _SourceCarrier
    good = PublicGenerationQualifier(svc, lambda *_: "fixture", enabled=True)._retrieve(req)
    assert set(r.chunk_id for r in good.all_sources) == by_doc[one] | by_doc[two]
    omitted = next(r for r in good.all_sources if r.document_id == one and r not in good.context)
    with pytest.raises(ValueError, match="SOURCE_MISMATCH"):
        _SourceCarrier(good.scope, good.manifest,
                       tuple(r for r in good.all_sources if r != omitted), good.context)
    assert calls == []


def test_empty_document_and_generator_failure_have_no_fallback(db):
    engine, (one, two, _) = db
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM document_chunks WHERE document_id=:d"), {"d": two})
    svc = PublicPublication(engine, enabled=True)
    svc.publish(one)
    svc.publish(two)
    calls = []
    def invalid(*args):
        calls.append(args)
        return {"answer": "not text", "evidence": []}
    qualifier = PublicGenerationQualifier(svc, invalid, enabled=True)
    assert qualifier(PublicGenerationRequest("0", tuple(sorted((one, two))))) is None
    assert not calls
    assert qualifier(PublicGenerationRequest("0", (one,))) is None
    assert len(calls) == 1
    def raises(*_):
        raise RuntimeError("synthetic generation failure")
    assert PublicGenerationQualifier(svc, raises, enabled=True)(PublicGenerationRequest("0", (one,))) is None


# Use only the existing transport-fixture root. No product or public generated
# route is registered. The factory is a test-only fixed request and generator.
_GENERATED_OBSERVATION = """
import json
def case_name():
    if (control / "current-control").is_file():
        return "current"
    return "stale" if os.environ["SEC04_GENERATED_PHASE"] == "before-grant" else "held"

def observe(event, value):
    target = control / (case_name() + "-" + event + ".json")
    partial = target.with_suffix(".tmp")
    partial.write_text(json.dumps(value, sort_keys=True))
    partial.replace(target)

class ObservedGrant(PausedGrant):
    def grant(self, **kwargs):
        witness = {
            "generation": kwargs["generation"],
            "manifest_sha256": kwargs["manifest_sha256"],
            "documents": [str(doc) for doc, _, _ in kwargs["scope"].documents],
            "chunk_ids": sorted(str(row.chunk_id) for row in kwargs["evidence"]),
        }
        observe("grant-attempt", witness)
        lease = super().grant(**kwargs)
        observe("grant-result", {**witness, "refused": lease is None})
        return lease

"""


_GENERATED_FACTORY = """
def factory(service):
    import json
    from app.transport.public_generation import PublicGenerationQualifier, PublicGenerationRequest
    from app.transport.public_request import PublicRequest

    def generate(question, rows):
        assert question == "onlyone"
        assert len(rows) == 1 and rows[0].text == "onlyone selected"
        if os.environ["SEC04_GENERATED_PHASE"] == "before-grant":
            (control / "generation-entered").touch()
            deadline = time.monotonic() + 20
            while not (control / "release-generation").exists() and time.monotonic() < deadline:
                time.sleep(.02)
            if not (control / "release-generation").exists():
                raise RuntimeError("fixture event timeout")
        text = "fixture generated: " + rows[0].text
        observe("generation-completed", {"text": text, "context_ids": [str(r.chunk_id) for r in rows]})
        return text

    qualifier = PublicGenerationQualifier(service, generate, enabled=True)
    def reply(request):
        assert request == PublicRequest("fixture")
        selected = ((os.environ["SEC04_GENERATED_CONTROL_DOC"],)
                    if (control / "current-control").is_file()
                    else tuple(json.loads(os.environ["SEC04_GENERATED_DOCS"])))
        req = PublicGenerationRequest("onlyone", selected, 1)
        result = qualifier(req)
        if result is not None:
            observe("serialized-ready", {
                "generation": result.scope.generation,
                "manifest_sha256": result.manifest_sha256,
                "documents": [str(doc) for doc, _, _ in result.scope.documents],
                "chunk_ids": sorted(str(row.chunk_id) for row in result.all_sources),
                "payload": json.loads(b"".join(result.units)),
            })
        return result
    return reply

"""


@pytest.mark.parametrize("worker_class,phase", [("sync", "before-grant"), ("gthread", "after-grant")])
def test_generated_result_real_transport_rechecks_manifest_and_full_lease(db, tmp_path, worker_class, phase):
    engine, (one, two, private) = db
    marker, by_doc = fixture_sources(engine, one, two, private)
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    svc.publish(one)
    manifest = svc.publish(two)
    beginning = CONFIG.index("def factory(service):")
    end = CONFIG.index("hooks = ", beginning)
    config = CONFIG[:beginning] + _GENERATED_OBSERVATION + _GENERATED_FACTORY + CONFIG[end:]
    config = config.replace("yield PausedGrant(engine, enabled=True, boundary_enabled=True)",
                            "yield ObservedGrant(engine, enabled=True, boundary_enabled=True)")
    (tmp_path / "gunicorn_cfg.py").write_text(config)
    (tmp_path / "candidate.py").write_text(APP)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    child_env = dict(
        os.environ, SEC04_FIXTURE_DIR=str(tmp_path),
        SEC04_FIXTURE_DB=engine.url.render_as_string(hide_password=False),
        SEC04_GENERATED_DOCS=json.dumps(sorted((one, two))),
        SEC04_GENERATED_CONTROL_DOC=one,
        SEC04_GENERATED_PHASE=phase,
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
    )
    with (tmp_path / "server.log").open("wb") as log:
        proc = subprocess.Popen([
            sys.executable, "-m", "gunicorn", "-c", str(tmp_path / "gunicorn_cfg.py"),
            "--chdir", str(tmp_path), "-b", f"127.0.0.1:{port}", "-w", "2",
            "-k", worker_class, "--threads", "2" if worker_class == "gthread" else "1",
            "--timeout", "25", "candidate:app",
        ], env=child_env, stdout=log, stderr=log, start_new_session=True)
        try:
            def active(generation):
                with engine.begin() as conn:
                    rows = conn.execute(sa.text(
                        "SELECT acknowledged_generation FROM public_serving_workers WHERE reaped_at IS NULL"
                    )).scalars().all()
                    return rows == [generation, generation]
            def leases():
                with engine.begin() as conn:
                    return {(str(d), s) for d, s in conn.execute(sa.text(
                        "SELECT document_id,state FROM public_generation_leases"
                    )).all()}
            def event(case, name):
                return json.loads((tmp_path / f"{case}-{name}.json").read_text())
            def witness(expected_manifest, documents, ids):
                return {"generation": expected_manifest.generation,
                        "manifest_sha256": expected_manifest.manifest_sha256,
                        "documents": sorted(documents),
                        "chunk_ids": sorted(str(cid) for cid in ids)}
            payload = {"answer": "fixture generated: onlyone selected",
                       "answer_render_mode": "plain_text", "context_chunk_ids": [marker]}
            generation_completed = {"text": payload["answer"], "context_ids": [str(UUID(marker).int)]}
            def assert_causal(case, expected, refused):
                assert event(case, "generation-completed") == generation_completed
                assert event(case, "serialized-ready") == {**expected, "payload": payload}
                assert event(case, "grant-attempt") == expected
                assert event(case, "grant-result") == {**expected, "refused": refused}

            eventually(lambda: active(manifest.generation))
            # Generated qualifier is NOT reachable by a product or new route.
            for path in ("/query-status/test", "/query", "/sec04/public/keyword?q=onlyone",
                         "/sec04/public/generate"):
                assert request(port, path) == (403, b"")
            assert leases() == set()
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                job = pool.submit(request, port)
                if phase == "before-grant":
                    try:
                        eventually(lambda: (tmp_path / "generation-entered").is_file())
                        assert leases() == set()
                        marked = svc.begin_withdrawal(two)
                        eventually(lambda: active(marked.generation))
                        complete = svc.finish_withdrawal(two)
                        assert complete is not None
                    finally:
                        (tmp_path / "release-generation").touch()
                    assert job.result(timeout=20) == (403, b"")
                    # Refusal is attributable to the actual grant decision on
                    # the successfully generated and serialized old carrier,
                    # not generation timeout or an earlier unrelated refusal.
                    assert_causal("stale", witness(manifest, (one, two), by_doc[one] | by_doc[two]), True)
                    assert leases() == set()
                    assert not (tmp_path / "first-grant").exists()
                else:
                    try:
                        eventually(lambda: (tmp_path / "first-grant").is_file())
                        assert leases() == {(one, "outstanding"), (two, "outstanding")}
                        marked = svc.begin_withdrawal(two)
                        assert svc.finish_withdrawal(two) is None
                    finally:
                        (tmp_path / "resume").touch()
                    status, body = job.result(timeout=20)
                    assert status == 200
                    assert json.loads(body) == payload
                    assert_causal("held", witness(manifest, (one, two), by_doc[one] | by_doc[two]), False)
                    eventually(lambda: active(marked.generation))
                    assert leases() == {(one, "acked"), (two, "acked")}
                    complete = svc.finish_withdrawal(two)
                    assert complete is not None
            eventually(lambda: active(complete.generation))
            assert request(port) == (403, b"")
            # A current-generation positive control on exactly the surviving
            # public document, through the identical generator and boundary.
            # Explicitly release the fixture's first-grant pause if no stale
            # request ever reached a committed grant.
            (tmp_path / "resume").touch()
            (tmp_path / "current-control").touch()
            status, body = request(port)
            assert status == 200
            assert json.loads(body) == payload
            assert_causal("current", witness(complete, (one,), by_doc[one]), False)
            eventually(lambda: leases() == (
                {(one, "acked")} if phase == "before-grant" else {(one, "acked"), (two, "acked")}
            ))
            with engine.begin() as conn:
                current = conn.execute(sa.text(
                    "SELECT document_id,state FROM public_generation_leases WHERE generation=:g"
                ), {"g": complete.generation}).all()
            assert [(str(d), status) for d, status in current] == [(one, "acked")]
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)
