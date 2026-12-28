"""Default-off, dedicated public response boundary for an isolated Gunicorn worker.

No product route, middleware, deployment, credential source, or anonymous
principal is installed here. Only a trusted factory can create a reply whose
source evidence covers the entire result, not just its displayed citations.
"""
from __future__ import annotations

from threading import get_ident
from uuid import uuid4

from app.domains.documents.public_publication import PublicPublication
from shared.interfaces.rag import PublicRegistryScope
from app.transport.public_read_producer import PublicReadProducer
from app.transport.public_reply import PublicReply
from app.transport.public_request import parse_public_request


QUALIFIED_GUNICORN_VERSION = "27.0.1"


class BoundaryAbort(OSError):
    """Fixed error: close a possibly partially sent response, no new body."""


def _deny(start_response):
    start_response("403 Forbidden", [("Content-Length", "0"), ("Cache-Control", "no-store")])
    return ()


class GunicornPublicBoundary:
    """Outermost WSGI app for dedicated synthetic/public candidates only.

    The real Gunicorn response object is passed as the bound start_response.
    Wrap that instance's actual write; never treat iterator resume as a receipt.
    No generic WSGI sub-app, raw headers, file wrapper, or write() callback is
    provided as explicit output capabilities to the trusted reply factory.
    Only validated immutable request values reach the factory, not WSGI or
    transport handles. The named real-read operations require the concrete
    qualified PublicReadProducer; arbitrary fixture factories are restricted
    to the dedicated root fixture. This remains trusted application code, not
    a sandbox for untrusted Python. Returned reply data alone is consumed here.
    Each unit uses a fresh committed lease over the same complete result
    provenance. No cross-request/thread release.
    """
    def __init__(self, service: PublicPublication, *, holder: str, supervisor: str,
                 reply_factory, enabled: bool = False):
        self._service = service
        self._holder = holder
        self._supervisor = supervisor
        self._factory = reply_factory
        self._enabled = enabled is True

    def refresh_generation(self) -> bool:
        if not self._enabled:
            return False
        try:
            _, _, manifest = self._service.current_projection()
            return self._service.acknowledge_generation(
                holder=self._holder, supervisor=self._supervisor,
                generation=manifest.generation, manifest_sha256=manifest.manifest_sha256)
        except Exception:
            return False

    def __call__(self, environ, start_response):
        if not self._enabled:
            return _deny(start_response)
        try:
            import gunicorn
            from gunicorn.http.wsgi import Response
            # Deliberately pinned to the inspected and joined-tested implementation.
            # Other versions/classes need explicit qualification before activation.
            response = getattr(start_response, "__self__", None)
            if (gunicorn.__version__ != QUALIFIED_GUNICORN_VERSION or type(response) is not Response
                    or getattr(start_response, "__func__", None) is not Response.start_response
                    or getattr(response.write, "__func__", None) is not Response.write
                    or environ.get("gunicorn.socket") is not response.sock
                    or environ.get("SERVER_PROTOCOL") not in ("HTTP/1.0", "HTTP/1.1")
                    or environ.get("REQUEST_METHOD") != "GET"):
                return _deny(start_response)
            request = parse_public_request(environ)
            if request is None:
                return _deny(start_response)
            real_read = request.operation != "fixture"
            if real_read != (type(self._factory) is PublicReadProducer):
                return _deny(start_response)
            reply = self._factory(request)
            if (type(reply) is not PublicReply or type(reply.scope) is not PublicRegistryScope
                    or reply.scope.denied or type(reply.all_sources) is not tuple or not reply.all_sources
                    or type(reply.units) is not tuple or not reply.units or len(reply.units) > 128
                    or any(type(unit) is not bytes or not 0 < len(unit) <= 65536 for unit in reply.units)
                    or (real_read and
                        {(item.document_id, item.visibility_revision, item.video_stem)
                         for item in reply.all_sources} != set(reply.scope.documents))
                    or not self.refresh_generation()):
                return _deny(start_response)
        except Exception:
            return _deny(start_response)

        return self._iterator(response, start_response, reply, real_read=real_read)

    def _iterator(self, response, start_response, reply, *, real_read):
        owner_thread = get_ident()
        original_write = response.write
        pending = None
        entered_write = False
        finished = False
        started = False

        def checked_write(data):
            nonlocal pending, entered_write
            if finished or get_ident() != owner_thread or pending is None:
                raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")
            lease, expected = pending
            if data is not expected or entered_write:
                raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")
            entered_write = True
            before = response.sent
            # Actual Gunicorn Response.write may throw or truncate. An unknown
            # write outcome retains the lease until the trusted reap path.
            original_write(data)
            if response.sent - before != len(expected):
                raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")
            if not self._service.record_boundary_receipt(lease, holder=self._holder, kind="acked"):
                raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")
            pending = None

        def refused_file(_):
            raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")

        # Scope the wrapper to this concrete response object, not global
        # Gunicorn classes or any authenticated request.
        response.write = checked_write
        response.write_file = refused_file
        try:
            for data in reply.units:
                if get_ident() != owner_thread or pending is not None:
                    raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")
                lease = self._service.grant(
                    unit_id=str(uuid4()), holder=self._holder,
                    generation=reply.scope.generation, manifest_sha256=reply.manifest_sha256,
                    scope=reply.scope, evidence=reply.all_sources)
                if lease is None:
                    if not started:
                        _deny(start_response)
                        return
                    raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")
                pending = (lease, data)
                entered_write = False
                if not started:
                    start_response("200 OK", [("Content-Type", "application/json" if real_read else "application/octet-stream"),
                                              ("Cache-Control", "no-store"),
                                              ("Content-Length", str(sum(map(len, reply.units))))])
                    started = True
                yield data
                if pending is not None:
                    raise BoundaryAbort("PUBLIC_BOUNDARY_ABORT")
        finally:
            finished = True
            # Only the same iteration thread, before any write was attempted,
            # can establish that this unit will never be handed off. For an
            # uncertain write or cross-thread close the lease stays outstanding.
            if get_ident() == owner_thread and pending is not None and not entered_write:
                self._service.record_boundary_receipt(pending[0], holder=self._holder, kind="ended")
