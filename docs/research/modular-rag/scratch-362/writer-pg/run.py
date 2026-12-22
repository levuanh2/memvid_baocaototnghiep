#!/usr/bin/env python3
"""#362 disposable PostgreSQL writer check. No generic DSN or existing database."""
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

import hashlib
import importlib.util
from queue import Queue
from unittest.mock import patch

TOOLS = ("postgres","initdb")
HERE = Path(__file__).resolve().parent
REF = "e4932a1d9d9d8c19d3ab51389f7a96476a694f02"
PATH = "BE/app/domains/documents/repository.py"
PINS = {PATH:"536de1c434b8e95990059e93c52dc4beebb7bc94",
        "BE/app/db/__init__.py":"ca440319a484264ef338d488d10ed419c87ea07c",
        "BE/app/db/models.py":"8cabfe941e891d541e3ee6f0b6adb06e8f853646"}
PATCH = "4c7190bec17b0aeb8a85ee6b5f77d55203bc3c42af49ee32c79c1c20c908ee67"
CASES = ("rollback","head_first","blocked_contender","commit","stale","empty")
DOC = uuid.UUID(int=1)
OLD = uuid.UUID(int=2)

def receipt():
    return dict(status="NOT RUN", cleanup="not created", target=REF, patch=PATCH,
                checks=dict.fromkeys(CASES,"NOT RUN"))

def prepare(source):
    source=source.resolve(strict=True)
    for name,pin in PINS.items():
        data=(source/name).read_bytes()
        require(hashlib.sha1(b"blob %d\0"%len(data)+data).hexdigest()==pin,"source mismatch")
    delta=HERE/"writer.patch"
    require(hashlib.sha256(delta.read_bytes()).hexdigest()==PATCH,"patch mismatch")
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch:
        dest=Path(scratch)/PATH
        dest.parent.mkdir(parents=True)
        shutil.copyfile(source/PATH,dest)
        for flags in (["--check"],[]):
            subprocess.run(["git","apply",*flags,str(delta)],cwd=scratch,check=True,
                           env={"PATH":"/usr/bin:/bin","HOME":scratch,"GIT_CEILING_DIRECTORIES":"/tmp"})
        require(hashlib.sha256(dest.read_bytes()).hexdigest()==
                "6d9ed99d1182829f6b36c762f37c0e77e69ce4f72dd8f3f62453a7549285d638","patched bytes")
        sys.path.insert(0,str(source/"BE"))
        spec=importlib.util.spec_from_file_location("writer362",dest)
        repo=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(repo)
        from app import db
        require(repo.session_scope is db.session_scope and
                Path(db.__file__).resolve()==source/"BE/app/db/__init__.py","wrong session scope")
        return repo,db

def verify(actual,rev,rows):
    expected=([(1,"L",rev,"READY" if rev==7 else "BLOCKED","G" if rev==7 else None)],
              [(DOC,"processing")],rows)
    require(actual==expected,"source or revision mismatch")

def snapshot(c):
    return tuple(c.exec_driver_sql(q).all() for q in (
        "SELECT singleton,lineage,revision,phase,active_generation FROM source_head",
        "SELECT id,status FROM documents",
        "SELECT id,document_id,chunk_index,text FROM document_chunks ORDER BY chunk_index"))

def barrier(raw,other):
    me=raw.info.backend_pid
    require(me!=other,"shared backend")
    until=time.monotonic()+6
    while time.monotonic()<until:
        blockers=raw.execute("SELECT pg_blocking_pids(%s)",(other,)).fetchone()[0]
        if blockers:
            require(blockers==[me],"wrong blocker")
            locks=raw.execute("""SELECT pid,relation::regclass::text,mode FROM pg_locks
                WHERE pid IN (%s,%s) AND granted AND relation IN
                ('source_head'::regclass,'documents'::regclass,'document_chunks'::regclass)""",
                (me,other)).fetchall()
            require(set(locks)=={(p,"source_head","RowExclusiveLock") for p in (me,other)},
                    "unexpected relation lock order")
            return
    raise RuntimeError("no verified waiter")

def exercise(lab):
    from sqlalchemy import create_engine,event
    from sqlalchemy.pool import NullPool
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.exc import IntegrityError
    repo,db=lab.writer
    lab.start("src")
    def connect():
        conn=lab.connect("src")
        conn.autocommit=False
        return conn
    engine=create_engine("postgresql+psycopg://",creator=connect,poolclass=NullPool)
    checks=lab.result["checks"]
    def write(rev,rows):
        return repo.replace_chunks(str(DOC),rows,expected_lineage="L",expected_revision=rev)
    with engine.begin() as c:
        run=c.exec_driver_sql
        run("CREATE TABLE documents(id uuid PRIMARY KEY,status text NOT NULL)")
        run("CREATE TABLE sections(id uuid PRIMARY KEY)")
        repo.DocumentChunk.__table__.create(c)
        run("CREATE TABLE source_head(singleton int PRIMARY KEY CHECK(singleton=1),lineage text NOT NULL,revision bigint NOT NULL,phase text NOT NULL,active_generation text)")
        run("INSERT INTO source_head VALUES(1,'L',7,'READY','G')")
        run("INSERT INTO documents VALUES(%s,'processing')",(DOC,))
        run("INSERT INTO document_chunks(id,document_id,chunk_index,text) VALUES(%s,%s,0,'A')",(OLD,DOC))
    before=[(OLD,DOC,0,"A")]
    with patch.object(db,"get_session_factory",return_value=sessionmaker(engine)):
        with engine.connect() as c:
            verify(snapshot(c),7,before)
        try:
            write(7,[dict(text="X",chunk_index=1),dict(text="Y",chunk_index=1)])
        except IntegrityError as exc:
            require(exc.orig.sqlstate=="23505" and exc.orig.diag.constraint_name==
                    "uq_document_chunks_doc_index","wrong rollback")
        else:
            raise RuntimeError("duplicate accepted")
        with engine.connect() as c:
            verify(snapshot(c),7,before)
        checks["rollback"]="PASS"
        waiter=Queue()
        ids=[]
        def inserted(mapper,connection,target):
            ids.append(uuid.UUID(str(target.id)))
        def starting(conn,cur,sql,params,ctx,many):
            if "UPDATE source_head" in sql and conn.info.get("second"):
                waiter.put(cur.connection.info.backend_pid)
        def contend():
            with engine.connect() as c:
                c.info["second"]=True
                verify(snapshot(c),7,before)
                c.rollback()
                # Bind only this thread's session to the observed connection.
                local.bind=c
                try:
                    write(7,[dict(text="stale")])
                except ValueError as exc:
                    require(str(exc)=="unavailable or stale source","wrong contender error")
                    return snapshot(c)
                raise RuntimeError("stale commit")
        def updated(conn,cur,sql,params,ctx,many):
            if "UPDATE source_head" in sql and not conn.info.get("second") and not pending:
                pending.append(pool.submit(contend))
                other=waiter.get(timeout=5)
                barrier(cur.connection,other)
                lab.result["blocker_pid"]=cur.connection.info.backend_pid
                lab.result["waiter_pid"]=other
                checks["head_first"]=checks["blocked_contender"]="PASS"
        import threading
        local=threading.local()
        pending=[]
        from sqlalchemy.orm import Session
        def factory():
            return Session(bind=getattr(local,"bind",engine))
        event.listen(engine,"before_cursor_execute",starting)
        event.listen(engine,"after_cursor_execute",updated)
        event.listen(repo.DocumentChunk,"after_insert",inserted)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool, patch.object(db,"get_session_factory",return_value=factory):
                require(write(7,[dict(text=" B ")])==1,"wrong count")
                require(len(ids)==1 and ids[0]!=OLD,"missing fresh id")
                after=[(ids[0],DOC,0,"B")]
                verify(pending[0].result(timeout=10),8,after)
                checks["stale"]="PASS"
        finally:
            event.remove(engine,"before_cursor_execute",starting)
            event.remove(engine,"after_cursor_execute",updated)
            event.remove(repo.DocumentChunk,"after_insert",inserted)
        with engine.connect() as c:
            verify(snapshot(c),8,after)
        checks["commit"]="PASS"
        require(write(8,[])==0,"wrong empty count")
        with engine.connect() as c:
            verify(snapshot(c),9,[])
        checks["empty"]="PASS"
    engine.dispose()
def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--pg-bin", required=True, type=Path, help="absolute trusted PostgreSQL bin directory")
    parser.add_argument("--source",required=True,type=Path)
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
    lab.writer=prepare(options.source)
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
