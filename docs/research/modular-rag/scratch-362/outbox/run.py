#!/usr/bin/env python3
"""Disposable outbox acceptance only."""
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

PORT = 55432
USER = "fixture362"
def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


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

from queue import Queue

TOOLS = ("postgres","initdb")
HERE = Path(__file__).resolve().parent
REF = "e4932a1d9d9d8c19d3ab51389f7a96476a694f02"
from typing import Iterator
from sqlalchemy import text, create_engine
from sqlalchemy.orm import Session,sessionmaker
from sqlalchemy.pool import NullPool

CASES=("rollback","commit","incarnation","witness","contention","unknown","early_delivery","recovery","worker_once")
def receipt():
    return dict(status="NOT RUN",cleanup="not created",target=REF,checks=dict.fromkeys(CASES,"NOT RUN"))

def scope_for(engine):
    factory=sessionmaker(engine,expire_on_commit=False)
    def get_session_factory():
        return factory
    @contextmanager
    def session_scope() -> Iterator[Session]:
        """Transaction scope: commit khi thoát sạch, rollback khi có exception."""
        s = get_session_factory()()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()
    return session_scope

DDL=[
"CREATE TABLE source_head(singleton int PRIMARY KEY CHECK(singleton=1),lineage text NOT NULL, revision bigint NOT NULL,phase text NOT NULL,active_generation text)",
"CREATE TABLE documents(id text PRIMARY KEY, incarnation text NOT NULL UNIQUE,owner_id text NOT NULL,scope_id text NOT NULL,status text NOT NULL)",
"CREATE TABLE attempts(k text PRIMARY KEY,job text NOT NULL,doc text NOT NULL REFERENCES documents(id),inc text NOT NULL,owner_id text NOT NULL,scope_id text NOT NULL,epoch bigint NOT NULL,lineage text NOT NULL,rev bigint NOT NULL,state text NOT NULL)",
"CREATE TABLE outbox(k text PRIMARY KEY REFERENCES attempts(k),state text NOT NULL,seq int NOT NULL,holder text)",
"CREATE TABLE audit(k text NOT NULL REFERENCES outbox(k),seq int NOT NULL,event text NOT NULL,holder text NOT NULL,PRIMARY KEY(k,seq,event))",
"INSERT INTO source_head VALUES (1,'L',7,'READY','G')"]
def sql(s,q,**kw):
    return s.execute(text(q),kw)

def snapshot(s):
    return tuple([tuple(row) for row in sql(s,"SELECT * FROM "+table+" ORDER BY "+order)]
                 for table,order in (("source_head","1"),("documents","1"),("attempts","1"),
                                     ("outbox","1"),("audit","seq,event")))

class Abort(Exception): pass

def issue(s,k,inc,fail=False):
    rev=sql(s,"""UPDATE source_head SET revision=revision+1,phase='BLOCKED',active_generation=NULL
    WHERE singleton=1 AND lineage='L' AND revision=7 AND phase='READY' RETURNING revision""").scalar_one()
    sql(s,"INSERT INTO documents VALUES ('D',:inc,'U','S','processing')",inc=inc)
    sql(s,"INSERT INTO attempts VALUES (:k,'D','D',:inc,'U','S',3,'L',:rev,'PENDING')",k=k,inc=inc,rev=rev)
    sql(s,"INSERT INTO outbox VALUES (:k,'PENDING',0,NULL)",k=k)
    if fail:
        require(snapshot(s)==expected(k,inc),"partial fixture before rollback")
        raise Abort()

def expected(k,inc):
    return ([(1,'L',8,'BLOCKED',None)],[('D',inc,'U','S','processing')],
            [(k,'D','D',inc,'U','S',3,'L',8,'PENDING')],[(k,'PENDING',0,None)],[])

def valid(s,k,epoch=3,scope="S",owner="U"):
    if type(epoch) is not int or not scope or not owner: return False
    # All cooperating writers take this lock first. SQLite only runs sequential controls.
    suffix=" FOR UPDATE" if s.get_bind().dialect.name=="postgresql" else ""
    sql(s,"SELECT singleton FROM source_head WHERE singleton=1"+suffix).one()
    return sql(s,"""SELECT a.k FROM attempts a JOIN documents d ON d.id=a.doc
       CROSS JOIN source_head h WHERE h.singleton=1 AND a.k=:k AND a.state='PENDING'
       AND a.job=d.id AND d.status='processing' AND d.incarnation=a.inc
       AND d.owner_id=a.owner_id AND a.owner_id=:owner AND d.scope_id=a.scope_id
       AND a.scope_id=:scope AND a.epoch=:epoch AND h.lineage=a.lineage
       AND h.revision=a.rev AND h.phase='BLOCKED' AND h.active_generation IS NULL""",
       k=k,epoch=epoch,scope=scope,owner=owner).scalar_one_or_none()==k and k is not None

def claim(s,k,holder,seq=0):
    if not valid(s,k): return False
    changed=sql(s,"""UPDATE outbox SET state='CLAIMED',seq=seq+1,holder=:holder
        WHERE k=:k AND seq=:seq AND state=:prior RETURNING seq""",
        k=k,seq=seq,holder=holder,prior="UNKNOWN" if seq else "PENDING").scalar_one_or_none()
    if changed is None: return False
    sql(s,"INSERT INTO audit VALUES (:k,:seq,'CLAIMED',:h)",k=k,seq=changed,h=holder)
    return True

def uncertain(s,k,holder,seq):
    if not valid(s,k): return False
    changed=sql(s,"""UPDATE outbox SET state='UNKNOWN' WHERE k=:k AND seq=:seq
        AND holder=:h AND state='CLAIMED' RETURNING seq""",k=k,seq=seq,h=holder).scalar_one_or_none()
    if changed is None: return False
    sql(s,"INSERT INTO audit VALUES (:k,:seq,'UNKNOWN',:h)",k=k,seq=seq,h=holder)
    return True

def consume(s,k,**live):
    if not valid(s,k,**live): return False
    return sql(s,"""UPDATE attempts SET state='STARTED' WHERE k=:k AND state='PENDING'
        AND EXISTS(SELECT 1 FROM outbox WHERE k=:k AND state IN ('CLAIMED','UNKNOWN'))
        RETURNING k""",k=k).scalar_one_or_none()==k

def first_claim(tx,k,result):
    pid=Queue()
    def rival():
        with tx() as s:
            pid.put(sql(s,"SELECT pg_backend_pid()").scalar_one())
            return claim(s,k,"B")
    with ThreadPoolExecutor(1) as pool:
        with tx() as s:
            me=sql(s,"SELECT pg_backend_pid()").scalar_one()
            require(claim(s,k,"A"),"first claim")
            future=pool.submit(rival)
            other=pid.get(timeout=5)
            require(other!=me,"same session")
            deadline=time.monotonic()+6
            while time.monotonic()<deadline:
                blockers=sql(s,"SELECT pg_blocking_pids(:p)",p=other).scalar_one()
                if blockers:
                    require(blockers==[me],"unexpected blocker")
                    result.update(blocker=me,waiter=other)
                    break
                if future.done(): raise RuntimeError("rival did not wait")
            else: raise RuntimeError("missing contention")
        require(future.result(timeout=10) is False,"duplicate claimant")

def cases(engine,result,pg):
    tx=scope_for(engine)
    checks=result["checks"]
    k,inc=uuid.uuid4().hex,uuid.uuid4().hex
    with tx() as s:
        for q in DDL: sql(s,q)
    try:
        with tx() as s: issue(s,k,inc,True)
    except Abort: pass
    else: raise RuntimeError("missed abort")
    with tx() as s:
        require(snapshot(s)==([(1,"L",7,"READY","G")],[],[],[],[]),"rollback mismatch")
    checks["rollback"]="PASS"
    with tx() as s: issue(s,k,inc)
    base=expected(k,inc)
    with tx() as s: require(snapshot(s)==base,"commit mismatch")
    checks["commit"]="PASS"
    # Separate rolled-back negative transactions vary one predicate at a time.
    for q in ("UPDATE documents SET incarnation='new'","UPDATE source_head SET revision=9",
              "UPDATE source_head SET lineage='restored'","UPDATE attempts SET state='CANCELLED'"):
        try:
            with tx() as s:
                sql(s,q)
                before=snapshot(s)
                require(not claim(s,k,"stale") and snapshot(s)==before,"stale claim")
                raise Abort()
        except Abort: pass
    checks["witness"]="PASS"
    if pg:
        first_claim(tx,k,result)
        checks["contention"]="PASS"
    else:
        with tx() as s: require(claim(s,k,"A"),"claim")
        with tx() as s: require(not claim(s,k,"B"),"duplicate")
    audit=[(k,1,"CLAIMED","A")]
    with tx() as s:
        require(snapshot(s)==base[:3]+([(k,"CLAIMED",1,"A")],audit),"claim audit")
        require(uncertain(s,k,"A",1),"unknown ack")
    audit.append((k,1,"UNKNOWN","A"))
    with tx() as s:
        require(snapshot(s)==base[:3]+([(k,"UNKNOWN",1,"A")],audit),"lost unknown")
        for live in (dict(epoch=None),dict(epoch=4),dict(scope="X"),dict(owner="X")):
            require(not consume(s,k,**live),"independent witness")
        require(not consume(s,"invalid"),"unknown key")
    checks["unknown"]="PASS"
    # Counterfactual branch from the same durable UNKNOWN state.
    try:
        with tx() as s:
            require(consume(s,k) and not claim(s,k,"B",1) and not consume(s,k),"early delivery")
            raise Abort()
    except Abort: pass
    checks["early_delivery"]="PASS"
    try:
        with tx() as s:
            sql(s,"UPDATE documents SET incarnation='new'")
            before=snapshot(s)
            require(not consume(s,k) and not claim(s,k,"B",1) and snapshot(s)==before,"queued stale")
            raise Abort()
    except Abort: pass
    checks["incarnation"]="PASS"
    with tx() as s:
        require(claim(s,k,"B",1) and not uncertain(s,k,"A",1),"recovery fence")
    audit.append((k,2,"CLAIMED","B"))
    claimed=base[:3]+([(k,"CLAIMED",2,"B")],audit)
    with tx() as s: require(snapshot(s)==claimed,"recovery mismatch")
    checks["recovery"]="PASS"
    with tx() as s: require(consume(s,k),"worker claim")
    with tx() as s:
        require(not consume(s,k),"duplicate delivery")
        require(snapshot(s)==base[:2]+([base[2][0][:-1]+("STARTED",)],)+claimed[3:],"worker state")
    checks["worker_once"]="PASS"

def exercise(lab):
    lab.start("src")
    with lab.connect("src") as c:
        c.execute("CREATE SCHEMA fixture362")
    def connect():
        c=lab.connect("src")
        c.execute("SET search_path TO fixture362")
        require(c.execute("SELECT current_schema()").fetchone()==("fixture362",),"wrong schema")
        c.autocommit=False
        return c
    engine=create_engine("postgresql+psycopg://",creator=connect,poolclass=NullPool)
    try: cases(engine,lab.result,True)
    finally: engine.dispose()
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
    lab=Lab(bindir,psycopg,result)
    return run_lab(lab,exercise)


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
