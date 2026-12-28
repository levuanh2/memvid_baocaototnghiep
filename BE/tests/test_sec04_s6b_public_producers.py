"""Producer qualification: typed request, real projection, and actual boundary."""
from __future__ import annotations

import concurrent.futures
from dataclasses import replace
import json
import os
import signal
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from app.domains.auth.public_producer_inventory import ROUTE_GROUP, public_route_allowed
from app.domains.documents.public_publication import PublicPublication
from app.transport.public_boundary import GunicornPublicBoundary
from app.transport.public_read_producer import PublicReadProducer
from app.transport.public_request import PublicRequest, parse_public_request
from tests.test_sec04_s6b_gunicorn_boundary import APP, CONFIG, eventually, request
from tests.test_sec04_s6b_publication import db  # actual migrated disposable DB


DOC = "00000000-0000-0000-0000-000000000001"


def env(path, query="", **extra):
    return dict(PATH_INFO=path, QUERY_STRING=query, REQUEST_METHOD="GET", **extra)


@pytest.mark.parametrize("path,query,expected", [
    ("/", "", PublicRequest("fixture")),
    ("/sec04/public/catalog", "", PublicRequest("catalog")),
    (f"/sec04/public/documents/{DOC}/chunks", "limit=2&offset=1",
     PublicRequest("chunks", document_id=DOC, limit=2, offset=1)),
    ("/sec04/public/keyword", "q=h%E1%BB%8Dc+t%E1%BA%ADp&top_k=3",
     PublicRequest("keyword", query="học tập", limit=3)),
    ("/sec04/public/keyword", "q=+%C2%A0h%E1%BB%8Dc+t%E1%BA%ADp%C2%A0+",
     PublicRequest("keyword", query="học tập", limit=6)),
])
def test_validated_request_does_not_carry_wsgi_or_headers(path, query, expected):
    values = env(path, query, **{"gunicorn.socket": object(), "wsgi.input": object(),
                                 "HTTP_AUTHORIZATION": "fixture", "HTTP_COOKIE": "fixture"})
    got = parse_public_request(values)
    assert got == expected
    assert not hasattr(got, "__dict__")
    assert not hasattr(got, "environ")
    assert not hasattr(got, "headers")


@pytest.mark.parametrize("path,query,extra", [
    ("/sec04/public/catalog", "q=x", {}),
    ("/sec04/public/catalog", "", {"SCRIPT_NAME": "/nested"}),
    ("/sec04/public/catalog", "", {"CONTENT_LENGTH": "1"}),
    ("/sec04/public/catalog", "", {"HTTP_TRANSFER_ENCODING": "chunked"}),
    ("/sec04/public/keyword", "q=x&q=y", {}),
    ("/sec04/public/keyword", "q=%FF", {}),
    ("/sec04/public/keyword", "q=%A", {}),
    ("/sec04/public/keyword", "q=x%00", {}),
    ("/sec04/public/keyword", "q=%09x", {}),
    ("/sec04/public/keyword", "q=x%0A", {}),
    ("/sec04/public/keyword", "q=%0Dx", {}),
    ("/sec04/public/keyword", "q=x%1C", {}),
    ("/sec04/public/keyword", "q=x%7F", {}),
    ("/sec04/public/keyword", "q=x%09y", {}),
    ("/sec04/public/keyword", "q=x&top_k=51", {}),
    ("/sec04/public/keyword", "q=x&top_k=1&extra=2", {}),
    ("/sec04/public/keyword", "q=" + "a" * 600, {}),
    (f"/sec04/public/documents/{DOC}/chunks", "limit=0", {}),
    (f"/sec04/public/documents/{DOC}/chunks", "offset=-1", {}),
    (f"/sec04/public/documents/{DOC}/chunks/", "", {}),
    ("/sec04/public/documents/not-uuid/chunks", "", {}),
])
def test_invalid_request_values_refuse(path, query, extra):
    assert parse_public_request(env(path, query, **extra)) is None


def test_every_existing_corpus_result_surface_stays_unqualified():
    # Existing Flask inventory is exhaustively classified; no prefix/path
    # fallthrough to one of its legacy producers in the isolated dispatcher.
    for (endpoint, path, method), group in ROUTE_GROUP.items():
        if group in ("CONTROL", "AUTHENTICATION", "S5_ADMISSION"):
            continue
        assert not public_route_allowed(endpoint, path, method)
        assert parse_public_request(env(path)) is None, (endpoint, group)


def test_unsupported_real_route_cannot_invoke_arbitrary_factory():
    from gunicorn.http.wsgi import Response

    called = []
    def factory(value):
        called.append(value)
        raise AssertionError("unqualified factory")
    sock = object()
    response = Response(SimpleNamespace(method="GET", version=(1, 1)), sock, SimpleNamespace())
    gate = GunicornPublicBoundary(None, holder="unused", supervisor="unused",
                                 reply_factory=factory, enabled=True)
    values = env("/sec04/public/catalog", **{"gunicorn.socket": sock, "SERVER_PROTOCOL": "HTTP/1.1"})
    assert tuple(gate(values, response.start_response)) == ()
    assert response.status == "403 Forbidden"
    assert called == []


def test_disabled_public_producer_never_reads_projection():
    class NeverRead:
        def current_projection(self):
            raise AssertionError("disabled producer read")
    assert PublicReadProducer(NeverRead())(PublicRequest("catalog")) is None


def test_actual_projection_binds_all_dependencies_not_just_displayed_rows(db):
    engine, (one, two, private) = db
    svc = PublicPublication(engine, enabled=True)
    svc.publish(one)
    manifest = svc.publish(two)
    producer = PublicReadProducer(svc, enabled=True)
    req = parse_public_request(env("/sec04/public/keyword", "q=0&top_k=1"))
    reply = producer(req)
    payload = json.loads(b"".join(reply.units))
    assert [r["document_id"] for r in payload["results"]] == [one]
    assert {r.document_id for r in reply.all_sources} == {one, two}
    assert reply.manifest_sha256 == manifest.manifest_sha256
    assert all(manifest.supports(row) for row in reply.all_sources)
    assert private not in str(payload)
    nohit = producer(parse_public_request(env("/sec04/public/keyword", "q=absent")))
    assert json.loads(b"".join(nohit.units)) == {"results": []}
    assert {r.document_id for r in nohit.all_sources} == {one, two}
    page = producer(parse_public_request(env(f"/sec04/public/documents/{one}/chunks", "offset=2")))
    assert json.loads(b"".join(page.units))["chunks"] == []
    assert {r.document_id for r in page.all_sources} == {one}
    assert producer(parse_public_request(env(f"/sec04/public/documents/{private}/chunks"))) is None


def test_multi_chunk_projection_leases_every_sibling_even_if_undisplayed(db):
    engine, (one, two, private) = db
    # Independent UUID oracle from actual migrated DB, not the producer's
    # own evidence/document set. Add siblings before publication freezes them.
    marker_id = str(uuid4())
    with engine.begin() as conn:
        for doc, index, chunk_id, body in (
            (one, 1, marker_id, "onlyone marker"),
            (one, 2, str(uuid4()), "another sibling"),
            (two, 1, str(uuid4()), "second sibling"),
            (private, 1, str(uuid4()), "onlyone private sentinel"),
        ):
            conn.execute(sa.text(
                "INSERT INTO document_chunks(id,document_id,chunk_index,text) "
                "VALUES(:id,:doc,:idx,:body)"
            ), {"id": chunk_id, "doc": doc, "idx": index, "body": body})
        expected = {
            doc: {UUID(str(row)).int for row in conn.execute(sa.text(
                "SELECT id FROM document_chunks WHERE document_id=:doc"
            ), {"doc": doc}).scalars()}
            for doc in (one, two, private)
        }
    assert [len(expected[d]) for d in (one, two, private)] == [3, 2, 2]
    svc = PublicPublication(engine, enabled=True)
    svc.publish(one)
    manifest = svc.publish(two)
    producer = PublicReadProducer(svc, enabled=True)
    all_ids = expected[one] | expected[two]
    for req, wanted in (
        (PublicRequest("catalog"), all_ids),
        (PublicRequest("chunks", document_id=one, limit=1), expected[one]),
        (PublicRequest("chunks", document_id=one, offset=100), expected[one]),
        (PublicRequest("keyword", query="onlyone", limit=1), all_ids),
        (PublicRequest("keyword", query="nonexistent", limit=1), all_ids),
    ):
        reply = producer(req)
        assert reply is not None
        ids = [row.chunk_id for row in reply.all_sources]
        assert len(ids) == len(set(ids)) == len(wanted)
        assert set(ids) == wanted
        assert not set(ids) & expected[private]
        assert reply.manifest_sha256 == manifest.manifest_sha256
        assert all(manifest.supports(row) for row in reply.all_sources)
        payload = json.loads(b"".join(reply.units))
        if req.operation == "catalog":
            assert {d["document_id"] for d in payload["documents"]} == {one, two}
        elif req.operation == "chunks":
            assert payload["total"] == 3
            if req.offset == 100:
                assert payload["chunks"] == []
            else:
                assert len(payload["chunks"]) == 1
                assert UUID(payload["chunks"][0]["chunk_id"]).int in expected[one]
        elif req.query == "onlyone":
            assert [r["chunk_id"] for r in payload["results"]] == [marker_id]
        else:
            assert payload["results"] == []


def test_real_boundary_refuses_incomplete_declared_dependency_set(db, monkeypatch):
    from gunicorn.http.wsgi import Response
    engine, (one, two, _) = db
    svc = PublicPublication(engine, enabled=True)
    svc.publish(one)
    svc.publish(two)
    producer = PublicReadProducer(svc, enabled=True)
    actual_call = PublicReadProducer.__call__
    seen = []
    def incomplete(self, req):
        got = actual_call(self, req)
        seen.append(got)
        assert len(got.all_sources) == 2
        return replace(got, all_sources=got.all_sources[:1])
    monkeypatch.setattr(PublicReadProducer, "__call__", incomplete)
    sock = object()
    response = Response(SimpleNamespace(method="GET", version=(1, 1)), sock, SimpleNamespace())
    gate = GunicornPublicBoundary(svc, holder="unused", supervisor="unused",
                                 reply_factory=producer, enabled=True)
    # Independent oracle: generation refresh would be reached only after
    # qualification, so refusal is not accidentally caused by a failed grant.
    refresh_calls = []
    monkeypatch.setattr(gate, "refresh_generation", lambda: refresh_calls.append(True) or True)
    values = env("/sec04/public/catalog", **{"gunicorn.socket": sock, "SERVER_PROTOCOL": "HTTP/1.1"})
    assert tuple(gate(values, response.start_response)) == ()
    assert len(seen) == 1
    assert refresh_calls == []
    assert response.status == "403 Forbidden"
    assert response.response_length == 0
    with engine.begin() as conn:
        assert conn.execute(sa.text("SELECT count(*) FROM public_generation_leases")).scalar_one() == 0


def test_empty_public_document_cannot_fabricate_chunk_evidence(db):
    engine, (one, two, _) = db
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM document_chunks WHERE document_id=:d"), {"d": two})
    svc = PublicPublication(engine, enabled=True)
    svc.publish(one)
    svc.publish(two)
    producer = PublicReadProducer(svc, enabled=True)
    assert producer(PublicRequest("catalog")) is None
    assert producer(PublicRequest("keyword", query="0")) is None
    assert producer(PublicRequest("chunks", document_id=two)) is None
    assert producer(PublicRequest("chunks", document_id=one)) is not None


@pytest.mark.parametrize("worker_class", ["sync", "gthread"])
def test_actual_public_producers_grant_and_withdraw_under_real_gunicorn(db, tmp_path, worker_class):
    engine, (one, two, private) = db
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    svc.publish(one)
    manifest = svc.publish(two)
    # Same real publication/receipt transport hook as the existing joined
    # test, but NO injected reply factory: use the actual PublicReadProducer.
    config = CONFIG.replace("PublicGunicornHooks(context, factory, enabled=True)",
                            "PublicGunicornHooks(context, enabled=True)")
    assert config != CONFIG
    (tmp_path / "gunicorn_cfg.py").write_text(config)
    (tmp_path / "candidate.py").write_text(APP)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    child_env = dict(os.environ, SEC04_FIXTURE_DIR=str(tmp_path),
                     SEC04_FIXTURE_DB=engine.url.render_as_string(hide_password=False),
                     PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    with (tmp_path / "server.log").open("wb") as log:
        proc = subprocess.Popen([
            sys.executable, "-m", "gunicorn", "-c", str(tmp_path / "gunicorn_cfg.py"),
            "--chdir", str(tmp_path), "-b", f"127.0.0.1:{port}", "-w", "2",
            "-k", worker_class, "--threads", "2" if worker_class == "gthread" else "1",
            "--timeout", "20", "candidate:app",
        ], env=child_env, stdout=log, stderr=log, start_new_session=True)
        try:
            def active(generation):
                with engine.begin() as conn:
                    rows = conn.execute(sa.text(
                        "SELECT acknowledged_generation FROM public_serving_workers WHERE reaped_at IS NULL"
                    )).scalars().all()
                    return rows == [generation, generation]
            eventually(lambda: active(manifest.generation))
            # No lease or legacy data when an unqualified producer is requested.
            for path in ("/", "/query-status/fixture", "/api/documents",
                         f"/api/documents/{one}/chunks",
                         f"/sec04/public/documents/{private}/chunks"):
                assert request(port, path) == (403, b"")
            assert not (tmp_path / "first-grant").exists()
            with engine.begin() as conn:
                assert conn.execute(sa.text("SELECT count(*) FROM public_generation_leases")).scalar_one() == 0

            # Ranking depends on both public sources, although only one is shown.
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                job = pool.submit(request, port, "/sec04/public/keyword?q=0&top_k=1")
                try:
                    eventually(lambda: (tmp_path / "first-grant").is_file())
                    with engine.begin() as conn:
                        leased = conn.execute(sa.text(
                            "SELECT document_id,state FROM public_generation_leases"
                        )).all()
                    assert {(str(d), s) for d, s in leased} == {(one, "outstanding"), (two, "outstanding")}
                    marked = svc.begin_withdrawal(two)
                    assert svc.finish_withdrawal(two) is None
                finally:
                    (tmp_path / "resume").touch()
                status, body = job.result(timeout=20)
                assert status == 200
                assert [r["document_id"] for r in json.loads(body)["results"]] == [one]
            eventually(lambda: active(marked.generation))
            complete = svc.finish_withdrawal(two)
            assert complete is not None
            eventually(lambda: active(complete.generation))
            status, body = request(port, "/sec04/public/catalog")
            assert status == 200
            assert [r["document_id"] for r in json.loads(body)["documents"]] == [one]
            status, body = request(port, f"/sec04/public/documents/{one}/chunks")
            assert status == 200
            assert [r["text"] for r in json.loads(body)["chunks"]] == ["synthetic text 0"]
            assert request(port, f"/sec04/public/documents/{two}/chunks") == (403, b"")
            def later_receipts():
                with engine.begin() as conn:
                    later = conn.execute(sa.text(
                        "SELECT document_id,state FROM public_generation_leases WHERE generation=:g"
                    ), {"g": complete.generation}).all()
                # HTTP receipt can precede the post-write DB ACK. Observe the
                # authoritative receipt, rather than treating HTTP read as ACK.
                return [(str(d), s) for d, s in later] == [(one, "acked"), (one, "acked")]
            eventually(later_receipts)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)
