"""Explicit opt-in Gunicorn arbiter/worker hooks for a dedicated isolated app.

No runtime configuration imports this module. The injected service factory
returns a short-lived service context manager with a fresh dedicated engine.
The arbiter disposes its connections before fork. A worker keeps a separate
engine until its process exits. Unconfirmed reaps/DB commits hold withdrawal.
"""
from __future__ import annotations

from threading import Event, Thread
from uuid import uuid4

from app.transport.public_boundary import GunicornPublicBoundary, QUALIFIED_GUNICORN_VERSION
from app.transport.public_read_producer import PublicReadProducer


class PublicGunicornHooks:
    def __init__(self, service_context, reply_factory=None, *, enabled: bool = False):
        self._context = service_context
        self._reply_factory = reply_factory
        self._enabled = enabled is True
        self._supervisor = str(uuid4())
        self._registered = {}  # arbiter's exact worker objects only

    def pre_fork(self, server, worker):
        if not self._enabled:
            return
        import gunicorn
        from gunicorn.workers.gthread import ThreadWorker
        from gunicorn.workers.sync import SyncWorker
        if gunicorn.__version__ != QUALIFIED_GUNICORN_VERSION or type(worker) not in (SyncWorker, ThreadWorker):
            raise RuntimeError("PUBLIC_BOUNDARY_UNSUPPORTED")
        holder = str(uuid4())
        with self._context() as service:
            if not service.register_worker(holder=holder, supervisor=self._supervisor):
                raise RuntimeError("PUBLIC_WORKER_REGISTRATION_REFUSED")
        # Object identity lives in the arbiter and the forked child. No PID
        # identity reuse, worker timeout or bare process exit is sufficient.
        self._registered[id(worker)] = holder
        worker._sec04_holder = holder

    def post_worker_init(self, worker):
        if not self._enabled:
            return
        holder = self._registered.get(id(worker))
        if holder is None or getattr(worker, "_sec04_holder", None) != holder:
            raise RuntimeError("PUBLIC_WORKER_REGISTRATION_REFUSED")
        context = self._context()
        service = context.__enter__()  # in the child, never an inherited engine
        producer = (PublicReadProducer(service, enabled=True) if self._reply_factory is None
                    else self._reply_factory(service))
        gate = GunicornPublicBoundary(service, holder=holder, supervisor=self._supervisor,
                                     reply_factory=producer, enabled=True)
        worker.wsgi = gate
        stopping = Event()

        def observe():
            while not stopping.is_set():
                gate.refresh_generation()
                stopping.wait(0.5)  # only liveness; never expires a grant/fence

        observer = Thread(target=observe, name="sec04-generation-observer", daemon=True)
        observer.start()
        worker._sec04_runtime = (context, stopping, observer)

    def worker_exit(self, server, worker):
        # Worker-local cleanup, explicitly NOT a trusted reap receipt.
        runtime = getattr(worker, "_sec04_runtime", None)
        if runtime:
            context, stopping, observer = runtime
            stopping.set()
            observer.join(timeout=1)
            if not observer.is_alive():
                context.__exit__(None, None, None)

    def child_exit(self, server, worker):
        """Called only by Gunicorn Arbiter.reap_workers after its waitpid."""
        if not self._enabled:
            return
        holder = self._registered.get(id(worker))
        if holder is None or getattr(worker, "_sec04_holder", None) != holder:
            return
        with self._context() as service:
            if service.record_reaped_worker(holder=holder, supervisor=self._supervisor):
                self._registered.pop(id(worker), None)
        # Unknown/refused fence leaves the durable registry row (and any lease)
        # blocking withdrawal. No clock-based cleanup or fallback.
