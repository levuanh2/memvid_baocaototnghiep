"""SEC-04 2g: the lease store through the application's own driver and pool (test-only).

Same interface as `_sec04_pg_store.PgStore`, but every operation goes through SQLAlchemy
and psycopg, the stack `app/db` uses, with a URL taken from `app.db.database_url()`, so
the application's own target guard (`TEST_DATABASE_URL`, loopback, `_test` suffix) and
driver conversion apply. Nothing here is wired into `app.main`; this is an adapter
design under test, not runtime.

What 2g asks of the adapter and where it is enforced:
1. Own short transactions, never the request session: one `engine.begin()` per call.
2. Transaction-pooler safe: transaction-scoped advisory lock only, no session advisory
   lock, no LISTEN/NOTIFY, prepared statements off on the transaction pooler (`:6543`),
   withdrawal waits by polling.
3. `SET LOCAL lock_timeout` and `statement_timeout` in every transaction.
4. A separate, bounded anonymous admission budget: its own engine, `max_overflow=0`,
   finite `pool_timeout`, never the application's engine. Per-process total is
   `pool_size`; per host it is `pool_size x workers`. Pool unavailable = grant refused.
5. Unknown commit outcome: the grant is refused (no data), the lease id is kept as
   unresolved, and it is NOT treated as finished or fenced: it is closed only by its own
   `ended` receipt (`resolve_unresolved`) or by the supervisor's fence of this incarnation.
6. A receipt that cannot be written raises, so the gate's stream aborts.
7. A terminated backend fails the transaction it was in; `pool_pre_ping` replaces it.
8. The engine is created lazily, in the process that uses it (after `post_fork`).
"""
from __future__ import annotations

import uuid

from sqlalchemy import create_engine, text
from sqlalchemy import exc as sa_exc

from _sec04_pg_store import EVENT_LOCK, SCHEMA

APP_NAME = "sec04_anon_lease"
TERMINAL = frozenset({"acked", "ended", "fenced"})
LOCK_TIMEOUT_MS = 250
STATEMENT_TIMEOUT_MS = 2000

_EVENT = text(
    "INSERT INTO events (kind, trace, doc_id, unit, detail) "
    "SELECT :kind, :trace, :doc, :unit, :detail "
    f"FROM (SELECT pg_advisory_xact_lock({EVENT_LOCK})) AS l"
)


def engine_kwargs(url: str, pool_size: int = 2, pool_timeout: float = 1.0) -> dict:
    """Pool settings for the anonymous lease budget (2g item 4), separate from `get_engine()`."""
    connect_args: dict = {"application_name": APP_NAME}
    if ":6543/" in url:
        connect_args["prepare_threshold"] = None      # transaction pooler: no prepared statements
    return dict(pool_size=pool_size, max_overflow=0, pool_timeout=pool_timeout,
                pool_pre_ping=True, pool_recycle=1800, future=True, connect_args=connect_args)


class LeaseUnavailable(RuntimeError):
    """The lease store could not be reached inside the admission budget."""


class SaLeaseStore:
    def __init__(self, url: str | None = None, pool_size: int = 2, pool_timeout: float = 1.0):
        if url is None:
            from app.db import database_url
            url = database_url()        # the app's guard and driver conversion
        self.url = url
        self.path = "app-driver"         # display only
        self._kw = engine_kwargs(url, pool_size, pool_timeout)
        self._engine = None
        # lease id -> holder that sent COMMIT for it. Recorded only on a refused grant, so the
        # gate never yielded that unit: the claim is known non-yieldable.
        self.unresolved: dict[str, str] = {}
        self.refusals: dict[str, int] = {}
        # Test hooks around the grant's commit (fault injection only).
        self.hook_before_commit = None
        self.hook_after_commit = None

    # Engine and transactions
    @property
    def engine(self):
        if self._engine is None:        # lazy: created in the process that uses it
            self._engine = create_engine(self.url, **self._kw)
        return self._engine

    def dispose(self):
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None

    @staticmethod
    def _limits(c):
        c.execute(text(f"SET LOCAL lock_timeout = {LOCK_TIMEOUT_MS}"))
        c.execute(text(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}"))

    def _tx(self, fn):
        try:
            with self.engine.begin() as c:
                self._limits(c)
                return fn(c)
        except sa_exc.TimeoutError as e:            # pool checkout timed out
            raise LeaseUnavailable("pool") from e

    @staticmethod
    def _event(c, kind, trace=None, doc=None, unit=None, detail=None):
        c.execute(_EVENT, dict(kind=kind, trace=trace, doc=doc, unit=unit, detail=detail))

    def _refuse(self, why):
        self.refusals[why] = self.refusals.get(why, 0) + 1
        return None

    def init(self, docs=()):
        def fn(c):
            for stmt in [s for s in SCHEMA.split(";") if s.strip()]:
                c.execute(text(stmt))
            for d in docs:
                c.execute(text("INSERT INTO docs VALUES (:d, 'public', 1)"), dict(d=d))
        self._tx(fn)

    # Grants and receipts (gate side)
    def grant(self, doc_id, holder, trace, unit):
        """Lease id, or None (refused). Never raises: every failure is a refusal."""
        lease_id = uuid.uuid4().hex
        try:
            conn = self.engine.connect()
        except sa_exc.TimeoutError:
            return self._refuse("pool")
        except sa_exc.DBAPIError:
            return self._refuse("connect")
        commit_issued = False
        try:
            trans = conn.begin()
            try:
                self._limits(conn)
                st = conn.execute(text("SELECT state FROM docs WHERE id = :d FOR SHARE"),
                                  dict(d=doc_id)).scalar() or "missing"
                if st == "public":
                    conn.execute(text("INSERT INTO leases VALUES (:l, :d, :h, :t, :u, 'outstanding')"),
                                 dict(l=lease_id, d=doc_id, h=holder, t=trace, u=int(unit)))
                    self._event(conn, "grant", trace, doc_id, int(unit), lease_id)
                else:
                    self._event(conn, "grant_refused", trace, doc_id, int(unit), st)
                if self.hook_before_commit:
                    self.hook_before_commit(conn)
                commit_issued = True
                trans.commit()
                if self.hook_after_commit:
                    self.hook_after_commit(conn)
            except sa_exc.DBAPIError as e:
                if not commit_issued:
                    # Failed before COMMIT was sent: rolled back, nothing granted.
                    lock = getattr(e.orig, "sqlstate", None) == "55P03"
                    return self._refuse("lock_timeout" if lock else "db")
                raise
            return lease_id if st == "public" else None
        except Exception:
            if commit_issued:
                # COMMIT was sent and its outcome is unknown: refuse delivery, keep the id.
                self.unresolved[lease_id] = holder
                return self._refuse("unknown_commit")
            return self._refuse("db")
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def receipt(self, lease_id, kind, holder):
        """Raises on failure (2g item 6): the gate's stream then aborts."""
        assert kind in ("acked", "ended")

        def fn(c):
            n = c.execute(text("UPDATE leases SET state = :k WHERE lease_id = :l AND holder = :h "
                               "AND state = 'outstanding'"), dict(k=kind, l=lease_id, h=holder)).rowcount
            row = c.execute(text("SELECT trace, doc_id, unit FROM leases WHERE lease_id = :l"),
                            dict(l=lease_id)).first()
            if row is not None:
                self._event(c, kind if n else kind + "_ignored", row[0], row[1], row[2], lease_id)
            return n
        return self._tx(fn)

    def resolve_unresolved(self):
        """Close unknown-outcome claims, each by its own lease id and its own holder (2g item 5).

        A claim leaves `unresolved` only when the database confirms it is closed: no row (the
        grant never committed), the holder's own `ended` receipt applied, or the row held by
        the same holder in a recognized terminal state (`acked`, `ended`, or `fenced` by that
        holder's own fence). A timeout, an unreachable pool or a replaced connection
        leaves it unresolved. Returns the ids closed in this call."""
        done = []
        for lease_id, holder in sorted(self.unresolved.items()):
            def fn(c, lease_id=lease_id, holder=holder):
                row = c.execute(text("SELECT state, holder, trace, doc_id, unit FROM leases "
                                     "WHERE lease_id = :l FOR UPDATE"), dict(l=lease_id)).first()
                if row is None:
                    self._event(c, "unresolved_absent", None, None, None, lease_id)
                    return True
                if row[1] != holder:
                    return False                       # not this claim's own holder
                if row[0] in TERMINAL:
                    return True                        # closed by its own receipt or its own fence
                if row[0] != "outstanding":
                    return False                       # unrecognized state: keep it open
                c.execute(text("UPDATE leases SET state = 'ended' WHERE lease_id = :l"), dict(l=lease_id))
                self._event(c, "ended", row[2], row[3], row[4], lease_id)
                return True
            try:
                closed = self._tx(fn)
            except (LeaseUnavailable, sa_exc.DBAPIError):
                closed = False
            if closed:
                self.unresolved.pop(lease_id, None)
                done.append(lease_id)
        return done

    def server_accept(self, trace, unit):
        self._tx(lambda c: self._event(c, "server_accept", trace, None, int(unit)))

    def note(self, kind, trace=None, detail=None):
        self._tx(lambda c: self._event(c, kind, trace, None, None, detail))

    # Withdrawal (owner side)
    def begin_withdrawal(self, doc_id):
        def fn(c):
            c.execute(text("UPDATE docs SET state = 'withdrawing' WHERE id = :d AND state = 'public'"),
                      dict(d=doc_id))
            self._event(c, "withdrawing", None, doc_id)
        self._tx(fn)

    def try_finalize(self, doc_id) -> str:
        def fn(c):
            st = c.execute(text("SELECT state FROM docs WHERE id = :d FOR UPDATE"), dict(d=doc_id)).scalar()
            n = c.execute(text("SELECT count(*) FROM leases WHERE doc_id = :d AND state = 'outstanding'"),
                          dict(d=doc_id)).scalar()
            upd = 0
            if n == 0:
                upd = c.execute(text("UPDATE docs SET state = 'private', revision = revision + 1 "
                                     "WHERE id = :d AND state = 'withdrawing'"), dict(d=doc_id)).rowcount
            if n:
                self._event(c, "finalize_pending", None, doc_id, None, str(n))
                return "pending"
            if upd == 1:
                self._event(c, "finalized", None, doc_id)
                return "finalized"
            self._event(c, "finalize_noop", None, doc_id, None, st)
            return "noop"
        return self._tx(fn)

    def doc_state(self, doc_id):
        row = self._tx(lambda c: c.execute(text("SELECT state, revision FROM docs WHERE id = :d"),
                                           dict(d=doc_id)).first())
        return row[0], int(row[1])

    # Worker registry and fencing (supervisor side)
    def register_worker(self, instance_id, pid):
        self._tx(lambda c: c.execute(text("INSERT INTO workers VALUES (:i, NULL, 'running')"),
                                     dict(i=instance_id)))

    def fence(self, instance_id):
        def fn(c):
            ws = c.execute(text("SELECT state FROM workers WHERE instance_id = :i FOR UPDATE"),
                           dict(i=instance_id)).scalar() or "missing"
            if ws != "running":
                self._event(c, "fence_rejected", None, None, None, instance_id)
                return None
            fl = [r[0] for r in c.execute(text(
                "UPDATE leases SET state = 'fenced' WHERE holder = :i AND state = 'outstanding' "
                "RETURNING lease_id"), dict(i=instance_id))]
            c.execute(text("UPDATE workers SET state = 'confirmed_dead' WHERE instance_id = :i"),
                      dict(i=instance_id))
            self._event(c, "fenced", None, None, None, instance_id + ":" + ",".join(sorted(fl)))
            return sorted(fl)
        return self._tx(fn)

    # Reads
    def events(self, trace=None):
        q = "SELECT seq, kind, trace, doc_id, unit, detail FROM events"
        if trace:
            q += " WHERE trace = :t OR trace IS NULL"
        rows = self._tx(lambda c: c.execute(text(q + " ORDER BY seq"), dict(t=trace)).all())
        return [tuple(r) for r in rows]

    def lease_states(self, trace):
        return [r[0] for r in self._tx(lambda c: c.execute(
            text("SELECT state FROM leases WHERE trace = :t ORDER BY unit"), dict(t=trace)).all())]

    def lease_holders(self, trace):
        return [r[0] for r in self._tx(lambda c: c.execute(
            text("SELECT holder FROM leases WHERE trace = :t ORDER BY unit"), dict(t=trace)).all())]

    def lease_by_id(self, lease_id):
        return self._tx(lambda c: c.execute(text("SELECT state FROM leases WHERE lease_id = :l"),
                                            dict(l=lease_id)).scalar())

    def server_version(self):
        return self._tx(lambda c: c.execute(text("SHOW server_version")).scalar())
