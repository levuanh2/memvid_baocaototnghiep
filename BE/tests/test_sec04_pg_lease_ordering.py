"""SEC-04 2c on real PostgreSQL: grant / withdrawal / finalize ordering (synthetic).

A throwaway PostgreSQL cluster is created with `initdb` in a temporary directory, on a
Unix socket only (no TCP), with invented records, and removed afterwards. It never
touches TEST_DATABASE_URL or any other database. Sessions are driven through `psql`, so
no Python driver is needed. Skipped where PostgreSQL server binaries are not installed (a failure on GitHub Actions).

Order is read from the database itself: a blocked statement is shown waiting on a lock
in `pg_stat_activity`, and outcomes are read back from the tables. No two clocks are
compared. The SQL is the design's (2c): a grant reads the document row `FOR SHARE` and
inserts a lease only while the document is public; withdrawal marks the row
`withdrawing`; the final commit happens only when no lease is outstanding.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

SCHEMA = """
CREATE TABLE docs (id text PRIMARY KEY, state text NOT NULL, revision int NOT NULL);
CREATE TABLE leases (lease_id bigserial PRIMARY KEY, doc_id text NOT NULL REFERENCES docs(id),
                     holder text NOT NULL, state text NOT NULL);
INSERT INTO docs VALUES ('doc-a', 'public', 1), ('doc-b', 'public', 1), ('doc-c', 'public', 1);
"""
GRANT_LOCK = "BEGIN; SELECT state FROM docs WHERE id = '{d}' FOR SHARE;"
GRANT_INSERT = ("INSERT INTO leases (doc_id, holder, state) SELECT '{d}', '{h}', 'outstanding' "
                "WHERE EXISTS (SELECT 1 FROM docs WHERE id = '{d}' AND state = 'public') RETURNING lease_id;")
WITHDRAW = "UPDATE docs SET state = 'withdrawing' WHERE id = '{d}' AND state = 'public';"
FINALIZE = ("UPDATE docs SET state = 'private', revision = revision + 1 WHERE id = '{d}' "
            "AND state = 'withdrawing' AND NOT EXISTS (SELECT 1 FROM leases WHERE doc_id = '{d}' "
            "AND state = 'outstanding') RETURNING state;")


sys.path.insert(0, os.path.dirname(__file__))
from _sec04_ci import require  # noqa: E402
from _sec04_pg_cluster import Cluster, available, psql_cmd as _psql_cmd, psql_once as _psql_once  # noqa: E402

require(available(), "PostgreSQL server binaries not installed")


@pytest.fixture(scope="module")
def cluster():
    c = Cluster()
    try:
        _psql_once(c.conn, SCHEMA)
        yield c.conn
    finally:
        c.stop()


class Session:
    """One live psql session; statements can be sent and their results read later."""

    def __init__(self, conn):
        self.p = subprocess.Popen(_psql_cmd(conn), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.n = 0
        self.pid = int(self.run("SELECT pg_backend_pid();")[0])

    def send(self, sql):
        self.n += 1
        self.p.stdin.write(sql + f"\n\\echo __END_{self.n}__\n")
        self.p.stdin.flush()
        return self.n

    def read(self, n):
        out = []
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("psql session ended: " + "".join(out))
            if line.strip() == f"__END_{n}__":
                return [x.strip() for x in out if x.strip()]
            out.append(line)

    def run(self, sql):
        return self.read(self.send(sql))

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(10)
        except Exception:
            self.p.kill()


def _waiting_on_lock(conn, pid, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r = _psql_once(conn, f"SELECT wait_event_type FROM pg_stat_activity WHERE pid = {pid};")
        if r == "Lock":
            return True
        time.sleep(0.05)
    return False


def _state(conn, d):
    return _psql_once(conn, f"SELECT state FROM docs WHERE id = '{d}';")


def _leases(conn, d):
    return _psql_once(conn, f"SELECT state FROM leases WHERE doc_id = '{d}' ORDER BY lease_id;").split()


def test_withdrawal_waits_for_an_open_grant_then_finalize_waits_for_its_receipt(cluster):
    d = "doc-a"
    grant, withdraw = Session(cluster), Session(cluster)
    try:
        assert grant.run(GRANT_LOCK.format(d=d)) == ["public"]
        n = withdraw.send(WITHDRAW.format(d=d))
        assert _waiting_on_lock(cluster, withdraw.pid), "withdrawal must wait for the open grant"
        lease = grant.run(GRANT_INSERT.format(d=d, h="inc-1"))
        assert len(lease) == 1
        grant.run("COMMIT;")
        withdraw.read(n)                                    # withdrawal proceeds after the grant
        assert _state(cluster, d) == "withdrawing"
        assert _psql_once(cluster, FINALIZE.format(d=d)) == ""          # pending: lease outstanding
        _psql_once(cluster, f"UPDATE leases SET state = 'acked' WHERE lease_id = {lease[0]} "
                            "AND holder = 'inc-1' AND state = 'outstanding';")
        assert _psql_once(cluster, FINALIZE.format(d=d)) == "private"
        assert _leases(cluster, d) == ["acked"]
    finally:
        grant.close()
        withdraw.close()


def test_grant_after_withdrawal_committed_is_refused(cluster):
    d = "doc-b"
    _psql_once(cluster, WITHDRAW.format(d=d))
    s = Session(cluster)
    try:
        assert s.run(GRANT_LOCK.format(d=d)) == ["withdrawing"]
        assert s.run(GRANT_INSERT.format(d=d, h="inc-2")) == []
        s.run("COMMIT;")
    finally:
        s.close()
    assert _leases(cluster, d) == []
    assert _psql_once(cluster, FINALIZE.format(d=d)) == "private"


def test_grant_waiting_behind_an_open_withdrawal_rereads_and_is_refused(cluster):
    """READ COMMITTED: a grant blocked by an uncommitted withdrawal re-reads the row after
    the withdrawal commits, sees `withdrawing`, and inserts no lease."""
    d = "doc-c"
    withdraw, grant = Session(cluster), Session(cluster)
    try:
        withdraw.run("BEGIN; " + WITHDRAW.format(d=d))
        n = grant.send(GRANT_LOCK.format(d=d))
        assert _waiting_on_lock(cluster, grant.pid), "grant must wait for the open withdrawal"
        withdraw.run("COMMIT;")
        assert grant.read(n) == ["withdrawing"]
        assert grant.run(GRANT_INSERT.format(d=d, h="inc-3")) == []
        grant.run("COMMIT;")
    finally:
        withdraw.close()
        grant.close()
    assert _leases(cluster, d) == []
    assert _psql_once(cluster, FINALIZE.format(d=d)) == "private"
