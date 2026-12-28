"""Actual disposable Gunicorn + PostgreSQL boundary, no product routes or models."""
from __future__ import annotations

import concurrent.futures
import http.client
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

import pytest
import sqlalchemy as sa

from app.domains.documents.public_publication import PublicPublication
from tests.test_sec04_s6b_publication import db  # fixture only


def eventually(check, seconds=12):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.025)  # observe specific evidence; never establishes correctness
    raise AssertionError("controlled boundary event not observed")


CONFIG = """
import os, time
from contextlib import contextmanager
from pathlib import Path
from app.domains.documents.public_publication import PublicPublication, create_publication_engine
from app.transport.public_boundary import PublicReply
from app.transport.public_gunicorn_hooks import PublicGunicornHooks
from shared.interfaces.rag import PublicRegistryScope

control = Path(os.environ["SEC04_FIXTURE_DIR"])
class PausedGrant(PublicPublication):
    def grant(self, **kwargs):
        lease = super().grant(**kwargs)
        if lease is not None and not (control / "first-grant").exists():
            (control / "first-grant").write_text(str(os.getpid()))
            deadline = time.monotonic() + 20
            while not (control / "resume").exists() and time.monotonic() < deadline:
                time.sleep(.02)
            if not (control / "resume").exists():
                raise RuntimeError("fixture event timeout")
        return lease

    def record_boundary_receipt(self, lease, **kwargs):
        if (control / "receipt-failure").exists():
            return False
        return super().record_boundary_receipt(lease, **kwargs)

@contextmanager
def context():
    engine = create_publication_engine(os.environ["SEC04_FIXTURE_DB"], enabled=True)
    try:
        yield PausedGrant(engine, enabled=True, boundary_enabled=True)
    finally:
        engine.dispose()

def factory(service):
    def reply(request):
        from app.transport.public_request import PublicRequest
        assert request == PublicRequest("fixture")
        (control / "factory-invoked").touch()
        _, store, manifest = service.current_projection()
        rows = tuple(store._chunks.values())
        scope = PublicRegistryScope.checked(manifest.generation, sorted({
            (r.document_id, r.visibility_revision, r.video_stem) for r in rows
        }))
        return PublicReply(scope, manifest.manifest_sha256, rows, (b"first", b"second"))
    return reply

hooks = PublicGunicornHooks(context, factory, enabled=True)
pre_fork = hooks.pre_fork
post_worker_init = hooks.post_worker_init
worker_exit = hooks.worker_exit
child_exit = hooks.child_exit
"""

APP = "def app(environ, start_response):\n    raise AssertionError('unwrapped WSGI app must not run')\n"


def kill_fixture_worker(pid, proc):
    # The marker was written by the controlled grant in this worker; additionally
    # verify it is still a child of precisely our isolated server/process group.
    stat = Path(f"/proc/{pid}/stat").read_text()
    fields = stat.rsplit(")", 1)[1].split()
    assert int(fields[1]) == proc.pid and os.getpgid(pid) == proc.pid
    os.kill(pid, signal.SIGKILL)


def request(port, path="/", method="GET"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        c.request(method, path)
        r = c.getresponse()
        try:
            return r.status, r.read()
        except http.client.IncompleteRead as e:
            return r.status, e.partial
    except (OSError, http.client.HTTPException):
        return None, b""
    finally:
        c.close()


@pytest.mark.parametrize("worker_class,mode", [
    ("sync", "ack"), ("gthread", "ack"), ("gthread", "kill"),
    ("gthread", "failed-receipt"), ("gthread", "multi-source"),
])
def test_real_gunicorn_worker_boundary_withdrawal(db, tmp_path, worker_class, mode):
    import gunicorn
    assert gunicorn.__version__ == "27.0.1", "boundary adapter requires exact qualified Gunicorn 27.0.1"
    engine, (doc, other, _) = db
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    manifest = svc.publish(doc)
    if mode == "multi-source":
        manifest = svc.publish(other)
    if mode == "failed-receipt":
        (tmp_path / "receipt-failure").touch()
    (tmp_path / "gunicorn_cfg.py").write_text(CONFIG)
    (tmp_path / "candidate.py").write_text(APP)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = dict(os.environ, SEC04_FIXTURE_DIR=str(tmp_path),
               SEC04_FIXTURE_DB=engine.url.render_as_string(hide_password=False),
               PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    with (tmp_path / "server.log").open("wb") as log:
        proc = subprocess.Popen([
            sys.executable, "-m", "gunicorn", "-c", str(tmp_path / "gunicorn_cfg.py"),
            "--chdir", str(tmp_path), "-b", f"127.0.0.1:{port}", "-w", "2",
            "-k", worker_class, "--threads", "2" if worker_class == "gthread" else "1",
            "--timeout", "20", "candidate:app",
        ], env=env, stdout=log, stderr=log, start_new_session=True)
        try:
            def active(generation):
                with engine.begin() as con:
                    rows = con.execute(sa.text(
                        "SELECT acknowledged_generation FROM public_serving_workers WHERE reaped_at IS NULL"
                    )).scalars().all()
                    return len(rows) == 2 and rows == [generation, generation]
            eventually(lambda: active(manifest.generation))
            assert not (tmp_path / "factory-invoked").exists()
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(request, port)
                eventually(lambda: (tmp_path / "first-grant").exists()
                           and (tmp_path / "first-grant").read_text().strip().isdigit())
                assert (tmp_path / "factory-invoked").is_file()
                with engine.begin() as con:
                    leased = con.execute(sa.text(
                        "SELECT holder,document_id FROM public_generation_leases WHERE state='outstanding'"
                    )).all()
                    assert len({row[0] for row in leased}) == 1
                    holder = leased[0][0]
                    assert {str(row[1]) for row in leased} == ({doc, other} if mode == "multi-source" else {doc})
                marked = svc.begin_withdrawal(doc)
                assert svc.finish_withdrawal(doc) is None
                # Both paths use actual arbiter/transport events, not fixture receipts.
                if mode == "kill":
                    pid = int((tmp_path / "first-grant").read_text())
                    kill_fixture_worker(pid, proc)
                    status, body = result.result(timeout=15)
                    assert body == b""
                else:
                    (tmp_path / "resume").touch()
                    status, body = result.result(timeout=15)
                    assert status == 200 and body == b"first"
                if mode == "failed-receipt":
                    # The real server wrote the first unit but the boundary could
                    # not confirm its database receipt. No second unit; a new
                    # acknowledgement cannot clear the outstanding claim.
                    assert svc.finish_withdrawal(doc) is None
                    with engine.begin() as con:
                        assert con.execute(sa.text(
                            "SELECT state FROM public_generation_leases WHERE holder=:h"),
                            {"h": holder}).scalar_one() == "outstanding"
                    (tmp_path / "receipt-failure").unlink()
                    kill_fixture_worker(int((tmp_path / "first-grant").read_text()), proc)
                eventually(lambda: active(marked.generation))
                with engine.begin() as con:
                    state = con.execute(sa.text(
                        "SELECT state FROM public_generation_leases WHERE holder=:holder"
                    ), {"holder": holder}).scalars().all()
                    expected = "fenced" if mode in ("kill", "failed-receipt") else "acked"
                    assert state == [expected] * (2 if mode == "multi-source" else 1)
                completed = svc.finish_withdrawal(doc)
                assert completed is not None
                if mode == "multi-source":
                    # The second still-public source remains a positive control;
                    # fresh grants cannot bind the withdrawn document.
                    assert tuple(item[0] for item in completed.documents) == (other,)
                    eventually(lambda: active(completed.generation))
                    assert request(port) == (200, b"firstsecond")
                    with engine.begin() as con:
                        assert {str(r[0]) for r in con.execute(sa.text(
                            "SELECT document_id FROM public_generation_leases WHERE generation=:g"),
                            {"g": completed.generation})} == {other}
                else:
                    assert completed.documents == ()
                    status, body = request(port)
                    assert status == 403 and body == b""
        finally:
            # Only the locally launched throwaway process group.
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)


def test_default_off_and_unknown_response_never_invoke_reply_factory():
    from types import SimpleNamespace
    from gunicorn.http.wsgi import Response
    from app.transport.public_boundary import GunicornPublicBoundary

    factory_calls = []

    def observed_factory(environ):
        factory_calls.append(environ)
        # The fixed refusal may also catch this exception; the observed call
        # count, not the refusal alone, is the non-invocation oracle.
        raise AssertionError("factory must not run")

    for enabled in (False, True):
        responses = []

        def start(status, headers):
            responses.append((status, headers))

        boundary = GunicornPublicBoundary(None, holder="unused", supervisor="unused",
                                          reply_factory=observed_factory, enabled=enabled)
        assert tuple(boundary({"REQUEST_METHOD": "GET"}, start)) == ()
        assert factory_calls == []
        assert responses == [("403 Forbidden", [("Content-Length", "0"), ("Cache-Control", "no-store")])]

    # Real bound Gunicorn Response: each refusal has an independently observed
    # zero call count, including a fully qualified otherwise-valid disabled case.
    for enabled, method, protocol, matching_socket in (
        (False, "GET", "HTTP/1.1", True),
        (True, "POST", "HTTP/1.1", True),
        (True, "GET", "HTTP/2", True),
        (True, "GET", "HTTP/1.1", False),
    ):
        sock = object()
        response = Response(SimpleNamespace(method=method, version=(1, 1)), sock, SimpleNamespace())
        environ = {"REQUEST_METHOD": method, "SERVER_PROTOCOL": protocol,
                   "gunicorn.socket": sock if matching_socket else object()}
        boundary = GunicornPublicBoundary(None, holder="unused", supervisor="unused",
                                          reply_factory=observed_factory, enabled=enabled)
        assert tuple(boundary(environ, response.start_response)) == ()
        assert factory_calls == []
        assert response.status == "403 Forbidden"
        assert response.response_length == 0
        assert response.headers == [("Content-Length", "0"), ("Cache-Control", "no-store")]
