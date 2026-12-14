"""SEC-04 publication-boundary fixture: synthetic, test-only, stdlib-only.

This is NOT product runtime. It models the 2c design (grants, receipts, fencing) so the
ordering claims can be checked against a real WSGI server with invented payloads.

What it models:
- `Store`: one SQLite file shared by every thread and process of a test. It holds the
  document state, the leases, the worker registry and ONE event log whose
  `seq INTEGER PRIMARY KEY AUTOINCREMENT` is the only ordering source. Every write runs
  in `BEGIN IMMEDIATE`, so SQLite serializes them and `seq` follows commit order. No
  ordering is inferred from two clocks.
- `PublicationGate`: the outermost WSGI layer. Every unit of document data is granted a
  lease before it is yielded to the server. A lease gets an `acked` receipt only when the
  server resumes the iterator after taking the unit, and an `ended` receipt only when the
  gate's own generator has been closed in the thread that iterated it, so it can never
  yield again. Anything else leaves the lease `outstanding` until a trusted fence.
- `RecordingHandlerMixin`: wraps the server's socket file, so a `server_accept` event is
  committed only after the server's own write of a unit's bytes has returned.
- `Supervisor`: spawns gate workers as child processes with a unique instance id, and
  fences a worker only when it has reaped that exact child itself.

SQLite stands in for Postgres here: its database-wide write lock is stronger than the
row lock (`FOR SHARE`) the design names. Postgres semantics are not demonstrated.
"""
from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass

MARKER = re.compile(rb"<<U:([0-9a-f]{32}):(\d+)>>")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (id TEXT PRIMARY KEY, state TEXT NOT NULL, revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS leases (lease_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL,
    holder TEXT NOT NULL, trace TEXT NOT NULL, unit INTEGER NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS workers (instance_id TEXT PRIMARY KEY, pid INTEGER, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
    trace TEXT, doc_id TEXT, unit INTEGER, detail TEXT);
"""


class Store:
    def __init__(self, path: str):
        self.path = path

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _tx(self, fn):
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                out = fn(conn)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
            return out
        finally:
            conn.close()

    @staticmethod
    def _event(conn, kind, trace=None, doc_id=None, unit=None, detail=None):
        conn.execute("INSERT INTO events(kind, trace, doc_id, unit, detail) VALUES (?,?,?,?,?)",
                     (kind, trace, doc_id, unit, detail))

    def init(self, docs=()):
        conn = self._conn()
        try:
            conn.executescript(_SCHEMA)
        finally:
            conn.close()
        for d in docs:
            self._tx(lambda c, d=d: c.execute("INSERT INTO docs VALUES (?, 'public', 1)", (d,)))

    # Grants and receipts (gate side)
    def grant(self, doc_id, holder, trace, unit):
        def fn(c):
            row = c.execute("SELECT state FROM docs WHERE id=?", (doc_id,)).fetchone()
            if row is None or row[0] != "public":
                self._event(c, "grant_refused", trace, doc_id, unit, row[0] if row else "missing")
                return None
            lease_id = uuid.uuid4().hex
            c.execute("INSERT INTO leases VALUES (?,?,?,?,?, 'outstanding')",
                      (lease_id, doc_id, holder, trace, unit))
            self._event(c, "grant", trace, doc_id, unit, lease_id)
            return lease_id
        return self._tx(fn)

    def receipt(self, lease_id, kind, holder):
        """Only the incarnation that holds the lease can write its receipt, and only while
        the lease is outstanding; a late or foreign receipt is recorded and ignored."""
        assert kind in ("acked", "ended")

        def fn(c):
            n = c.execute("UPDATE leases SET state=? WHERE lease_id=? AND holder=? AND state='outstanding'",
                          (kind, lease_id, holder)).rowcount
            row = c.execute("SELECT trace, doc_id, unit FROM leases WHERE lease_id=?", (lease_id,)).fetchone()
            self._event(c, kind if n else kind + "_ignored", row[0], row[1], row[2], lease_id)
        self._tx(fn)

    def server_accept(self, trace, unit):
        self._tx(lambda c: self._event(c, "server_accept", trace, None, unit))

    def note(self, kind, trace=None, detail=None):
        self._tx(lambda c: self._event(c, kind, trace, None, None, detail))

    # Withdrawal (owner side)
    def begin_withdrawal(self, doc_id):
        def fn(c):
            c.execute("UPDATE docs SET state='withdrawing' WHERE id=? AND state='public'", (doc_id,))
            self._event(c, "withdrawing", None, doc_id)
        self._tx(fn)

    def try_finalize(self, doc_id) -> str:
        def fn(c):
            (n,) = c.execute("SELECT count(*) FROM leases WHERE doc_id=? AND state='outstanding'",
                             (doc_id,)).fetchone()
            if n:
                self._event(c, "finalize_pending", None, doc_id, None, str(n))
                return "pending"
            upd = c.execute("UPDATE docs SET state='private', revision=revision+1 "
                            "WHERE id=? AND state='withdrawing'", (doc_id,)).rowcount
            if upd != 1:            # never withdrawn, or already final: no transition
                self._event(c, "finalize_noop", None, doc_id)
                return "noop"
            self._event(c, "finalized", None, doc_id)
            return "finalized"
        return self._tx(fn)

    # Worker registry and fencing (supervisor side)
    def register_worker(self, instance_id, pid):
        self._tx(lambda c: c.execute("INSERT INTO workers VALUES (?,?, 'running')", (instance_id, pid)))

    def fence(self, instance_id):
        """Lease-specific fence for one incarnation: it covers exactly the leases that this
        instance id holds outstanding now, and is recorded once. A repeated (stale) fence
        for the same incarnation changes nothing; leases of any other incarnation are never
        touched, whatever its pid."""
        def fn(c):
            row = c.execute("SELECT state FROM workers WHERE instance_id=?", (instance_id,)).fetchone()
            if row is None or row[0] != "running":
                self._event(c, "fence_rejected", None, None, None, instance_id)
                return None
            leases = [r[0] for r in c.execute(
                "SELECT lease_id FROM leases WHERE holder=? AND state='outstanding'", (instance_id,))]
            c.execute("UPDATE workers SET state='confirmed_dead' WHERE instance_id=?", (instance_id,))
            for lid in leases:
                c.execute("UPDATE leases SET state='fenced' WHERE lease_id=? AND state='outstanding'", (lid,))
            self._event(c, "fenced", None, None, None, instance_id + ":" + ",".join(leases))
            return leases
        return self._tx(fn)

    # Reads
    def events(self, trace=None):
        conn = self._conn()
        try:
            q = "SELECT seq, kind, trace, doc_id, unit, detail FROM events"
            rows = conn.execute(q + (" WHERE trace=? OR trace IS NULL" if trace else "") + " ORDER BY seq",
                                (trace,) if trace else ()).fetchall()
            return rows
        finally:
            conn.close()

    def doc_state(self, doc_id):
        conn = self._conn()
        try:
            st, rev = conn.execute("SELECT state, revision FROM docs WHERE id=?", (doc_id,)).fetchone()
            return st, int(rev)
        finally:
            conn.close()

    def lease_states(self, trace):
        conn = self._conn()
        try:
            return [r[0] for r in conn.execute(
                "SELECT state FROM leases WHERE trace=? ORDER BY unit", (trace,)).fetchall()]
        finally:
            conn.close()


@dataclass(frozen=True)
class Unit:
    """One unit of document data. Only Units are publishable through the gate."""
    doc_id: str
    trace: str
    index: int
    filler: bytes = b"x" * 64

    def payload(self) -> bytes:
        return b"<<U:" + self.trace.encode() + b":" + str(self.index).encode() + b">>" + self.filler + b"\n"


class UnmediatedDelivery(RuntimeError):
    """Raised for a delivery path the gate does not mediate (write callable, redirect)."""


class PublicationGate:
    """Outermost WSGI layer for the anonymous public surface (fixture)."""

    def __init__(self, app, store: Store, instance_id: str, after_grant=None):
        self.app, self.store, self.instance_id = app, store, instance_id
        self.after_grant = after_grant or (lambda unit, lease: None)

    def __call__(self, environ, start_response):
        env = dict(environ)
        env.pop("wsgi.file_wrapper", None)          # no server-managed file output
        held = {}

        def gated_start_response(status, headers, exc_info=None):
            if status[:1] == "3" or any(k.lower() == "location" for k, _ in headers):
                raise UnmediatedDelivery("redirect or capability URL on the anonymous surface")
            held["args"] = (status, headers, exc_info)

            def write(_data):
                raise UnmediatedDelivery("the WSGI write() callable is not mediated")
            return write

        try:
            inner = self.app(env, gated_start_response)
        except UnmediatedDelivery as exc:
            self.store.note("refused_unmediated", detail=str(exc))
            start_response("403 Forbidden", [("Content-Type", "text/plain")])
            return [b"refused"]
        return _GatedBody(self, inner, held, start_response)


class _GatedBody:
    """Iterable returned to the server. The real start_response is called only after the
    first unit's lease is granted, so a refused first grant sends 403 and no data."""

    def __init__(self, gate, inner, held, start_response):
        self.gate, self.inner, self.held, self.start_response = gate, inner, held, start_response
        self._gen = self._run()

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._gen)

    def close(self):
        self._gen.close()

    def _run(self):
        g, store = self.gate, self.gate.store
        outstanding = None
        iter_thread = threading.get_ident()
        clean = False
        started = False
        it = iter(self.inner)
        try:
            while True:
                try:
                    item = next(it)
                except StopIteration:
                    clean = True
                    break
                if not isinstance(item, Unit):
                    store.note("refused_unmediated", detail="non-Unit body item")
                    break
                lease = store.grant(item.doc_id, g.instance_id, item.trace, item.index)
                if lease is None:
                    break
                if not started:
                    status, headers, exc_info = self.held.get("args", ("200 OK", [], None))
                    self.start_response(status, list(headers) + [("X-Sec04-Holder", g.instance_id)], exc_info)
                    started = True
                g.after_grant(item, lease)
                outstanding = lease
                yield item.payload()
                # The server resumed us: it has taken (written) the unit above.
                store.receipt(outstanding, "acked", g.instance_id)
                outstanding = None
            if not started:
                status = "403 Forbidden" if not clean else self.held.get("args", ("200 OK",))[0]
                self.start_response(status, [("Content-Type", "text/plain")])
        finally:
            # Reached on clean completion, on a refused grant, on GeneratorExit from close(),
            # or on an exception thrown in. Once this generator is finalized it cannot yield.
            if outstanding is not None:
                if threading.get_ident() == iter_thread:
                    store.receipt(outstanding, "ended", self.gate.instance_id)
                else:
                    store.note("ambiguous_close", detail=outstanding)   # leave it outstanding
            close = getattr(self.inner, "close", None)
            if close:
                close()


class RecordingHandlerMixin:
    """Wraps the server's socket file. Must come before the server's handler class."""
    store: Store = None

    def setup(self):
        super().setup()
        self.wfile = _RecordingWriter(self.wfile, self.store)


class _RecordingWriter:
    def __init__(self, raw, store):
        self.raw, self.store = raw, store

    def write(self, data):
        n = self.raw.write(data)
        for m in MARKER.finditer(bytes(data)):
            self.store.server_accept(m.group(1).decode(), int(m.group(2)))
        return n

    def __getattr__(self, name):
        return getattr(self.raw, name)


def make_wsgiref_server(app, store):
    from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
    from socketserver import ThreadingMixIn

    class Handler(RecordingHandlerMixin, WSGIRequestHandler):
        def log_message(self, *a):
            pass
    Handler.store = store

    class Server(ThreadingMixIn, WSGIServer):
        daemon_threads = True
    return make_server("127.0.0.1", 0, app, server_class=Server, handler_class=Handler)


def make_werkzeug_server(app, store):
    from werkzeug.serving import WSGIRequestHandler, make_server

    class Handler(RecordingHandlerMixin, WSGIRequestHandler):
        def log_request(self, *a, **k):
            pass
    Handler.store = store
    return make_server("127.0.0.1", 0, app, threaded=True, request_handler=Handler)


def stream_app(doc_id, n_units, pace=0.0):
    """Synthetic app: n_units units for doc_id; trace from the query string."""
    def app(environ, start_response):
        trace = environ.get("QUERY_STRING", "").partition("trace=")[2][:32]
        start_response("200 OK", [("Content-Type", "application/octet-stream")])

        def gen():
            for i in range(n_units if n_units >= 0 else 10 ** 9):
                if pace:
                    time.sleep(pace)
                yield Unit(doc_id, trace, i)
        return gen()
    return app


def ordinary_app(doc_id):
    def app(environ, start_response):
        trace = environ.get("QUERY_STRING", "").partition("trace=")[2][:32]
        start_response("200 OK", [("Content-Type", "application/octet-stream")])
        return [Unit(doc_id, trace, 0)]
    return app


class Supervisor:
    """Spawns gate workers and fences only workers it spawned and reaped itself."""

    def __init__(self, store: Store):
        self.store = store
        self.children: dict[str, subprocess.Popen] = {}

    def spawn(self, doc_id, pause_after_grant: float):
        # Supervisor-issued incarnation id: random per spawn, never reused, independent of
        # the pid (which the OS may reuse) and of the host's boot id.
        instance_id = uuid.uuid4().hex
        proc = subprocess.Popen(
            [sys.executable, "-I", os.path.abspath(__file__), "worker", self.store.path,
             instance_id, doc_id, str(pause_after_grant)],
            stdout=subprocess.PIPE, text=True)
        port = int(proc.stdout.readline().strip())
        self.children[instance_id] = proc
        self.store.register_worker(instance_id, proc.pid)
        return instance_id, port

    def confirm_dead(self, instance_id) -> str:
        proc = self.children.get(instance_id)
        if proc is None:
            return "ambiguous"            # not a worker this supervisor owns: no fence
        if proc.poll() is None:
            return "alive"                # still running: no fence
        covered = self.store.fence(instance_id)   # reaped by us, this exact incarnation
        return "stale" if covered is None else "fenced"

    def shutdown(self):
        for p in self.children.values():
            if p.poll() is None:
                p.kill()
                p.wait()


def _worker_main(path, instance_id, doc_id, pause):
    store = Store(path)

    def after_grant(unit, lease):
        time.sleep(float(pause))
    gate = PublicationGate(stream_app(doc_id, 3), store, instance_id, after_grant=after_grant)
    srv = make_wsgiref_server(gate, store)
    print(srv.server_address[1], flush=True)
    srv.serve_forever()


if __name__ == "__main__" and len(sys.argv) >= 6 and sys.argv[1] == "worker":
    _worker_main(*sys.argv[2:6])


def store_from_env():
    """The lease store named by the environment: PostgreSQL (`SEC04_PG_HOST`,
    `SEC04_PG_PORT`, see `_sec04_pg_store`) or the SQLite file in `SEC04_STORE`."""
    if os.environ.get("SEC04_PG_HOST"):
        from _sec04_pg_store import PgStore
        return PgStore(os.environ["SEC04_PG_HOST"], os.environ["SEC04_PG_PORT"])
    return Store(os.environ["SEC04_STORE"])


def gunicorn_app():
    """Factory for the Gunicorn adapter cases (`module:gunicorn_app()`). Gunicorn calls it
    in the worker after `post_fork`, so the supervisor-issued incarnation id is in the
    environment. A pause file holds the gate between grant and `yield` while it exists."""
    store = store_from_env()
    pause_file = os.environ.get("SEC04_PAUSE_FILE", "")

    def after_grant(unit, lease):
        while pause_file and os.path.exists(pause_file):
            time.sleep(0.02)
    return PublicationGate(stream_app(os.environ["SEC04_DOC"], 3), store,
                           os.environ["SEC04_INSTANCE"], after_grant=after_grant)
