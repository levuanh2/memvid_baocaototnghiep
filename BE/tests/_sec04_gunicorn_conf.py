"""Gunicorn server hooks for the SEC-04 adapter cases (test-only).

- `pre_fork` runs in the arbiter: it issues a random, never-reused incarnation id for the
  worker it is about to fork and records it.
- `post_fork` runs in the worker: it exports the id and wraps Gunicorn's own
  `Response.write`, so a `server_accept` event is committed after Gunicorn's write returns.
- `child_exit` runs in the arbiter after it has reaped that worker (`os.waitpid`): it is
  the authoritative lifecycle confirmation, and it fences exactly that incarnation.
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _sec04_publication_fixture as fx  # noqa: E402

_STORE = fx.store_from_env()


def pre_fork(server, worker):
    worker.sec04_id = uuid.uuid4().hex
    _STORE.register_worker(worker.sec04_id, None)


def post_fork(server, worker):
    os.environ["SEC04_INSTANCE"] = worker.sec04_id
    from gunicorn.http import wsgi
    original = wsgi.Response.write

    def write(self, arg):
        out = original(self, arg)
        for m in fx.MARKER.finditer(bytes(arg)):
            _STORE.server_accept(m.group(1).decode(), int(m.group(2)))
        return out
    wsgi.Response.write = write
    _STORE.note("worker_started",
                detail=f"{worker.sec04_id}:{os.getpid()}:{os.environ.get('SEC04_ARBITER', '')}")


def child_exit(server, worker):
    _STORE.fence(worker.sec04_id)
