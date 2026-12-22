#!/usr/bin/env python3
"""#362 writer experiment on disposable PostgreSQL (scratch receipt; synthetic rows only).

Runs Dot Business's exact writer slice (a048dd73 build.py output, SHA-256 pinned) through the
app's real `app.db.session_scope` against a throwaway PostgreSQL 16 cluster made here, on
127.0.0.1 only, with the real Alembic schema from rev362 8fb3043f (real documents and
document_chunks tables, real FK and unique constraint). The `source_head` singleton is the
experiment's own proposed table, created by this harness exactly as the writer expects it.

Answers Personal Dot 6462584092: two sessions, actual FK, explicit verified lock ordering,
commit and rollback of exact rows + source revision, stale contender rejected, and no EMPTY
corpus inference from one document. Not tested here (still BLOCKED): trusted job/document
incarnation binding, caller failure propagation, any reader, publication, gate or serving
change. Nothing is applied to a running app.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

PIN = "6d9ed99d1182829f6b36c762f37c0e77e69ce4f72dd8f3f62453a7549285d638"
DBNAME = "w362_test"


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pg-bin", required=True)
    ap.add_argument("--app", required=True, help="rev362 checkout (8fb3043f)")
    ap.add_argument("--slice", required=True, help="writer dir after build.py")
    a = ap.parse_args()
    app, slice_dir = Path(a.app).resolve(), Path(a.slice).resolve()
    built = slice_dir / "BE/app/domains/documents/repository.py"
    rep: dict = {"record": "#362 writer slice on disposable PostgreSQL (scratch, synthetic rows)",
                 "not_tested": ["trusted job/document incarnation binding", "caller failure propagation",
                                "reader", "publication", "gate", "serving", "end-to-end ingest"],
                 "slice_sha256": hashlib.sha256(built.read_bytes()).hexdigest()}
    rep["slice_pin_ok"] = rep["slice_sha256"] == PIN
    results: dict = {}
    tmp = Path(tempfile.mkdtemp(prefix="w362-"))
    data, port = tmp / "data", free_port()
    pg = lambda *x: subprocess.run([str(Path(a.pg_bin) / x[0]), *x[1:]], capture_output=True, text=True)
    proc = None
    try:
        r = pg("initdb", "-D", str(data), "-U", "postgres", "--auth=trust", "-E", "UTF8", "--no-locale")
        assert r.returncode == 0, r.stderr[-400:]
        proc = subprocess.Popen([str(Path(a.pg_bin) / "postgres"), "-D", str(data), "-p", str(port),
                                 "-c", "listen_addresses=127.0.0.1", "-c", f"unix_socket_directories={tmp}",
                                 "-c", "fsync=off"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            if pg("pg_isready", "-h", "127.0.0.1", "-p", str(port)).returncode == 0:
                break
            time.sleep(0.2)
        assert pg("createdb", "-h", "127.0.0.1", "-p", str(port), "-U", "postgres", DBNAME).returncode == 0
        url = f"postgresql://postgres@127.0.0.1:{port}/{DBNAME}"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG") and k not in ("DATABASE_URL",)}
        env.update({"SKIP_DOTENV": "1", "TEST_DATABASE_URL": url})
        mig = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=app / "BE", env=env,
                             capture_output=True, text=True)
        rep["alembic_exit"] = mig.returncode
        assert mig.returncode == 0, mig.stderr[-600:]
        os.environ.pop("TEST_DATABASE_URL", None)
        os.environ.update({"SKIP_DOTENV": "1", "DATABASE_URL": url})
        sys.path.insert(0, str(app / "BE"))
        import psycopg
        from app import db as appdb
        spec = importlib.util.spec_from_file_location("slice_repository", built)
        repo = importlib.util.module_from_spec(spec); spec.loader.exec_module(repo)
        rep["uses_real_session_scope"] = repo.session_scope is appdb.session_scope
        rep["engine_url"] = appdb.get_engine().url.render_as_string(hide_password=True)
        rep["server_version"] = None
        conn = lambda: psycopg.connect(url, autocommit=False)
        with conn() as c:
            rep["server_version"] = c.execute("show server_version").fetchone()[0]
            rep["chunk_fk"] = c.execute(
                "select conname, pg_get_constraintdef(oid) from pg_constraint "
                "where conrelid='document_chunks'::regclass and contype in ('f','u') order by conname").fetchall()
            c.execute("create table source_head(singleton integer primary key check(singleton=1), "
                      "lineage text not null, revision bigint not null, phase text not null, active_generation text)")
            c.commit()
        rep["fk_to_documents"] = any("REFERENCES documents(id)" in d for _, d in rep["chunk_fk"])
        user, d1, d2 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())

        def reset():
            with conn() as c:
                c.execute("delete from document_chunks"); c.execute("delete from documents")
                c.execute("delete from users"); c.execute("delete from source_head")
                c.execute("insert into users(id,full_name,email,password_hash) values (%s,'w',%s,'x')",
                          (user, f"w-{user[:8]}@example.invalid"))
                for d in (d1, d2):
                    c.execute("insert into documents(id,user_id,title,file_type,file_path,status) "
                              "values (%s,%s,'t','txt','synthetic/t.txt','processing')", (d, user))
                c.execute("insert into document_chunks(id,document_id,chunk_index,text) values "
                          "(%s,%s,0,'A1'),(%s,%s,0,'A2')", (str(uuid.uuid4()), d1, str(uuid.uuid4()), d2))
                c.execute("insert into source_head values (1,'L',7,'READY','G')")
                c.commit()
            return state()

        def state():
            with conn() as c:
                head = c.execute("select singleton,lineage,revision,phase,active_generation from source_head").fetchall()
                rows = c.execute("select id::text,document_id::text,chunk_index,text from document_chunks "
                                 "order by document_id,chunk_index").fetchall()
                docs = c.execute("select id::text,status from documents order by id").fetchall()
            return [list(h) for h in head], [list(x) for x in rows], [list(x) for x in docs]

        def chunks_of(st, d):
            return [(x[2], x[3]) for x in st[1] if x[1] == d]

        def write(doc, rows, lin="L", rev=7):
            return repo.replace_chunks(doc, rows, expected_lineage=lin, expected_revision=rev)

        def raises(fn, exc=Exception):
            try:
                fn()
            except exc as e:
                return type(e).__name__ + ": " + str(e)[:120]
            return None

        def in_thread(fn):
            box = {}
            def run():
                try:
                    box["ok"] = fn()
                except Exception as e:
                    box["err"] = type(e).__name__ + ": " + str(e)[:120]
            t = threading.Thread(target=run, daemon=True); t.start()
            return t, box

        def waiting_writers(n, timeout=10):
            """Backends of this database waiting on a lock, other than the given holders."""
            end = time.time() + timeout
            while time.time() < end:
                with psycopg.connect(url, autocommit=True) as c:
                    w = c.execute(
                        "select pid, left(regexp_replace(query, '\\s+', ' ', 'g'), 80), pg_blocking_pids(pid) "
                        "from pg_stat_activity where datname=%s and wait_event_type='Lock' order by pid",
                        (DBNAME,)).fetchall()
                if len(w) >= n:
                    return [[p, q, list(b)] for p, q, b in w]
                time.sleep(0.05)
            return [[p, q, list(b)] for p, q, b in w]

        # 1 commit: exact rows replaced, head advanced and BLOCKED, other doc untouched; replay refused
        before = reset()
        n = write(d1, [{"text": "B"}, {"text": "C"}])
        after = state()
        replay = raises(lambda: write(d1, [{"text": "D"}]), ValueError)
        results["commit"] = {
            "returned_2": n == 2,
            "head_8_blocked_no_active": after[0] == [[1, "L", 8, "BLOCKED", None]],
            "doc1_rows_exact": chunks_of(after, d1) == [(0, "B"), (1, "C")],
            "doc1_old_row_ids_gone": not ({x[0] for x in before[1] if x[1] == d1} & {x[0] for x in after[1]}),
            "doc2_untouched": [x for x in after[1] if x[1] == d2] == [x for x in before[1] if x[1] == d2],
            "replay_with_old_revision_refused": bool(replay and "stale" in replay),
            "state_unchanged_after_replay": state() == after}
        # 2 rollback on commit-time unique violation: everything as before, revision included
        before = reset()
        err = raises(lambda: write(d1, [{"text": "B", "chunk_index": 1}, {"text": "C", "chunk_index": 1}]))
        results["rollback_unique_violation"] = {"raised_integrity": bool(err and "IntegrityError" in err),
                                                "state_identical": state() == before}
        # 3 rollback on an error after the delete
        before = reset()
        err = raises(lambda: write(d1, [{"text": "B", "chunk_index": "bad"}]))
        results["rollback_after_delete"] = {"raised": bool(err), "error": err, "state_identical": state() == before}
        # 4 FK: a chunk for a document id that does not exist is refused by the real FK (writer path)
        before = reset()
        with conn() as c:
            c.execute("delete from source_head"); c.execute("insert into source_head values (1,'L',7,'READY','G')")
            c.commit()
        ghost = str(uuid.uuid4())
        err = raises(lambda: write(ghost, [{"text": "X"}]), ValueError)
        results["missing_document"] = {"refused": bool(err and "document" in err), "state_identical": state() == before}
        # 5 token and fence refusals, state unchanged each time
        tok = {}
        before = reset()
        for lin, rev in [("M", 7), ("L", 6), ("L", 8), (None, 7), ("L", True), ("L", None), ("L", 2**63 - 1)]:
            e = raises(lambda: write(d1, [{"text": "B"}], lin, rev), ValueError)
            tok[f"{lin!r},{rev!r}"] = bool(e) and state() == before
        results["token_refusals"] = tok
        fen = {}
        for sql in ["update documents set status='deleted' where id='%s'" % d1,
                    "update source_head set phase='QUARANTINE'", "delete from source_head"]:
            reset()
            with conn() as c:
                c.execute(sql); c.commit()
            b = state()
            e = raises(lambda: write(d1, [{"text": "B"}]), ValueError)
            fen[sql.split(" where")[0]] = bool(e) and state() == b
        results["fence_refusals"] = fen
        # 6 one document emptied: head BLOCKED, never EMPTY; the other document's chunks stay
        before = reset()
        n = write(d1, [{"text": "   "}])
        after = state()
        results["one_document_empty"] = {"returned_0": n == 0, "head_blocked_not_empty": after[0] == [[1, "L", 8, "BLOCKED", None]],
                                         "doc1_no_rows": chunks_of(after, d1) == [], "doc2_rows_kept": chunks_of(after, d2) == [(0, "A2")]}
        # 7 lock order: the writer takes the head row first, then waits on the document row
        reset()
        holder = conn(); holder.execute("select id from documents where id=%s for update", (d1,))
        hpid = holder.info.backend_pid
        t, box = in_thread(lambda: write(d1, [{"text": "L7"}]))
        w = waiting_writers(1)
        probe = psycopg.connect(url, autocommit=False)
        try:
            probe.execute("select 1 from source_head where singleton=1 for update nowait"); head_free = True
        except psycopg.errors.LockNotAvailable:
            head_free = False
        probe.rollback(); probe.close()
        holder.rollback(); holder.close(); t.join(15)
        after = state()
        results["lock_order_head_first"] = {
            "writer_waits_on_document_select": len(w) == 1 and "documents" in w[0][1].lower() and w[0][2] == [hpid],
            "head_row_already_locked_by_writer": head_free is False,
            "writer_completed_after_release": box.get("ok") == 1 and after[0] == [[1, "L", 8, "BLOCKED", None]],
            "waiting": w}
        # 8 stale contender: another session holds the head and advances it; the writer is refused
        reset()
        other = conn(); other.execute("update source_head set revision=8, phase='BLOCKED', active_generation=null")
        opid = other.info.backend_pid
        t, box = in_thread(lambda: write(d1, [{"text": "LOSE"}]))
        w = waiting_writers(1)
        other.execute("delete from document_chunks where document_id=%s", (d1,))
        other.execute("insert into document_chunks(id,document_id,chunk_index,text) values (%s,%s,0,'WIN')",
                      (str(uuid.uuid4()), d1))
        other.commit(); other.close(); t.join(15)
        after = state()
        results["stale_contender_refused"] = {
            "writer_waited_on_head_update": len(w) == 1 and "source_head" in w[0][1].lower() and w[0][2] == [opid],
            "writer_refused_stale": "stale" in (box.get("err") or ""),
            "final_is_contender_state": after[0] == [[1, "L", 8, "BLOCKED", None]] and chunks_of(after, d1) == [(0, "WIN")],
            "waiting": w}
        # 9 two real writers, same expected revision, different documents of the one corpus
        reset()
        gate = conn(); gate.execute("select 1 from source_head where singleton=1 for update")
        gpid = gate.info.backend_pid
        ta, ba = in_thread(lambda: write(d1, [{"text": "WA"}]))
        tb, bb = in_thread(lambda: write(d2, [{"text": "WB"}]))
        w = waiting_writers(2)
        gate.rollback(); gate.close(); ta.join(15); tb.join(15)
        after = state()
        oks = [b for b in (ba, bb) if b.get("ok") == 1]
        errs = [b for b in (ba, bb) if "stale" in (b.get("err") or "")]
        win_d1 = ba.get("ok") == 1
        results["two_writers_one_wins"] = {
            # PostgreSQL queues the second waiter behind the first on the same row, so the chain
            # must root at the gate: one waits on the gate, the other on the gate or that waiter.
            "both_waited_on_head_update": len(w) == 2 and all("source_head" in x[1].lower() for x in w)
            and any(x[2] == [gpid] for x in w)
            and all(set(x[2]) <= {gpid} | {y[0] for y in w} and x[2] for x in w),
            "exactly_one_success_one_stale": len(oks) == 1 and len(errs) == 1,
            "head_advanced_once": after[0] == [[1, "L", 8, "BLOCKED", None]],
            "winner_rows_loser_untouched": (chunks_of(after, d1), chunks_of(after, d2)) ==
            (([(0, "WA")], [(0, "A2")]) if win_d1 else ([(0, "A1")], [(0, "WB")])),
            "waiting": w}
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:600]
    finally:
        try:
            from app import db as appdb
            if appdb._engine is not None:
                appdb._engine.dispose()
        except Exception:
            pass
        if proc:
            proc.terminate()
            try:
                proc.wait(20)
            except Exception:
                proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)
        rep["cleanup_removed"] = not tmp.exists()
    rep["results"] = results

    def flat(d, pre=""):
        for k, v in d.items():
            if k in ("waiting", "error"):
                continue
            if isinstance(v, dict):
                yield from flat(v, pre + k + ".")
            else:
                yield pre + k, v
    checks = dict(flat(results))
    checks.update({"slice_pin_ok": rep["slice_pin_ok"], "uses_real_session_scope": rep.get("uses_real_session_scope") is True,
                   "fk_to_documents": rep.get("fk_to_documents") is True})
    fails = [k for k, v in checks.items() if v is not True]
    if "stopped" in rep:
        fails.append("stopped")
    rep["passed"], rep["total"] = sum(1 for v in checks.values() if v is True), len(checks)
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    print(json.dumps(rep, indent=1, default=str))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
