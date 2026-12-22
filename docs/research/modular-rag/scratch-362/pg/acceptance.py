#!/usr/bin/env python3
"""#362 synthetic PostgreSQL acceptance. No app imports, DSN or existing database."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

REF = "8fb3043fe0344661b7a251c86e7644dc7ac5431a"
TOOLS = ("postgres", "initdb", "pg_dump", "pg_restore")
PORT = 55432
USER = "fixture362"
CASES = ("isolated_sessions", "uncommitted_invisible", "rollback", "blocked_writer",
         "one_winner", "stale_activation", "activate_once", "last_delete_empty",
         "restore_quarantine", "lineage_rotation", "restore_reconcile", "scope_epoch_mock")
DDL = """
CREATE SCHEMA fixture362;
CREATE TABLE fixture362.head (
 singleton boolean PRIMARY KEY CHECK(singleton), lineage uuid NOT NULL,
 revision bigint NOT NULL CHECK(revision >= 0),
 phase text NOT NULL CHECK (phase IN ('BLOCKED','PENDING','READY','EMPTY')),
 artifact text, CHECK ((phase='READY') = (artifact IS NOT NULL))
);
CREATE TABLE fixture362.docs (id integer PRIMARY KEY);
CREATE TABLE fixture362.chunks (id integer PRIMARY KEY, doc integer NOT NULL
 REFERENCES fixture362.docs ON DELETE CASCADE, body text NOT NULL);
"""
VIEW = """SELECT lineage,revision,phase,artifact,
 (SELECT count(*) FROM fixture362.docs),
 (SELECT count(*) FROM fixture362.chunks),
 ARRAY(SELECT id FROM fixture362.docs ORDER BY id),
 (SELECT COALESCE(jsonb_agg(jsonb_build_array(id,doc,body) ORDER BY id), '[]'::jsonb)
  FROM fixture362.chunks)
 FROM fixture362.head WHERE singleton"""
CAS = """UPDATE fixture362.head SET revision=revision+1, phase='PENDING', artifact=NULL
 WHERE singleton AND lineage=%s AND revision=%s AND phase=%s RETURNING revision"""
ACTIVATE = """UPDATE fixture362.head SET phase='READY',artifact='bundle'
 WHERE singleton AND lineage=%s AND revision=%s AND phase='PENDING'
 AND EXISTS (SELECT 1 FROM fixture362.chunks) RETURNING revision"""


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def receipt():
    return dict(ref=REF, status="NOT RUN", cleanup="not created", socket_only=True,
                checks={key: "NOT RUN" for key in CASES}, restore="NOT RUN",
                scope_epoch="mock only", lineage_authority="in-process mock outside database",
                runtime_integration=False)


def clean_env(home, bindir):
    return dict(PATH=f"{bindir}:/usr/bin:/bin", HOME=str(home), TMPDIR=str(home),
                LC_ALL="C", TZ="UTC", PGPASSFILE="/dev/null", PGCONNECT_TIMEOUT="3",
                PGSSLMODE="disable", PGGSSENCMODE="disable")


def tools_at(bindir):
    if not bindir.is_absolute():
        raise ValueError("absolute --pg-bin required")
    return [name for name in TOOLS if not ((bindir / name).is_file()
            and os.access(bindir / name, os.X_OK))]


class Lab:
    def __init__(self, bindir, driver, result):
        self.bin, self.driver, self.result = bindir, driver, result
        self.children = []

    def run(self, name, *args):
        return subprocess.run([str(self.bin / name), *map(str, args)], cwd=self.root,
                              env=self.env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=45, check=True).stdout

    @contextmanager
    def private(self):
        self.root = Path(tempfile.mkdtemp(prefix="pg362-", dir="/tmp"))
        marker = self.root.stat()
        self.result["cleanup"] = "pending"
        self.env = clean_env(self.root, self.bin)
        try:
            require(marker.st_uid == os.getuid() and marker.st_mode & 0o077 == 0, "unsafe scratch")
            yield self
        finally:
            # Only signal our own Popen objects. Never use an inherited PID or path.
            for p in reversed(self.children):
                if p.poll() is None:
                    p.send_signal(signal.SIGINT)  # PostgreSQL fast shutdown
                    try:
                        p.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        p.send_signal(signal.SIGQUIT)
                        p.wait(timeout=10)
            current = self.root.lstat()
            require((marker.st_dev, marker.st_ino) == (current.st_dev, current.st_ino)
                    and current.st_uid == os.getuid()
                    and shutil.rmtree.avoids_symlink_attacks, "unsafe cleanup")
            require(all(p.poll() is not None for p in self.children), "server still running")
            # An unexpected postmaster death can leave descendants. Retain for runner disposal.
            require(all(not (self.root / tag / "postmaster.pid").exists() for tag in ("src","dst")),
                    "shutdown uncertain, retaining scratch")
            shutil.rmtree(self.root)
            self.result["cleanup"] = "removed"

    def connect(self, tag):
        sock = self.root / (tag + "_socket")
        conn = self.driver.connect(host=str(sock), port=PORT, user=USER, dbname="postgres",
                                   sslmode="disable", gssencmode="disable", connect_timeout=3,
                                   autocommit=True, options="-c statement_timeout=15000")
        try:
            info = conn.execute("""SELECT current_setting('data_directory'),
                current_setting('listen_addresses'), inet_server_addr() IS NULL,
                current_setting('transaction_isolation'), current_user""").fetchone()
            require(info == (str(self.root / tag), "", True, "read committed", USER),
                    "unexpected connection identity")
            return conn
        except BaseException:
            conn.close()
            raise

    def start(self, tag):
        data = self.root / tag
        sock = self.root / (tag + "_socket")
        sock.mkdir(mode=0o700)
        self.run("initdb", "-D", data, "-U", USER, "--no-locale", "--encoding=UTF8",
                 "--auth-local=trust", "--auth-host=reject")
        with (self.root / (tag + ".log")).open("xb") as log:
            p = subprocess.Popen([str(self.bin / "postgres"), "-D", str(data), "-p", str(PORT),
                                  "-k", str(sock), "-c", "listen_addresses=",
                                  "-c", "unix_socket_permissions=0700", "-c", "shared_buffers=16MB"],
                                 cwd=self.root, env=self.env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=log, start_new_session=True)
            self.children.append(p)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            require(p.poll() is None, "private server exited")
            try:
                with self.connect(tag) as conn:
                    self.result[tag + "_version"] = conn.info.server_version
                    return
            except self.driver.OperationalError:
                # Startup readiness only. Transaction ordering uses pg_blocking_pids.
                time.sleep(.05)
        raise RuntimeError("private server startup timeout")

    def transfer(self, tag, dump):
        args = ("-h", self.root / (tag + "_socket"), "-p", PORT, "-U", USER, "-w", "-d", "postgres")
        if tag == "src":
            self.run("pg_dump", *args, "-Fc", "--schema=fixture362", "-f", dump)
        else:
            self.run("pg_restore", *args, "--no-owner", "--no-acl", "--exit-on-error",
                     "--single-transaction", dump)


# Independent fixture expectations, never derived from a query result.
EMPTY = ([], [])
INITIAL = ([1], [[1, 1, "synthetic"]])
SECOND = ([1], [[1, 1, "second"]])
THIRD = ([1], [[1, 1, "third"]])
REPLACEMENT = ([2], [[2, 2, "replacement"]])
FINAL = ([2], [[2, 2, "replacement two"]])


def checked_head(row, expected):
    """Validate exact rows separately so proof equality still tests lineage."""
    docs, chunks = expected
    require(row is not None and len(row) == 8, "missing snapshot")
    require(row[4:6] == (len(docs), len(chunks)), "source count mismatch")
    require(row[6] == docs, "document IDs mismatch")
    require(row[7] == chunks, "chunk IDs, parents or text mismatch")
    return row[:6]


def state(conn, expected):
    # One READ COMMITTED statement snapshot for the head, counts and payload.
    return checked_head(conn.execute(VIEW).fetchone(), expected)


def activate(conn, snapshot):
    return conn.execute(ACTIVATE, snapshot[:2]).fetchone()


def permits(live, proof, external, *, owned, epoch, captured):
    # In-process mocks only. A matching source is necessary but insufficient.
    return bool(external and live == proof and live[0] == external and live[2] == "READY"
                and live[3] and owned is True and epoch and epoch == captured)


def exercise(lab):
    r = lab.result

    def check(name, ok):
        require(ok, name)
        r["checks"][name] = "PASS"

    lab.start("src")
    original = uuid.uuid4()
    dump = lab.root / "snapshot.dump"
    with lab.connect("src") as a, lab.connect("src") as b:
        source_id = a.execute("SELECT system_identifier FROM pg_control_system()").fetchone()
        pid_a, pid_b = a.info.backend_pid, b.info.backend_pid
        check("isolated_sessions", pid_a != pid_b)
        with a.transaction():
            a.execute(DDL)
            a.execute("INSERT INTO fixture362.head VALUES(true,%s,1,'READY','bundle')", (original,))
            a.execute("INSERT INTO fixture362.docs VALUES(1)")
            a.execute("INSERT INTO fixture362.chunks VALUES(1,1,'synthetic')")
        old = state(a, INITIAL)
        require(old == (original,1,"READY","bundle",1,1), "initial state")
        with a.transaction(force_rollback=True):
            require(a.execute(CAS, old[:3]).fetchone() == (2,), "rollback CAS")
            a.execute("DELETE FROM fixture362.docs")
            check("uncommitted_invisible", state(a, EMPTY) == (original,2,"PENDING",None,0,0)
                  and state(b, INITIAL) == old)
        check("rollback", state(a, INITIAL) == state(b, INITIAL) == old)

        # A holds the singleton write lock. PostgreSQL itself must confirm B waits on A.
        with ThreadPoolExecutor(max_workers=1) as pool:
            with a.transaction():
                require(a.execute(CAS, old[:3]).fetchone() == (2,), "winning CAS")
                a.execute("UPDATE fixture362.chunks SET body='second'")
                def compete():
                    return b.execute(CAS, old[:3]).fetchone()
                loser = pool.submit(compete)
                deadline = time.monotonic() + 8
                blocked = False
                while not loser.done() and time.monotonic() < deadline:
                    if pid_a in a.execute("SELECT pg_blocking_pids(%s::int)", (pid_b,)).fetchone()[0]:
                        blocked = True
                        break
                check("blocked_writer", blocked and not loser.done())
            check("one_winner", loser.result(timeout=16) is None and
                  state(b, SECOND) == (original,2,"PENDING",None,1,1))
        pending = state(a, SECOND)
        with a.transaction():
            require(a.execute(CAS,pending[:3]).fetchone() == (3,), "supersede")
            a.execute("UPDATE fixture362.chunks SET body='third'")
        check("stale_activation", activate(b,pending) is None and
              state(b, THIRD) == (original,3,"PENDING",None,1,1))
        candidate = state(a, THIRD)
        check("activate_once", activate(a,candidate)==(3,) and activate(b,candidate) is None)
        ready = state(b, THIRD)
        require(ready == (original,3,"READY","bundle",1,1), "unexpected published state")
        lab.transfer("src",dump)
        r["dump_bytes"] = dump.stat().st_size
        with a.transaction():
            require(a.execute(CAS,ready[:3]).fetchone()==(4,), "last delete CAS")
            a.execute("DELETE FROM fixture362.docs WHERE id=1")
            a.execute("""UPDATE fixture362.head SET phase='EMPTY'
                         WHERE singleton AND NOT EXISTS(SELECT 1 FROM fixture362.docs)
                         AND NOT EXISTS(SELECT 1 FROM fixture362.chunks)""")
            require(state(b, THIRD)==ready and state(a, EMPTY)==(original,4,"EMPTY",None,0,0), "partial delete")
        check("last_delete_empty", state(b, EMPTY)==(original,4,"EMPTY",None,0,0)
              and activate(b,candidate) is None and activate(b,state(b, EMPTY)) is None)

    external = None  # separate mock control plane denies all before restoring
    lab.start("dst")
    lab.transfer("dst",dump)
    r["restore"] = "real pg_dump and pg_restore completed"
    with lab.connect("dst") as c, lab.connect("dst") as observer:
        require(c.execute("SELECT system_identifier FROM pg_control_system()").fetchone() != source_id,
                "restore destination must be a distinct cluster")
        recovered = state(c, THIRD)
        positive = dict(owned=True, epoch="e1", captured="e1")
        check("restore_quarantine", recovered==ready and
              not permits(recovered, ready, external, **positive))
        lineage = uuid.uuid4()  # supplied outside the restored DB
        require(lineage != original, "lineage reuse")
        with c.transaction():
            c.execute("UPDATE fixture362.head SET lineage=%s,revision=0,phase='BLOCKED',artifact=NULL",
                      (lineage,))
        blocked = state(observer, THIRD)
        check("lineage_rotation", blocked==(lineage,0,"BLOCKED",None,1,1)
              and activate(c,blocked) is None and activate(c,candidate) is None)
        # Reconcile synthetic external deletion before releasing quarantine.
        with c.transaction():
            c.execute("DELETE FROM fixture362.docs")
            c.execute("UPDATE fixture362.head SET revision=1, phase='EMPTY'")
        require(state(observer, EMPTY)==(lineage,1,"EMPTY",None,0,0), "restore reconciliation")
        with c.transaction():
            require(c.execute(CAS,state(c, EMPTY)[:3]).fetchone()==(2,), "new source")
            c.execute("INSERT INTO fixture362.docs VALUES(2)")
            c.execute("INSERT INTO fixture362.chunks VALUES(2,2,'replacement')")
        with c.transaction():
            require(c.execute(CAS,state(c, REPLACEMENT)[:3]).fetchone()==(3,), "new revision")
            c.execute("UPDATE fixture362.chunks SET body='replacement two'")
        require(activate(c,state(c, FINAL))==(3,), "restored activation")
        fresh = state(observer, FINAL)
        external = lineage
        check("restore_reconcile", fresh[1:]==ready[1:] and not permits(fresh,ready,external,**positive)
              and permits(fresh,fresh,external,**positive))
        check("scope_epoch_mock", all(not permits(fresh,fresh,external,owned=owned,
              epoch=epoch,captured="e1") for owned,epoch in
              [(False,"e1"),(None,"e1"),(True,None),(True,"e2")]))


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--pg-bin", required=True, type=Path, help="absolute trusted PostgreSQL bin directory")
    options = parser.parse_args()
    result = receipt()
    bindir = options.pg_bin
    if not bindir.is_absolute():
        parser.error("absolute --pg-bin required")
    missing = tools_at(bindir)
    if missing:
        result["missing"] = missing
        return result, 2
    if os.geteuid()==0 or sys.platform!="linux" or not shutil.rmtree.avoids_symlink_attacks:
        result["reason"] = "requires unprivileged Linux with safe rmtree"
        return result, 2
    # No inherited connection settings, service names, SSL keys or credentials.
    os.environ.clear()
    os.environ.update(clean_env(Path("/nonexistent"),bindir))
    try:
        import psycopg
    except ImportError:
        result["missing"] = ["psycopg 3"]
        return result, 2
    result["driver"] = psycopg.__version__
    os.umask(0o077)
    def stop(signum,frame):
        raise InterruptedError("interrupted")
    signal.signal(signal.SIGTERM,stop)
    return run_lab(Lab(bindir,psycopg,result), exercise)


def run_lab(fixture, cases):
    result = fixture.result
    try:
        with fixture.private() as lab:
            cases(lab)
        require(all(v=="PASS" for v in result["checks"].values()), "incomplete")
    except (Exception,KeyboardInterrupt) as exc:
        result.update(status="FAIL", error=type(exc).__name__)
        if result["cleanup"] == "pending":
            result["retained_scratch"] = str(fixture.root)
        if getattr(exc, "sqlstate", None):
            result["sqlstate"] = exc.sqlstate
        if isinstance(exc, subprocess.CalledProcessError):
            result.update(tool=Path(exc.cmd[0]).name, returncode=exc.returncode)
        elif type(exc) is RuntimeError:
            result["reason"]=str(exc)
        return result, 1
    result["status"]="PASS"
    return result,0


if __name__=="__main__":
    output,code=main()
    print(json.dumps(output,sort_keys=True))
    sys.exit(code)
