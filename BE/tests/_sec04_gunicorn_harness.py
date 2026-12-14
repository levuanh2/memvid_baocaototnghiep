"""Gunicorn harness for the SEC-04 adapter cases (test-only).

Runs a real Gunicorn arbiter with the hooks in `_sec04_gunicorn_conf.py` around the fixture
gate (`_sec04_publication_fixture:gunicorn_app()`), loopback only, with a lease store that
is either a SQLite file or a local PostgreSQL cluster.
"""
from __future__ import annotations

import http.client
import os
import socket
import subprocess
import sys
import time
import uuid

import _sec04_publication_fixture as fx

TESTS = os.path.dirname(os.path.abspath(__file__))
DOC = "doc-public-g"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(pred, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


class Gunicorn:
    def __init__(self, tmp_path, worker_class, timeout, store=None, doc=DOC):
        if store is None:
            store = fx.Store(str(tmp_path / "sec04g.sqlite"))
            store.init([doc])
            store_env = {"SEC04_STORE": store.path}
        else:                                 # PgStore
            store_env = {"SEC04_PG_HOST": store.conn["host"], "SEC04_PG_PORT": store.conn["port"]}
        self.store = store
        # Every worker event names the arbiter that started it (SEC04_ARBITER, set below and
        # inherited by its workers), so a shared store cannot mix two arbiters' workers.
        self.arbiter = uuid.uuid4().hex
        self.pause = str(tmp_path / "pause")
        self.port = _free_port()
        env = dict(os.environ, SEC04_ARBITER=self.arbiter, SEC04_DOC=doc, SEC04_PAUSE_FILE=self.pause, **store_env)
        cmd = [sys.executable, "-m", "gunicorn", "-c", os.path.join(TESTS, "_sec04_gunicorn_conf.py"),
               "--chdir", TESTS, "-w", "1", "-k", worker_class, "--timeout", str(timeout),
               "-b", f"127.0.0.1:{self.port}", "--log-level", "warning"]
        if worker_class == "gthread":
            cmd += ["--threads", "4"]
        self.proc = subprocess.Popen(cmd + ["_sec04_publication_fixture:gunicorn_app()"], env=env)
        assert wait(self._up, 30), "gunicorn did not start"

    def _up(self):
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                return bool(self.workers())
        except OSError:
            return False

    def workers(self):
        out = []
        for e in self.store.events():
            if e[1] == "worker_started":
                inst, pid, arbiter = e[5].split(":")
                if arbiter == self.arbiter:
                    out.append((inst, pid))
        return out

    def get(self, trace, box):
        try:
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=40)
            c.request("GET", f"/doc?trace={trace}")
            r = c.getresponse()
            box["status"], box["body"] = r.status, r.read()
            c.close()
        except Exception as exc:          # a killed worker drops the connection
            box["error"] = repr(exc)

    def stop(self):
        if os.path.exists(self.pause):
            os.remove(self.pause)
        self.proc.terminate()
        try:
            self.proc.wait(20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(10)


