#!/usr/bin/env python3
"""M1 L-M1-5c: forward-only HOLD/ABORT rehearsal on the locked candidate image (scratch, fake data).

Dot Business's 5c outline (7914369405) as Personal Dot scoped it (6442684030): rehearse
a failure before traffic and a failure with accepted work after admission; keep traffic
closed on ambiguity; preserve original data and the disposition evidence; reopening is
the owner's explicit decision, never automatic. Same scratch edge and isolated test
provider as 5a. No rollback image exists (forward-only, RG-07).

A. abort_before_traffic: web starts with a posture gate failing on purpose
   (AUTH_PROTECT_APP_APIS=false). /ready never reaches 200, so the edge never opens.
   Client requests through the edge get 503 and nothing is forwarded; the database gains
   no user, document or job.
B. abort_after_admission: normal start, edge opens, an owner upload is accepted and is
   observably mid-flight (the provider has been called and the job reads running). A
   failure is declared: the marker withdraws the instance, the edge refuses new requests,
   then SIGTERM; the drain receipt records the cut job. With writes stopped (web exited,
   no other writer), the lane fingerprints PostgreSQL (pg_dump of the business database),
   the SQLite files with their WAL/SHM, and the index directory. A replacement web from the
   same image starts on the same data: the cut job is marked interrupted, not re-run (the
   provider's call count does not move), the edge stays withdrawn, and the fingerprinted
   files other than the job store are unchanged. The job store's only change is the
   reconcile's own disposition, which the lane records.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


upx = _load("upx", HERE / "m1_upload_executor_rehearsal.py")
life = _load("life", HERE / "m1_l4_lifecycle_lane.py")
a5 = _load("a5", HERE / "m1_l4_5a_lane.py")
sh, docker, inspect, env_args, role_env = upx.sh, upx.docker, upx.inspect, upx.env_args, upx.role_env
DB, OBS, pyin = upx.DB, a5.OBS, a5.pyin

STUB_STATS = r"""
import http.client, json
c = http.client.HTTPConnection("llm", 11434, timeout=5)
c.request("GET", "/__stub/stats"); print(c.getresponse().read().decode())
"""


def fingerprint(root: Path, skip=()) -> dict:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not any(s in p.name for s in skip):
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--candidate-ref", "--postgres-ref", "--app-commit", "--workdir", "--out"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    work = Path(a.workdir).resolve(); work.mkdir(parents=False)
    run = "m1l4c" + secrets.token_hex(4); net = f"{run}_app"
    cand_id = docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    rep = {"record": "M1 L-M1-5c forward-only HOLD/ABORT rehearsal (scratch, fake data, not an operation plan)",
           "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "app_commit": a.app_commit, "candidate_image_id": cand_id}
    fails, started, containers = [], [], []
    data = work / "data"
    for d in ("index", "memory", "input_docs"):
        (data / d).mkdir(parents=True)
    vols = sum((["-v", f"{data / d}:/app/{d}"] for d in ("index", "memory", "input_docs")), [])
    for d, f in (("edge", "m1_l4_edge_proxy.py"), ("llm", "m1_l4_llm_stub.py")):
        (work / d).mkdir(); (work / d / (d + ".py")).write_text((HERE / f).read_text())
    hf = work / "hf"; hf.mkdir()

    def q(sql):
        return sh(["docker", "exec", pg, "psql", "-U", "postgres", "-d", DB, "-At", "-c", sql],
                  check=False).stdout.strip()

    def counts():
        return {t: q(f"SELECT count(*) FROM {t}") for t in ("users", "documents")}

    try:
        docker("network", "create", "--internal", net)
        pg = docker("run", "-d", "--name", f"{run}_db", "--network", net, "--network-alias", "db",
                    "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
                    "-e", f"POSTGRES_DB={DB}", a.postgres_ref); started.append(pg)
        for _ in range(120):
            if sh(["docker", "exec", pg, "pg_isready", "-U", "postgres", "-d", DB], check=False).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        mig = sh(["docker", "run", "--rm", "--network", net, "-e", "SKIP_DOTENV=1",
                  "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{DB}", "--entrypoint", "python",
                  a.candidate_ref, "-m", "alembic", "upgrade", "head"], check=False)
        if mig.returncode:
            raise RuntimeError("migration failed: " + mig.stderr.strip()[-300:])
        pre = sh(["docker", "run", "--rm", "-v", f"{hf}:/hf", "-e", "HF_HOME=/hf", "--entrypoint", "python",
                  a.candidate_ref, "-c", "from sentence_transformers import SentenceTransformer as S; "
                  "S('sentence-transformers/all-MiniLM-L6-v2')"], check=False)
        rep["model_prefetch_exit"] = pre.returncode
        stub = docker("run", "-d", "--name", f"{run}_llm", "--network", net, "--network-alias", "llm",
                      "-e", "STUB_DELAY=6", "-v", f"{work / 'llm'}:/llm:ro", "--entrypoint", "python",
                      a.candidate_ref, "-I", "/llm/llm.py"); started.append(stub)
        base_env = role_env("web", "thread", a.app_commit)
        base_env.pop("SKIP_MODEL_LOAD", None)
        base_env.update({"HF_HOME": "/hf", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                         "LATE_CHUNKING": "0", "EMBEDDING_MODEL_NAME": "sentence-transformers/all-MiniLM-L6-v2",
                         "READINESS_PRESTOP_DIR": "/run/prestop", "OLLAMA_HOST": "http://llm:11434",
                         "AUTH_SECRET": "m1-l4c-throwaway-" + secrets.token_hex(8)})

        def start_web(name, env):
            c = docker("run", "-d", "--name", name, "--network", net, "--network-alias", "backend",
                       "--tmpfs", "/run/prestop", "-v", f"{hf}:/hf:ro", *vols, *env_args(env), a.candidate_ref)
            started.append(c); containers.append(c)
            return c

        def start_edge(name):
            c = docker("run", "-d", "--name", name, "--network", net, "--network-alias", "edge",
                       "-v", f"{work / 'edge'}:/edge:ro", "--entrypoint", "python", a.candidate_ref, "-I",
                       "/edge/edge.py")
            started.append(c); containers.append(c)
            return c

        # ---- A. failure before traffic
        before = counts()
        bad = dict(base_env, AUTH_PROTECT_APP_APIS="false")
        webA = start_web(f"{run}_webA", bad)
        edgeA = start_edge(f"{run}_edgeA")
        oA = pyin(a.candidate_ref, net, OBS, {"op": "wait_edge_open", "timeout": 90})
        tryA = pyin(a.candidate_ref, net, life.CLIENT, {"host": "edge", "step": "upload",
                    "email_a": f"a-{run}@example.invalid", "email_b": f"b-{run}@example.invalid",
                    "pw": "l4c-" + secrets.token_hex(6), "fname": "a.txt", "text": "Synthetic. " * 50})
        readyA = pyin(a.candidate_ref, net, OBS, {"op": "edge_stats"})
        afterA = counts()
        A = {"edge_state": oA["stats"].get("state"), "baseline_status": oA["baseline"]["status"],
             "forwarded": readyA["stats"]["forwarded"], "refused": readyA["stats"]["refused"],
             "register_and_upload": [tryA.get("register"), tryA.get("upload")],
             "backend_ready": readyA["backend_ready"], "rows_before": before, "rows_after": afterA}
        A["checks"] = {"ready_never_200": readyA["backend_ready"] == 503,
                       "edge_stayed_closed": A["edge_state"] == "closed" and A["forwarded"] == 0,
                       "client_got_503": A["baseline_status"] == 503 and
                       all(x == 503 for x in (tryA.get("register") or [])) and
                       (tryA.get("upload") or {}).get("status") == 503,
                       "no_rows_written": before == afterA}
        rep["abort_before_traffic"] = A
        fails += ["A_" + k for k, v in A["checks"].items() if not v]
        for c in (webA, edgeA):
            docker("stop", "-t", "30", c, check=False)
        sh(["docker", "network", "disconnect", "-f", net, edgeA], check=False)
        sh(["docker", "network", "disconnect", "-f", net, webA], check=False)

        # ---- B. failure after admission, with accepted work
        # a short graceful window so the drain cuts the accepted work (6 s per provider call)
        webB = start_web(f"{run}_webB", dict(base_env, GUNICORN_GRACEFUL_TIMEOUT="8"))
        edgeB = start_edge(f"{run}_edgeB")
        oB = pyin(a.candidate_ref, net, OBS, {"op": "wait_edge_open", "timeout": 300})
        up = pyin(a.candidate_ref, net, life.CLIENT, {"host": "edge", "step": "upload",
                  "email_a": f"owner-{run}@example.invalid", "email_b": f"other-{run}@example.invalid",
                  "pw": "l4c-" + secrets.token_hex(6), "fname": f"m1-l4c-{run}.txt",
                  "text": ("Synthetic abort document. " * 1500) + f"Marker {run}."})
        bnd = pyin(a.candidate_ref, net, OBS, {"op": "boundary", "sid": up.get("sid") or "-",
                                               "tok": up.get("tok_a"), "timeout": 120})
        t_fail = time.time()
        docker("exec", webB, "touch", "/run/prestop/pre_stop")
        wd = pyin(a.candidate_ref, net, OBS, {"op": "wait_withdrawn_and_probe", "timeout": 20})
        # keep traffic closed; stop writes: SIGTERM with the job still mid-flight
        docker("kill", "--signal", "TERM", webB)
        code = None
        for _ in range(450):
            st = inspect(webB)["State"]
            if not st["Running"]:
                code = st["ExitCode"]; break
            time.sleep(0.1)
        lines = (lambda p: (p.stdout + p.stderr).splitlines())(sh(["docker", "logs", webB], check=False))
        receipt = [l for l in lines if l.startswith("lifecycle drain_done")]
        calls_at_stop = json.loads(pyin_raw(a.candidate_ref, net, STUB_STATS)).get("calls")
        t_stop = time.time()
        dump1 = sh(["docker", "exec", pg, "pg_dump", "-U", "postgres", "--schema=public", "--data-only",
                    "--inserts", DB], check=False).stdout
        fp1 = fingerprint(data)
        job_rows = {"before_restart": sqlite_job(data, up.get("sid"))}
        # replacement instance on the same data, edge still withdrawn, nobody reopens
        webB2 = start_web(f"{run}_webB2", base_env)
        o5 = None
        for _ in range(120):
            o5 = pyin(a.candidate_ref, net, OBS, {"op": "edge_stats"})
            if o5["backend_ready"] == 200:
                break
            time.sleep(2)
        jobB = pyin(a.candidate_ref, net, OBS, {"op": "wait_job", "sid": up.get("sid") or "-",
                                                "tok": up.get("tok_a"), "timeout": 20})
        time.sleep(10)                                     # window in which a replay would call the provider
        stats_later = json.loads(pyin_raw(a.candidate_ref, net, STUB_STATS))
        calls_later = stats_later.get("calls")
        rep["provider_log"] = stats_later.get("log")
        rep["replacement_started_at"] = inspect(webB2)["State"].get("StartedAt")
        l2 = sh(["docker", "logs", webB2], check=False)
        rep["replacement_log_tail"] = [l[:200] for l in (l2.stdout + l2.stderr).splitlines()
                                       if any(k in l.lower() for k in ("reconcile", "llm", "resume", "job", "error", "warmup"))][-20:]
        docker("stop", "-t", "30", webB2, check=False)
        dump2 = sh(["docker", "exec", pg, "pg_dump", "-U", "postgres", "--schema=public", "--data-only",
                    "--inserts", DB], check=False).stdout
        fp2 = fingerprint(data)
        job_rows["after_restart"] = sqlite_job(data, up.get("sid"))
        import difflib
        rep["pg_dump_diff"] = [l[:160] for l in difflib.unified_diff(dump1.splitlines(), dump2.splitlines(), lineterm="", n=0)
                               if l[:1] in "+-" and not l.startswith(("+++", "---"))][:30]
        changed = sorted(k for k in set(fp1) | set(fp2) if fp1.get(k) != fp2.get(k))
        B = {"boundary": bnd, "failure_declared_at": t_fail, "withdrawal": wd, "exit_code": code,
             "receipt": receipt[-1] if receipt else None, "provider_calls_at_stop": calls_at_stop,
             "provider_calls_after_restart": calls_later, "job_after_restart": jobB.get("job"),
             "source_after_restart": jobB.get("source"), "job_store_rows": job_rows,
             "files_fingerprinted": len(fp1), "files_changed_by_restart": changed,
             "pg_dump_sha256": [hashlib.sha256(dump1.encode()).hexdigest(),
                                hashlib.sha256(dump2.encode()).hexdigest()],
             "edge_after_replacement": (o5 or {}).get("stats", {}).get("state"),
             "edge_probe_after_replacement": (o5 or {}).get("probe")}
        wb = wd.get("stats_before_probes") or {}
        B["checks"] = {
            "work_mid_flight_at_failure": bool(bnd.get("ok")),
            "withdrawn_before_sigterm": wd.get("withdrawn") and (wb.get("withdrawn_at") or 0) >= t_fail,
            "new_requests_refused": all(p["status"] == 503 for p in wd.get("probes", [])) and
            wb.get("forwarded") == (wd.get("stats_after_probes") or {}).get("forwarded"),
            "cut_recorded_in_receipt": bool(receipt) and "cut_recorded=1" in receipt[-1]
            and "all_accounted=True" in receipt[-1],
            "exit_0": code == 0,
            "job_not_replayed": B["job_store_rows"]["before_restart"] == B["job_store_rows"]["after_restart"]
            and not [x for x in (rep.get("provider_log") or []) if x.get("prompt_head") != "Hi"
                     and x.get("t", 0) > t_stop],
            "db_change_is_only_the_reconcile_disposition": all(
                l[1:].startswith(("\\restrict", "\\unrestrict")) or not l[1:].strip()
                or (l[1:].startswith("INSERT INTO public.documents VALUES") and str(up.get("sid")) in l)
                for l in rep.get("pg_dump_diff") or []),
            "job_interrupted_not_done": (jobB.get("job") or {}).get("status") == "interrupted",
            "edge_stays_withdrawn_after_replacement": B["edge_after_replacement"] == "withdrawn"
            and B["edge_probe_after_replacement"] == 503,
            "no_file_changed_by_restart": all("jobs.sqlite" in k or k.endswith(".sqlite-wal")
                                                    or k.endswith(".sqlite-shm") or "logs.sqlite" in k
                                                    for k in changed),
        }
        rep["abort_after_admission"] = B
        fails += ["B_" + k for k, v in B["checks"].items() if not v]
        rep["one_image"] = {inspect(c)["Image"] for c in containers} == {cand_id}
        if not rep["one_image"]:
            fails.append("image_mismatch")
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        fails.append("stopped")
    finally:
        for c in started:
            sh(["docker", "rm", "-f", c], check=False)
        sh(["docker", "network", "rm", net], check=False)
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True, default=list))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails}, indent=1))


def pyin_raw(image, net, code):
    p = sh(["docker", "run", "--rm", "--network", net, "--entrypoint", "python", image, "-I", "-c", code],
           check=False)
    return (p.stdout.strip().splitlines() or ["{}"])[-1]


def sqlite_job(data: Path, sid):
    import sqlite3
    p = data / "memory" / "jobs.sqlite"
    if not p.exists() or not sid:
        return None
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        r = con.execute("SELECT status, error_code FROM jobs WHERE job_id = ?", (sid,)).fetchone()
        con.close()
        return list(r) if r else None
    except Exception as e:
        return f"unreadable:{type(e).__name__}"


if __name__ == "__main__":
    main()
