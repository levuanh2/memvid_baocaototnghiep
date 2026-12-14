"""SEC-04 2c on real PostgreSQL: grant / withdrawal / finalize ordering (synthetic).

A throwaway PostgreSQL cluster is created with `initdb` in a temporary directory, on a
Unix socket only (no TCP), with invented records, and removed afterwards. It never
touches TEST_DATABASE_URL or any other database. Sessions are driven through `psql`, so
no Python driver is needed. Skipped where PostgreSQL server binaries are not installed.

Order is read from the database itself: a blocked statement is shown waiting on a lock
in `pg_stat_activity`, and outcomes are read back from the tables. No two clocks are
compared. The SQL is the design's (2c): a grant reads the document row `FOR SHARE` and
inserts a lease only while the document is public; withdrawal marks the row
`withdrawing`; the final commit happens only when no lease is outstanding.
"""
from __future__ import annotations

import glob
import os
import shutil
import socket
import subprocess
import tempfile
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


def _bindir():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True):
        if os.path.exists(os.path.join(d, "initdb")) and os.path.exists(os.path.join(d, "pg_ctl")):
            return d
    return None


BINDIR = _bindir()
pytestmark = pytest.mark.skipif(BINDIR is None or shutil.which("psql") is None,
                                reason="PostgreSQL server binaries not installed")


def _as_pg(cmd):
    # initdb refuses to run as root; when the suite runs as root, use the postgres user.
    if os.geteuid() == 0:
        return ["runuser", "-u", "postgres", "--"] + cmd
    return cmd


@pytest.fixture(scope="module")
def cluster():
    root = tempfile.mkdtemp(prefix="sec04pg-")
    data = os.path.join(root, "data")
    os.chmod(root, 0o755)
    if os.geteuid() == 0:
        shutil.chown(root, "postgres", "postgres")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run(_as_pg([os.path.join(BINDIR, "initdb"), "-D", data, "-U", "postgres",
                           "--auth=trust", "-E", "UTF8", "--no-instructions"]),
                   check=True, capture_output=True)
    opts = f"-c listen_addresses='' -c unix_socket_directories='{root}' -p {port} -c fsync=off"
    subprocess.run(_as_pg([os.path.join(BINDIR, "pg_ctl"), "-D", data, "-o", opts, "-w", "-t", "60",
                           "-l", os.path.join(root, "log"), "start"]), check=True, capture_output=True)
    try:
        conn = {"host": root, "port": str(port)}
        _psql_once(conn, SCHEMA)
        yield conn
    finally:
        subprocess.run(_as_pg([os.path.join(BINDIR, "pg_ctl"), "-D", data, "-m", "immediate", "stop"]),
                       capture_output=True)
        shutil.rmtree(root, ignore_errors=True)


def _psql_cmd(conn):
    return ["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-h", conn["host"],
            "-p", conn["port"], "-U", "postgres", "-d", "postgres"]


def _psql_once(conn, sql):
    return subprocess.run(_psql_cmd(conn), input=sql, text=True, check=True,
                          capture_output=True).stdout.strip()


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
