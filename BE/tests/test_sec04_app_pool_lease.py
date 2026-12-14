"""SEC-04 2g: lease store through the app's own driver and pool, on a throwaway database.

The database is a local PostgreSQL cluster created for this module, reached over TCP on
127.0.0.1 as `sec04_lease_test`, and set as `TEST_DATABASE_URL` only for this module, so
`app.db.database_url()` and its guard pick it. It is never the CI service database, never
`DATABASE_URL`. All data is synthetic. Nothing here enables an anonymous runtime path.

Cases (2g items in brackets):
- the 2e withdrawal trace, through the fixture gate, with this store [1, 4];
- a grant blocked behind a row lock is refused by `lock_timeout`, with no lease [3];
- the anonymous budget is bounded: `max_overflow=0`, finite checkout timeout, at most
  `pool_size` backends under load, refusal when exhausted, the app engine unaffected [4];
- a terminated backend: the next grant runs on a replaced connection [7];
- unknown commit outcome before and after the server commits: refused, unresolved, not
  treated as finished or fenced; closed only by its own receipt or its own fence [5];
- a receipt write that fails raises, so the stream aborts [6];
- transaction-pooler settings and no session-level lock left behind [2].
Missing PostgreSQL or SQLAlchemy skips locally and fails on GitHub Actions.
"""
from __future__ import annotations

import http.client
import importlib.util
import os
import sys
import threading
import time
import uuid

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _sec04_ci import require  # noqa: E402
from _sec04_pg_cluster import Cluster, available  # noqa: E402

require(available(), "PostgreSQL server binaries not installed")
require(importlib.util.find_spec("sqlalchemy") is not None and importlib.util.find_spec("psycopg") is not None,
        "SQLAlchemy/psycopg not installed")

from sqlalchemy import text  # noqa: E402

import _sec04_publication_fixture as fx  # noqa: E402
from _sec04_sa_store import APP_NAME, LeaseUnavailable, SaLeaseStore, engine_kwargs  # noqa: E402
from test_sec04_gunicorn_pg_joined import (  # noqa: E402
    _assert_controlled_withdrawal_trace, _controlled_withdrawal)

DOCS = ["doc-a-trace", "doc-a-lock", "doc-a-pool", "doc-a-term", "doc-a-before", "doc-a-after",
        "doc-a-fence", "doc-a-receipt", "doc-a-pooler", "doc-a-own"]
_PG_ENV = ("PGHOSTADDR", "PGHOST", "PGPORT", "PGDATABASE", "PGSERVICE", "PGSERVICEFILE")


@pytest.fixture(scope="module")
def appdb():
    import app.db as appdb_mod
    c = Cluster(tcp=True)
    mp = pytest.MonkeyPatch()
    try:
        c.create_database("sec04_lease_test")
        for k in _PG_ENV:
            mp.delenv(k, raising=False)
        mp.setenv("TEST_DATABASE_URL", f"postgresql://postgres@127.0.0.1:{c.port}/sec04_lease_test")
        appdb_mod.reset_engine()
        yield appdb_mod
    finally:
        appdb_mod.reset_engine()
        mp.undo()
        c.stop()


@pytest.fixture(scope="module")
def store(appdb):
    s = SaLeaseStore()           # URL from app.db.database_url(): the app's guard applies
    s.init(DOCS)
    yield s
    s.dispose()


def _admin(appdb, sql, **params):
    """A statement on the application's own engine (the protected pool)."""
    with appdb.get_engine().begin() as c:
        return c.execute(text(sql), params)


def _terminate_store_backends(store):
    with store.engine.connect() as c:
        me = c.execute(text("SELECT pg_backend_pid()")).scalar()
        c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                       "WHERE application_name = :a AND pid <> :me"), dict(a=APP_NAME, me=me))
    store.engine.pool.dispose()


def _anon_backends(appdb):
    with appdb.get_engine().connect() as c:
        return c.execute(text("SELECT count(*) FROM pg_stat_activity WHERE application_name = :a"),
                         dict(a=APP_NAME)).scalar()


def test_url_comes_from_app_guard_and_driver(appdb, store):
    assert store.url == appdb.database_url()
    assert store.url.startswith("postgresql+psycopg://")
    assert store.url.endswith("/sec04_lease_test")
    assert store.engine.url.database == "sec04_lease_test"


def test_withdrawal_trace_through_gate_with_app_driver(store):
    doc = DOCS[0]
    inst = uuid.uuid4().hex
    store.register_worker(inst, None)
    gate_open = threading.Event()

    def after_grant(unit, lease):
        gate_open.wait(20)
    srv = fx.make_wsgiref_server(fx.PublicationGate(fx.stream_app(doc, 3), store, inst,
                                                    after_grant=after_grant), store)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def get(trace, box):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        c.request("GET", f"/doc?trace={trace}")
        r = c.getresponse()
        box["status"], box["body"] = r.status, r.read()
        c.close()
    try:
        trace = _controlled_withdrawal(store, doc, get, gate_open.clear, gate_open.set)
        _assert_controlled_withdrawal_trace(store, doc, trace, inst)
    finally:
        gate_open.set()
        srv.shutdown()
        srv.server_close()


def test_grant_behind_row_lock_is_refused_by_lock_timeout(appdb, store):
    doc = DOCS[1]
    trace = uuid.uuid4().hex
    eng = appdb.get_engine()
    with eng.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT 1 FROM docs WHERE id = :d FOR UPDATE"), dict(d=doc))
        before = store.refusals.get("lock_timeout", 0)
        t0 = time.monotonic()
        assert store.grant(doc, "inst-lock", trace, 0) is None
        elapsed = time.monotonic() - t0
        tx.rollback()
    assert store.refusals.get("lock_timeout", 0) == before + 1
    assert elapsed < 2.0, elapsed
    assert store.lease_states(trace) == []
    # The lock released, the same grant goes through.
    assert store.grant(doc, "inst-lock", trace, 1) is not None


def test_pool_settings_are_a_separate_bounded_budget(appdb, store):
    pool = store.engine.pool
    assert pool.size() == 2
    assert pool._max_overflow == 0
    assert pool._timeout == 1.0
    assert store.engine is not appdb.get_engine()
    kw = engine_kwargs("postgresql+psycopg://u@h:6543/x_test")
    assert kw["connect_args"]["prepare_threshold"] is None
    assert "prepare_threshold" not in engine_kwargs("postgresql+psycopg://u@h:5432/x_test")["connect_args"]


def test_exhausted_pool_refuses_quickly_and_app_pool_still_serves(appdb, store):
    doc = DOCS[2]
    trace = uuid.uuid4().hex
    held = [store.engine.connect() for _ in range(2)]
    try:
        before = store.refusals.get("pool", 0)
        t0 = time.monotonic()
        assert store.grant(doc, "inst-pool", trace, 0) is None
        elapsed = time.monotonic() - t0
        assert store.refusals.get("pool", 0) == before + 1
        assert 0.8 <= elapsed < 3.0, elapsed
        with pytest.raises(LeaseUnavailable):
            store.note("must_not_wait_forever")
        # The application's own pool is not borrowed and still serves.
        assert _admin(appdb, "SELECT 1").scalar() == 1
    finally:
        for c in held:
            c.close()
    assert store.lease_states(trace) == []
    assert store.grant(doc, "inst-pool", trace, 1) is not None


def test_concurrent_grants_never_exceed_pool_size_backends(appdb, store):
    doc = DOCS[2]
    peak = []
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            peak.append(_anon_backends(appdb))
            time.sleep(0.01)

    def hammer(i):
        for u in range(15):
            store.grant(doc, "inst-load", f"load-{i}", u)
    w = threading.Thread(target=watch, daemon=True)
    w.start()
    ts = [threading.Thread(target=hammer, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    stop.set()
    w.join(5)
    assert 1 <= max(peak) <= 2, max(peak)


def test_terminated_backend_is_replaced_before_next_grant(appdb, store):
    doc = DOCS[3]
    trace = uuid.uuid4().hex
    assert store.grant(doc, "inst-term", trace, 0) is not None
    killed = _admin(appdb, "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
                    "WHERE application_name = :a", a=APP_NAME).scalar()
    assert killed >= 1
    assert store.grant(doc, "inst-term", trace, 1) is not None     # pre_ping replaced it
    assert store.lease_states(trace) == ["outstanding", "outstanding"]


def test_unknown_outcome_before_server_commit_is_refused_and_unresolved(appdb, store):
    assert store.unresolved == {}
    doc = DOCS[4]
    trace = uuid.uuid4().hex

    def kill_self(conn):
        pid = conn.execute(text("SELECT pg_backend_pid()")).scalar()
        _admin(appdb, "SELECT pg_terminate_backend(:p)", p=pid)
    store.hook_before_commit = kill_self
    try:
        assert store.grant(doc, "inst-before", trace, 0) is None
    finally:
        store.hook_before_commit = None
    assert len(store.unresolved) == 1
    lease = next(iter(store.unresolved))
    assert store.lease_by_id(lease) is None          # this time the server did not commit
    assert store.resolve_unresolved() == [lease]
    assert store.unresolved == {}
    store.begin_withdrawal(doc)
    assert store.try_finalize(doc) == "finalized"


def test_unknown_outcome_after_server_commit_blocks_withdrawal_until_own_receipt(store):
    doc = DOCS[5]
    trace = uuid.uuid4().hex
    inst = uuid.uuid4().hex
    store.register_worker(inst, None)

    def lose_reply(conn):
        raise ConnectionError("reply lost after COMMIT")
    store.hook_after_commit = lose_reply
    try:
        assert store.grant(doc, inst, trace, 0) is None          # no data is sent
    finally:
        store.hook_after_commit = None
    lease = next(iter(store.unresolved))
    # The server did commit: the claim is real and must hold the withdrawal.
    assert store.lease_by_id(lease) == "outstanding"
    store.begin_withdrawal(doc)
    assert store.try_finalize(doc) == "pending"
    # A fence of another incarnation does not cover it.
    other = uuid.uuid4().hex
    store.register_worker(other, None)
    assert store.fence(other) == []
    assert store.try_finalize(doc) == "pending"
    # Neither a replaced connection nor an unreachable pool resolves it.
    _terminate_store_backends(store)
    held = [store.engine.connect() for _ in range(2)]
    try:
        assert store.resolve_unresolved() == []
    finally:
        for c in held:
            c.close()
    assert lease in store.unresolved and store.lease_by_id(lease) == "outstanding"
    assert store.try_finalize(doc) == "pending"
    # Its own background receipt, by its own holder, closes it.
    assert store.resolve_unresolved() == [lease]
    assert store.lease_by_id(lease) == "ended"
    assert store.try_finalize(doc) == "finalized"
    assert store.doc_state(doc) == ("private", 2)


def test_unresolved_claim_of_dead_worker_is_closed_by_its_fence(store):
    doc = DOCS[6]
    trace = uuid.uuid4().hex
    inst = uuid.uuid4().hex
    store.register_worker(inst, None)
    store.hook_after_commit = lambda conn: (_ for _ in ()).throw(ConnectionError("lost"))
    try:
        assert store.grant(doc, inst, trace, 0) is None
    finally:
        store.hook_after_commit = None
    lease = next(iter(store.unresolved))
    store.unresolved.pop(lease)          # the worker died before its background receipt
    store.begin_withdrawal(doc)
    assert store.try_finalize(doc) == "pending"
    assert store.fence(inst) == [lease]
    assert store.try_finalize(doc) == "finalized"


def test_failed_receipt_raises_so_the_stream_aborts(store):
    doc = DOCS[7]
    trace = uuid.uuid4().hex
    lease = store.grant(doc, "inst-rcpt", trace, 0)
    assert lease is not None
    held = [store.engine.connect() for _ in range(2)]
    try:
        with pytest.raises(LeaseUnavailable):
            store.receipt(lease, "acked", "inst-rcpt")
    finally:
        for c in held:
            c.close()
    assert store.lease_by_id(lease) == "outstanding"     # still holds withdrawal


def test_no_session_level_lock_or_setting_survives_a_grant(store):
    one = SaLeaseStore(pool_size=1)          # one backend, so the check reads the grant's own session
    try:
        with one.engine.connect() as c:
            pid = c.execute(text("SELECT pg_backend_pid()")).scalar()
        assert one.grant(DOCS[8], "inst-pooler", uuid.uuid4().hex, 0) is not None
        with one.engine.connect() as c:
            assert c.execute(text("SELECT pg_backend_pid()")).scalar() == pid
            locks = c.execute(text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                                   "AND pid = :p"), dict(p=pid)).scalar()
            settings = (c.execute(text("SHOW lock_timeout")).scalar(),
                        c.execute(text("SHOW statement_timeout")).scalar())
        assert locks == 0                    # transaction-scoped advisory lock only
        assert settings == ("0", "0")        # SET LOCAL only: nothing leaks to the session
    finally:
        one.dispose()


def test_unresolved_claim_is_closed_only_for_its_own_holder(store):
    doc = DOCS[9]
    trace = uuid.uuid4().hex
    store.hook_after_commit = lambda conn: (_ for _ in ()).throw(ConnectionError("lost"))
    try:
        assert store.grant(doc, "inst-own", trace, 0) is None
    finally:
        store.hook_after_commit = None
    lease = next(iter(store.unresolved))
    assert store.unresolved[lease] == "inst-own"
    # A forged entry under another holder does not close it.
    store.unresolved[lease] = "inst-other"
    assert store.resolve_unresolved() == []
    assert store.lease_by_id(lease) == "outstanding"
    store.unresolved[lease] = "inst-own"
    assert store.resolve_unresolved() == [lease]
    assert store.lease_by_id(lease) == "ended"
    # Already non-outstanding: the holder check still runs before the state check, and only
    # a recognized terminal state closes the claim.
    store.unresolved[lease] = "inst-other"
    assert store.resolve_unresolved() == []
    store.unresolved.pop(lease)
    odd = store.grant(doc, "inst-own", uuid.uuid4().hex, 1)
    store._tx(lambda c: c.execute(text("UPDATE leases SET state = 'released?' WHERE lease_id = :l"),
                                  dict(l=odd)))
    store.unresolved[odd] = "inst-own"
    assert store.resolve_unresolved() == []
    store.unresolved.pop(odd)


def test_authenticated_work_completes_while_anonymous_budget_is_at_capacity(appdb, store):
    """Anonymous pool held at capacity and anonymous grants queued behind it; the app's own
    pool still runs eight concurrent write transactions to completion."""
    _admin(appdb, "CREATE TABLE IF NOT EXISTS auth_probe (id int PRIMARY KEY, v text)")
    held = [store.engine.connect() for _ in range(2)]
    refused, results = [], {}
    stop = threading.Event()

    def anon():
        while not stop.is_set():
            refused.append(store.grant(DOCS[2], "inst-cap", uuid.uuid4().hex, 0))

    def auth(i):
        t0 = time.monotonic()
        with appdb.session_scope() as s:
            s.execute(text("INSERT INTO auth_probe VALUES (:i, 'ok')"), dict(i=i))
            s.execute(text("SELECT pg_sleep(0.2)"))
        results[i] = time.monotonic() - t0
    anons = [threading.Thread(target=anon, daemon=True) for _ in range(4)]
    for t in anons:
        t.start()
    try:
        auths = [threading.Thread(target=auth, args=(i,)) for i in range(8)]
        for t in auths:
            t.start()
        for t in auths:
            t.join(20)
    finally:
        stop.set()
        for t in anons:
            t.join(10)
        for c in held:
            c.close()
    assert sorted(results) == list(range(8)), results
    assert max(results.values()) < 5.0, results
    assert _admin(appdb, "SELECT count(*) FROM auth_probe WHERE v = 'ok'").scalar() == 8
    assert refused and all(r is None for r in refused)
