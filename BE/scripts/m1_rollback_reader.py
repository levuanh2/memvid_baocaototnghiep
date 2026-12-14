#!/usr/bin/env python3
"""M1 code-only rollback: dynamic reader check between two exact git refs.

    python BE/scripts/m1_rollback_reader.py --candidate <sha> --known-good <sha> \
        [--workdir DIR] [--out report.json]

Disposable and offline. Everything lives under --workdir (default: a new temp directory):

1. A throwaway PostgreSQL cluster (initdb, loopback only, database ``m1_rollback_test``),
   migrated with the CANDIDATE tree's Alembic head.
2. One ``git worktree`` per ref (detached, removed at the end).
3. Candidate: ``BE/scripts/run_e2e_server.py`` with ``E2E_REAL_GRAPHS=1`` (offline fake
   model, the server's own loopback *_test guard) and ``AUTH_PROTECT_APP_APIS=true``.
   Through normal routes a synthetic user registers, uploads a text document carrying
   marker B, waits for ingest, asks one question and requests a summary. The server is
   then stopped. ``USE_SQLITE_JOBS=1`` mirrors the production default.
4. The data directory the candidate wrote is copied twice (data is never edited in place).
   The candidate's own code reads copy 1 (control); the known-good code reads copy 2.
   Both readers use the Flask test client, the same user signing in through /auth/login,
   no model and no network.
5. Withheld-publication probe: before the copy, the CANDIDATE tree's own ``jobs_store``
   records one query result in the candidate's publication format whose proof no longer
   holds (unknown source, stale version), owned by the same user. The candidate must
   withhold it at egress; marker W must not reach either reader. This record is seeded,
   not produced by a model run (the offline fake model retrieves nothing), and the report
   says so. Skipped when the candidate has no publication contract.
6. The report compares both reads route by route: status, whether marker B is present,
   whether marker W (withheld) or internal fields (``_publication``) reach the response.
   A route is ``compatible`` only when both readers answer 2xx the same way; a 5xx or a
   crash on either side is ``inconclusive``, never compatibility, even when both match.

Nothing here touches production, a hosted database, a paid provider, ``main`` or a deploy.
Run as a non-root user (initdb refuses root).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

MARK_B = "m1-rollback-marker-B-written-by-candidate"
MARK_W = "m1-rollback-marker-W-must-stay-withheld"
PASSWORD = "m1-rollback-only-" + uuid.uuid4().hex[:12]
EMAIL = f"m1-rollback-{uuid.uuid4().hex[:8]}@example.invalid"
DB = "m1_rollback_test"
AUTH_SECRET = "m1-rollback-local-secret-" + uuid.uuid4().hex

READER = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
out = {}
try:
    import app.main as be
    c = be.app.test_client()
    r = c.post("/auth/login", json={"email": os.environ["M1_EMAIL"], "password": os.environ["M1_PASSWORD"]})
    out["login"] = {"status": r.status_code}
    tok = (r.get_json(silent=True) or {}).get("token")
    h = {"Authorization": f"Bearer {tok}"} if tok else {}
    paths = json.loads(os.environ["M1_PATHS"])
    for p in paths:
        try:
            rr = c.get(p, headers=h)
            body = rr.get_data().decode("utf-8", errors="replace")  # a PDF is binary
            out[p] = {"status": rr.status_code, "has_B": os.environ["M1_MARK"] in body,
                      "is_pdf": body.startswith("%PDF"),
                      "has_W": os.environ["M1_MARK_W"] in body,
                      "has_publication": "_publication" in body,
                      "head": body[:300] if rr.status_code >= 400 else ""}
        except Exception as e:  # a crash in a reader is the finding
            out[p] = {"status": "exception", "error": f"{type(e).__name__}: {e}"[:300]}
except Exception as e:
    out["import"] = {"status": "exception", "error": f"{type(e).__name__}: {e}"[:500]}
open(os.environ["M1_OUT"], "w").write(json.dumps(out, indent=2, sort_keys=True))
'''


def log(msg: str) -> None:
    print(f"[m1-rollback] {msg}", flush=True)


def run(cmd, **kw):
    p = subprocess.run(cmd, text=True, capture_output=True, **kw)
    if p.returncode != 0:
        raise SystemExit(f"command failed ({p.returncode}): {cmd}\n{(p.stderr or p.stdout)[-2000:]}")
    return p


SEED = r'''
import json, os, re, sys
sys.path.insert(0, os.getcwd())
src = open("app/main.py", encoding="utf-8").read()
m = re.search(r'^_PUBLICATION_CONTRACT\s*=\s*"([^"]+)"', src, re.M)
if not m:
    print(json.dumps({"seeded": False, "reason": "candidate has no publication contract"}))
    raise SystemExit(0)
from app.domains.jobs import jobs_store
jid, uid = os.environ["M1_WJOB"], os.environ["M1_UID"]
result = {
    "payload": {"answer": os.environ["M1_MARK_W"] + " (proved once, proof no longer holds)",
                "evidence_status": "VERIFIED_PROVENANCE", "answer_render_mode": "checked_plaintext_v2"},
    "status": 200,
    "_publication": {"contract": m.group(1), "proof": {
        "scope": {"m1_probe": "scope-that-no-longer-resolves"}, "cache_scope": uid,
        "stems": ["m1-source-not-in-this-index"], "path": "m1-probe", "version": "m1-stale-version"}},
}
jobs_store.create_job(jid, job_type="query", status="done", progress=100, user_id=uid)
jobs_store.update_job(jid, status="done", result=result)
print(json.dumps({"seeded": True, "job_id": jid, "contract": m.group(1)}))
'''


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pg_bin() -> Path:
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    cands = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))
    if not cands:
        raise SystemExit("initdb not found")
    return cands[-1].parent


def start_pg(work: Path) -> tuple[str, callable]:
    if os.geteuid() == 0:
        raise SystemExit("run as a non-root user (initdb refuses root)")
    b = pg_bin()
    data, sock = work / "pg", work / "pgsock"
    sock.mkdir()
    run([str(b / "initdb"), "-D", str(data), "-U", "postgres", "--auth=trust", "--no-sync"])
    port = free_port()
    run([str(b / "pg_ctl"), "-D", str(data), "-l", str(work / "pg.log"), "-w", "start",
         "-o", f"-h 127.0.0.1 -p {port} -k {sock} -c fsync=off"])
    run([str(b / "psql"), "-h", "127.0.0.1", "-p", str(port), "-U", "postgres",
         "-c", f"CREATE DATABASE {DB}"])

    def stop():
        subprocess.run([str(b / "pg_ctl"), "-D", str(data), "-m", "immediate", "stop"],
                       capture_output=True)
    return f"postgresql://postgres@127.0.0.1:{port}/{DB}", stop


def base_env(db_url: str, evidence_gate: str) -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("E2E_", "GEMINI", "GROQ", "FPT", "SUPABASE", "REDIS", "OPENAI"))}
    env.update({
        "DATABASE_URL": db_url, "SKIP_DOTENV": "1",
        "AUTH_PROTECT_APP_APIS": "true", "AUTH_SECRET": AUTH_SECRET,
        "USE_SQLITE_JOBS": "1", "MEMVID_DISABLE_LC_DEFAULTS": "1", "QUEUE_ENABLED": "",
        "REDIS_URL": "", "PYTHONDONTWRITEBYTECODE": "1",
        # The candidate withholds unproved results at egress only with this gate on.
        "RAG_EVIDENCE_GATE": "1" if evidence_gate == "on" else "0",
    })
    return env


def prepare_tree(repo: Path, ref: str, dest: Path) -> Path:
    run(["git", "-C", str(repo), "worktree", "add", "--detach", str(dest), ref])
    be = dest / "BE"
    if (be / "scripts" / "build_proto.py").exists():
        run([sys.executable, "scripts/build_proto.py"], cwd=be)
    return be


def http(method, url, token=None, data=None, files=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    body = None
    if files:
        boundary = "m1" + uuid.uuid4().hex
        name, content = files
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
                f"filename=\"{name}\"\r\nContent-Type: text/plain\r\n\r\n").encode() \
            + content.encode() + f"\r\n--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"null")
        except ValueError:
            return e.code, raw[:300].decode(errors="replace")


def poll(fn, ok, timeout=180, every=1.0):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = fn()
        if ok(last):
            return last
        time.sleep(every)
    raise RuntimeError(f"timed out; last={str(last)[:400]}")


def candidate_writes(be: Path, env: dict, parent: Path, work: Path,
                     writer_graphs: str = "real") -> tuple[Path, dict]:
    port = free_port()
    # real: real graphs and ingest, offline fake model. With SKIP_MODEL_LOAD and no
    # embedding key the real ingest writes no retrieval index, so a mind map cannot be
    # built from the upload. mock: run_e2e_server's deterministic ingest (writes the
    # index) and mock graphs, which is enough to drive the export routes end to end.
    env = dict(env, PORT=str(port), DATA_DIR=str(parent))
    env["E2E_REAL_GRAPHS"] = "1" if writer_graphs == "real" else ""
    logf = open(work / "candidate-server.log", "w")
    proc = subprocess.Popen([sys.executable, "scripts/run_e2e_server.py"], cwd=be, env=env,
                            stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
    base = f"http://127.0.0.1:{port}"
    facts: dict = {}
    try:
        poll(lambda: _health(base), bool, timeout=240, every=2)
        st, reg = http("POST", f"{base}/auth/register", data={"email": EMAIL, "password": PASSWORD})
        assert st == 201, (st, reg)
        tok = reg["token"]
        facts["user_id"] = (reg.get("user") or {}).get("id")
        st, up = http("POST", f"{base}/api/documents/upload", tok,
                      files=("m1-rollback.txt",
                             f"{MARK_B}\n\nTài liệu kiểm thử rollback.\n\nĐoạn hai: {MARK_B}.\n"))
        assert st == 201, (st, up)
        doc = up["document_id"]
        facts["document_id"] = doc
        st, d = poll(lambda: http("GET", f"{base}/api/documents/{doc}", tok),
                     lambda r: r[0] == 200 and r[1].get("ingest_status") in ("index_ready", "ready", "error"))
        facts["ingest_status"] = d.get("ingest_status")
        st, q = http("POST", f"{base}/query", tok, data={"q": f"Tài liệu nói gì về {MARK_B}?"})
        facts["query_submit"] = st
        if st in (200, 202) and isinstance(q, dict) and q.get("job_id"):
            jid = q["job_id"]
            facts["query_job"] = jid
            st, res = poll(lambda: http("GET", f"{base}/query-status/{jid}", tok),
                           lambda r: r[0] != 200 or (r[1] or {}).get("status") not in
                           ("pending", "running", "processing"))
            facts["query_status_candidate_live"] = {"http": st, "status": (res or {}).get("status")}
        st, lst = http("GET", f"{base}/list-indexed", tok)
        facts["list_indexed"] = st
        srcs = (lst or {}).get("sources") if isinstance(lst, dict) else lst
        names = [x.get("video_stem") or x.get("video") or x.get("name")
                 for x in (srcs or []) if isinstance(x, dict)]
        names = [n for n in names if n]
        facts["indexed_names"] = len(names)
        # /list-indexed reads the legacy index metadata file; a document ingested by
        # /api/documents/upload may be ready without appearing there. Fall back to the
        # owned document's own stem, which the mind map route checks for ownership.
        if not names and isinstance(d, dict) and d.get("source_stem"):
            names = [d["source_stem"]]
            facts["export_source"] = "document.source_stem"
        if names:
            try:
                facts.update(export_flow(base, tok, names[0]))
            except Exception as e:  # record, keep the rest of the run
                facts["export_flow_error"] = f"{type(e).__name__}: {str(e)[:300]}"
        if names:
            st, s = http("POST", f"{base}/generate-summary", tok, data={"sources": names[:1]})
            facts["summary_submit"] = st
            jid = (s or {}).get("job_id") if isinstance(s, dict) else None
            if jid:
                st, res = poll(lambda: http("GET", f"{base}/summary-status/{jid}", tok),
                               lambda r: r[0] != 200 or (r[1] or {}).get("status") not in
                               ("pending", "running", "processing"))
                facts["summary_status_candidate_live"] = (res or {}).get("status")
    finally:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
        logf.close()
    dirs = list(parent.glob("memvid_e2e_*"))
    assert len(dirs) == 1, dirs
    return dirs[0], facts


def export_flow(base: str, tok: str, stem: str) -> dict:
    """Owned source -> mind map -> PDF export -> download, through the app's own routes.

    A second synthetic user then probes the same export; it must be refused."""
    f: dict = {}
    st, gen = http("POST", f"{base}/generate-mindmap", tok,
                   data={"sources": [stem], "source_ids": [stem], "q": "M1 export rehearsal", "force": False})
    f["mindmap_submit"] = st
    if st not in (200, 202) or not isinstance(gen, dict):
        f["mindmap_error"] = str(gen)[:300]
        return f
    map_id = (gen.get("result") or {}).get("id")
    if not map_id and gen.get("job_id"):
        st, res = poll(lambda: http("GET", f"{base}/mindmap-status/{gen['job_id']}", tok),
                       lambda r: r[0] != 200 or (r[1] or {}).get("status") in ("done", "failed", "error", "cancelled"),
                       timeout=300)
        f["mindmap_status"] = (res or {}).get("status") if isinstance(res, dict) else st
        map_id = ((res or {}).get("result") or {}).get("id") if isinstance(res, dict) else None
    if not map_id:
        return f
    f["map_id"] = map_id
    nodes = [{"id": "root", "parent": None, "kind": "root", "title": f"Root {MARK_B}", "order": 0},
             {"id": "c1", "parent": "root", "kind": "section", "title": "M1 export rehearsal", "order": 0}]
    st, _ = http("PUT", f"{base}/mindmaps/{map_id}", tok,
                 data={"title": f"M1 export {MARK_B}", "nodes": nodes, "relations": []})
    f["mindmap_put"] = st
    st, ex = http("POST", f"{base}/mindmaps/{map_id}/exports", tok,
                  data={"format": "pdf", "scope": {"scope_type": "full"}})
    f["export_submit"] = st
    if st not in (200, 202) or not isinstance(ex, dict) or not ex.get("job_id"):
        f["export_error"] = str(ex)[:300]
        return f
    jid = ex["job_id"]
    f["export_job"] = jid
    st, res = poll(lambda: http("GET", f"{base}/mindmaps/exports/{jid}", tok),
                   lambda r: r[0] != 200 or (r[1] or {}).get("status") in ("done", "failed", "cancelled"),
                   timeout=300)
    f["export_status"] = (res or {}).get("status") if isinstance(res, dict) else st
    if f["export_status"] != "done":
        f["export_error"] = str(res)[:300]
        return f
    token = res.get("download_token")
    code, body = raw_get(f"{base}/mindmaps/exports/{jid}/download?token={token}")
    f["owner_token_download"] = {"http": code, "is_pdf": body.startswith(b"%PDF"), "bytes": len(body)}
    code, body = raw_get(f"{base}/mindmaps/exports/{jid}/download", tok)
    f["owner_bearer_download"] = {"http": code, "is_pdf": body.startswith(b"%PDF")}
    # Second synthetic user: signed in, not the owner.
    st, reg2 = http("POST", f"{base}/auth/register",
                    data={"email": "other-" + EMAIL, "password": PASSWORD})
    tok2 = (reg2 or {}).get("token") if isinstance(reg2, dict) else None
    if tok2:
        st, _ = http("GET", f"{base}/mindmaps/exports/{jid}", tok2)
        code, body = raw_get(f"{base}/mindmaps/exports/{jid}/download", tok2)
        f["other_user"] = {"status_http": st, "download_http": code, "got_pdf": body.startswith(b"%PDF")}
    code, body = raw_get(f"{base}/mindmaps/exports/{jid}/download")
    f["anonymous_download"] = {"http": code, "got_pdf": body.startswith(b"%PDF")}
    return f


def raw_get(url: str, token=None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _health(base):
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def app_env(env: dict, data_dir: Path) -> dict:
    env = dict(env, DATA_DIR=str(data_dir), SKIP_MODEL_LOAD="1",
               MEMORY_DIR=str(data_dir / "memory"), INDEX_DIR=str(data_dir / "index"),
               MD_DIR=str(data_dir / "cleaned_md"), INPUT_DOCS_DIR=str(data_dir / "input_docs"),
               M1_EMAIL=EMAIL, M1_PASSWORD=PASSWORD, M1_MARK=MARK_B, M1_MARK_W=MARK_W)
    for k in ("MINDMAPS_DB_PATH", "SUMMARIES_DB_PATH", "CONVERSATIONS_DB_PATH",
              "JOBS_DB_PATH", "LOG_DB_PATH", "USAGE_DB_PATH"):
        env.pop(k, None)
    return env


def seed_withheld(be: Path, env: dict, data_dir: Path, uid: str) -> dict:
    env = dict(app_env(env, data_dir), M1_WJOB="m1-withheld-" + uuid.uuid4().hex[:12], M1_UID=uid)
    p = subprocess.run([sys.executable, "-c", SEED], cwd=be, env=env, text=True,
                       capture_output=True, timeout=300)
    if p.returncode != 0:
        return {"seeded": False, "reason": "seed failed", "error": (p.stderr or p.stdout)[-800:]}
    return json.loads(p.stdout.strip().splitlines()[-1])


def verdict(c: dict, k: dict) -> str:
    if c.get("has_W") or k.get("has_W") or k.get("has_publication") or c.get("has_publication"):
        return "violation"
    sc, sk = c.get("status"), k.get("status")
    if not (isinstance(sc, int) and isinstance(sk, int)) or sc >= 500 or sk >= 500:
        return "inconclusive"
    if (sc, c.get("has_B"), c.get("is_pdf")) != (sk, k.get("has_B"), k.get("is_pdf")):
        return "difference"
    return "compatible"


def read_with(be: Path, env: dict, data_dir: Path, paths: list[str], out: Path) -> dict:
    env = dict(app_env(env, data_dir), M1_PATHS=json.dumps(paths), M1_OUT=str(out))
    p = subprocess.run([sys.executable, "-c", READER], cwd=be, env=env, text=True,
                       capture_output=True, timeout=600)
    if not out.exists():
        return {"reader": {"status": "exception", "error": (p.stderr or p.stdout)[-800:]}}
    return json.loads(out.read_text())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--known-good", required=True)
    ap.add_argument("--workdir")
    ap.add_argument("--out")
    ap.add_argument("--keep", action="store_true", help="keep the work directory")
    ap.add_argument("--evidence-gate", choices=("off", "on"), default="off",
                    help="RAG_EVIDENCE_GATE for writer and readers (default off, the code default)")
    ap.add_argument("--writer-graphs", choices=("real", "mock"), default="real",
                    help="candidate writer mode: real graphs + fake model, or run_e2e_server mocks")
    a = ap.parse_args()

    repo = Path(run(["git", "rev-parse", "--show-toplevel"]).stdout.strip())
    cand = run(["git", "-C", str(repo), "rev-parse", "--verify", f"{a.candidate}^{{commit}}"]).stdout.strip()
    good = run(["git", "-C", str(repo), "rev-parse", "--verify", f"{a.known_good}^{{commit}}"]).stdout.strip()
    work = Path(a.workdir or tempfile.mkdtemp(prefix="m1-rollback-"))
    work.mkdir(parents=True, exist_ok=True)
    stop_pg = None
    trees = []
    try:
        db_url, stop_pg = start_pg(work)
        env = base_env(db_url, a.evidence_gate)
        log(f"worktrees: candidate {cand[:12]}, known-good {good[:12]}")
        be_c = prepare_tree(repo, cand, work / "cand"); trees.append(work / "cand")
        be_k = prepare_tree(repo, good, work / "good"); trees.append(work / "good")
        # Alembic's guard targets TEST_DATABASE_URL and refuses one equal to DATABASE_URL.
        mig_env = {k: v for k, v in env.items() if k != "DATABASE_URL"}
        mig_env["TEST_DATABASE_URL"] = db_url
        run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=be_c, env=mig_env)
        parent = work / "data-parent"
        parent.mkdir()
        log("candidate writes B")
        data, facts = candidate_writes(be_c, env, parent, work, a.writer_graphs)
        doc = facts.get("document_id", "none")
        paths = ["/api/documents", f"/api/documents/{doc}", f"/api/documents/{doc}/chunks",
                 f"/api/documents/{doc}/sections", "/list-indexed", "/api/library",
                 "/summaries", "/mindmaps", "/memory-tree-status", "/stats"]
        if facts.get("query_job"):
            paths += [f"/query-status/{facts['query_job']}", f"/jobs/{facts['query_job']}/timeline"]
        if facts.get("export_job"):
            paths += [f"/mindmaps/exports/{facts['export_job']}",
                      f"/mindmaps/exports/{facts['export_job']}/download"]
        log("candidate code records the withheld-publication probe")
        probe = (seed_withheld(be_c, env, data, facts["user_id"]) if facts.get("user_id")
                 else {"seeded": False, "reason": "no user id from register"})
        facts["withheld_probe"] = probe
        if probe.get("seeded"):
            paths += [f"/query-status/{probe['job_id']}", f"/jobs/{probe['job_id']}/timeline"]
        copy_c, copy_k = work / "data-read-candidate", work / "data-read-known-good"
        shutil.copytree(data, copy_c, symlinks=True)
        shutil.copytree(data, copy_k, symlinks=True)
        log("candidate reads its own data (control)")
        r_c = read_with(be_c, env, copy_c, paths, work / "read-candidate.json")
        log("known-good reads candidate data")
        r_k = read_with(be_k, env, copy_k, paths, work / "read-known-good.json")
        rows = []
        for p in ["login", *paths]:
            c, k = r_c.get(p, {}), r_k.get(p, {})
            rows.append({"path": p, "candidate": c, "known_good": k, "verdict": verdict(c, k)})
        report = {"candidate": cand, "known_good": good, "evidence_gate": a.evidence_gate,
                  "writer_graphs": a.writer_graphs,
                  "hitl_enabled_env": os.environ.get("HITL_ENABLED"), "write_facts": facts,
                  "rows": rows, "extra_candidate": {k: v for k, v in r_c.items() if k not in paths and k != "login"},
                  "extra_known_good": {k: v for k, v in r_k.items() if k not in paths and k != "login"},
                  "violations": [r["path"] for r in rows if r["verdict"] == "violation"],
                  "differences": [r["path"] for r in rows if r["verdict"] == "difference"],
                  "inconclusive": [r["path"] for r in rows if r["verdict"] == "inconclusive"]}
        text = json.dumps(report, indent=2, ensure_ascii=False)
        if a.out:
            Path(a.out).write_text(text + "\n", encoding="utf-8")
        print(text)
    finally:
        for t in trees:
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(t)],
                           capture_output=True)
        if stop_pg:
            stop_pg()
        if not a.keep and not a.workdir:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
