"""Opt-in, request-local SQL and stage timing for read-only API profiling.

Set API_PROFILE_ENABLED=1 locally. Log output contains only request id, stage,
elapsed milliseconds, and SQL statement count; SQL text and parameters are never logged.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
import weakref
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from sqlalchemy import event

from app.db import get_engine


_log = logging.getLogger("app.api_profile")
_log.setLevel(logging.INFO)
_active: ContextVar[dict | None] = ContextVar("api_profile", default=None)
_attached_engines: weakref.WeakSet = weakref.WeakSet()
_attach_lock = threading.Lock()


def _count_statement(_conn, _cursor, _statement, _parameters, _context, _executemany):
    profile = _active.get()
    if profile is not None:
        profile["queries"] += 1


@contextmanager
def request_profile(endpoint: str):
    if os.getenv("API_PROFILE_ENABLED") != "1":
        yield
        return
    engine = get_engine()
    with _attach_lock:
        if engine not in _attached_engines:
            event.listen(engine, "before_cursor_execute", _count_statement)
            _attached_engines.add(engine)
    profile = {"id": uuid.uuid4().hex[:12], "queries": 0}
    token = _active.set(profile)
    start = time.perf_counter()
    try:
        yield
    finally:
        _log.info("api_profile endpoint=%s request_id=%s stage=total ms=%.3f queries=%d",
                  endpoint, profile["id"], (time.perf_counter() - start) * 1000,
                  profile["queries"])
        _active.reset(token)


@contextmanager
def stage(name: str):
    profile = _active.get()
    if profile is None:
        yield
        return
    start = time.perf_counter()
    queries = profile["queries"]
    try:
        yield
    finally:
        _log.info("api_profile request_id=%s stage=%s ms=%.3f queries=%d",
                  profile["id"], name, (time.perf_counter() - start) * 1000,
                  profile["queries"] - queries)


def profile_api(endpoint: str):
    def decorate(handler):
        @wraps(handler)
        def wrapped(*args, **kwargs):
            with request_profile(endpoint):
                return handler(*args, **kwargs)
        return wrapped
    return decorate


def measure(name: str, call):
    with stage(name):
        return call()
