#!/usr/bin/env python3
"""M1 step 4a: isolated upload-executor rehearsal (test evidence only).

Runs a locally built candidate image as the two production roles (web and the Guided
mind-map worker) beside a throwaway PostgreSQL on an internal Docker network with no
egress, no published ports and no registry. Then, through the app's own HTTP routes:

* registers two invented users (owner and other);
* uploads one synthetic text file as the owner;
* follows it to a persisted terminal status for both the job and the document;
* checks the other user and anonymous are refused on every route used;
* records which process ran the ingest: the queue mode is chosen explicitly and is the
  only one exercised; the executor is identified from the dispatcher's own log line in
  the process that ran it, and the Guided worker's log must not name the job.

Fake providers only: ``SKIP_MODEL_LOAD=1`` (fake embeddings), no provider keys, no
object storage configured, no network route out. This is NOT a claim about the
production queue mode, production topology, a release, or a rollback.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

DB = "m1_upload_test"
TERMINAL_SOURCE = {"ready", "index_ready", "error"}
TERMINAL_JOB = {"done", "error", "cancelled"}

CLIENT = r'''
import json, sys, time, urllib.request, urllib.error
BASE = "http://backend:8080"
cfg = json.loads(sys.stdin.read())
out = {"calls": []}

def call(method, path, token=None, body=None, files=None):
    headers = {}
    data = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        data = json.dumps(body).encode(); headers["Content-Type"] = "application/json"
    if files is not None:
        b = "----m1upload" + "x" * 8
        name, content = files
        data = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: text/plain\r\n\r\n").encode() + content.encode() + f"\r\n--{b}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={b}"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        code, text = e.code, e.read().decode()
    try:
        js = json.loads(text)
    except Exception:
        js = None
    out["calls"].append({"method": method, "path": path.replace(cfg.get("sid", "~"), "<sid>"),
                         "as": "owner" if token == cfg.get("tok_a") else ("other" if token else "anonymous"),
                         "status": code})
    return code, js

c, ja = call("POST", "/auth/register", body={"email": cfg["email_a"], "password": cfg["pw"]})
c2, jb = call("POST", "/auth/register", body={"email": cfg["email_b"], "password": cfg["pw"]})
cfg["tok_a"], tok_b = (ja or {}).get("token"), (jb or {}).get("token")
out["register"] = [c, c2]
out["anon_upload"] = call("POST", "/api/documents/upload", files=(cfg["fname"], cfg["text"]))[0]
c, js = call("POST", "/api/documents/upload", token=cfg["tok_a"], files=(cfg["fname"], cfg["text"]))
out["owner_upload"] = c
sid = (js or {}).get("document_id") or (js or {}).get("source_id") or (js or {}).get("id")
out["owner_upload_error"] = (js or {}).get("error") if c >= 400 else None
cfg["sid"] = sid or "~"
out["source_id"] = sid
if not sid:
    print(json.dumps(out)); sys.exit(0)
trace, deadline = [], time.time() + cfg["timeout"]
st = None
while sid and time.time() < deadline:
    c, st = call("GET", f"/sources/{sid}/status", token=cfg["tok_a"])
    s = (st or {}).get("status")
    if not trace or trace[-1] != s:
        trace.append(s)
    if s in cfg["terminal_source"]:
        break
    time.sleep(1)
out["source_trace"] = trace
out["source_final"] = st
job = None
while sid and time.time() < deadline + 30:
    c, job = call("GET", f"/api/jobs/{sid}", token=cfg["tok_a"])
    if ((job or {}).get("status") or "") in cfg["terminal_job"]:
        break
    time.sleep(1)
out["job_final"] = {k: (job or {}).get(k) for k in ("status", "job_type", "current_node", "progress", "error")}
c, doc = call("GET", f"/api/documents/{sid}", token=cfg["tok_a"])
out["owner_document"] = {"status": c, "doc_status": (doc or {}).get("status")}
c, lst = call("GET", "/api/documents", token=cfg["tok_a"])
ids = [d.get("document_id") for d in ((lst or {}).get("documents") or (lst if isinstance(lst, list) else []))]
out["owner_list_has_doc"] = sid in ids
refused = {}
for path in (f"/sources/{sid}/status", f"/api/jobs/{sid}", f"/api/documents/{sid}"):
    refused[path.replace(sid, "<sid>")] = {"other": call("GET", path, token=tok_b)[0],
                                          "anonymous": call("GET", path)[0]}
c, lst_b = call("GET", "/api/documents", token=tok_b)
ids_b = [d.get("document_id") for d in ((lst_b or {}).get("documents") or (lst_b if isinstance(lst_b, list) else []))]
refused["/api/documents (list)"] = {"other_sees_doc": sid in ids_b, "anonymous": call("GET", "/api/documents")[0]}
out["refusals"] = refused
print(json.dumps(out))
'''


def sh(args, check=True, **kw):
    p = subprocess.run(args, capture_output=True, text=True, **kw)
    if check and p.returncode != 0:
        raise RuntimeError(f"{args[:4]} failed: {p.stderr.strip()[-500:]}")
    return p


def docker(*args, check=True, **kw) -> str:
    return sh(["docker", *args], check=check, **kw).stdout.strip()


def inspect(cid: str) -> dict:
    return json.loads(docker("inspect", cid))[0]


def env_args(env: dict) -> list:
    out = []
    for k, v in sorted(env.items()):
        out += ["-e", f"{k}={v}"]
    return out


def role_env(role: str, queue_mode: str, app_sha: str) -> dict:
    """docker-compose.prod.yml fixed values for the role, plus the rehearsal's own choices."""
    env = {"SKIP_DOTENV": "1", "LANG": "C.UTF-8", "DATA_DIR": "/app",
           "LOG_DB_PATH": "/app/memory/logs.sqlite", "PROCESS_ROLE": role,
           "DATABASE_URL": f"postgresql://postgres@db:5432/{DB}",
           "AUTH_SECRET": "m1-upload-rehearsal-throwaway-" + secrets.token_hex(8),
           "AUTH_PROTECT_APP_APIS": "true", "HITL_ENABLED": "off",
           "QUEUE_ENABLED": "true" if queue_mode == "rq-no-consumer" else "false",
           "SKIP_MODEL_LOAD": "1", "APP_BUILD_SHA": app_sha}
    if queue_mode == "rq-no-consumer":
        env["REDIS_URL"] = "redis://redis:6379/0"  # nothing answers: no Redis on the network
    if role == "web":
        env.update({"PORT": "8080", "WEB_CONCURRENCY": "1", "GUNICORN_THREADS": "4",
                    "GUNICORN_TIMEOUT": "120", "JOBS_DB_PATH": "/app/memory/jobs.sqlite",
                    "CONVERSATIONS_DB_PATH": "/app/memory/conversations.sqlite",
                    "USERS_DB_PATH": "/app/memory/users.sqlite"})
    else:
        env.update({"GUIDED_JOB_STORE_BACKEND": "postgres", "GUIDED_WORKER_POLL_SECONDS": "1"})
    return env


def wait_healthy(cid: str, timeout: int) -> str:
    end = time.time() + timeout
    while time.time() < end:
        st = inspect(cid)["State"]
        h = (st.get("Health") or {}).get("Status")
        if not st.get("Running"):
            return "exited"
        if h == "healthy":
            return h
        time.sleep(2)
    return "timeout"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--candidate-ref", required=True)
    ap.add_argument("--postgres-ref", required=True)
    ap.add_argument("--app-commit", required=True)
    ap.add_argument("--queue-mode", choices=["thread", "rq-no-consumer"], required=True,
                    help="thread: the rehearsal's chosen executor. rq-no-consumer: negative control, "
                         "queue on with no Redis or consumer; the verdict must be fail")
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=240)
    a = ap.parse_args()

    work = Path(a.workdir).resolve()
    work.mkdir(parents=False)
    run = "m1up" + secrets.token_hex(4)
    net = f"{run}_app"
    cand_id = docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    label = docker("image", "inspect", a.candidate_ref, "--format",
                   '{{index .Config.Labels "org.opencontainers.image.revision"}}')
    pg_id = docker("image", "inspect", a.postgres_ref, "--format", "{{.Id}}")
    report: dict = {
        "record": "M1 step 4a upload-executor rehearsal (test evidence only)",
        "not_a_claim_about": ["production queue mode", "production topology", "release", "rollback"],
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_commit": a.app_commit, "candidate_ref": a.candidate_ref, "candidate_image_id": cand_id,
        "candidate_revision_label": label, "postgres_image_id": pg_id,
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "queue_mode": ({"chosen": "thread", "QUEUE_ENABLED": "false", "REDIS_URL": "unset",
                        "rq_consumer": "none (not started; nothing on the network provides Redis)",
                        "intended_ingest_executor": "web process daemon thread (rehearsal choice)"}
                       if a.queue_mode == "thread" else
                       {"chosen": "rq-no-consumer (negative control)", "QUEUE_ENABLED": "true",
                        "REDIS_URL": "redis://redis:6379/0 (no such host on the network)",
                        "rq_consumer": "none", "intended_ingest_executor": "RQ consumer (absent)",
                        "expected_verdict": "fail"}),
        "providers": {"SKIP_MODEL_LOAD": "1", "provider_keys": "none", "object_storage": "not configured",
                      "egress": "internal network, no route out"},
    }
    data = work / "data"
    for d in ("index", "memory", "input_docs"):
        (data / d).mkdir(parents=True)
    vols = []
    for d in ("index", "memory", "input_docs"):
        vols += ["-v", f"{data / d}:/app/{d}"]
    started = []
    verdict_fail: list = []
    try:
        if label != a.app_commit:
            verdict_fail.append("candidate_revision_label_mismatch")
        docker("network", "create", "--internal", "--label", f"m1run={run}", net)
        report["network"] = {k: v for k, v in json.loads(docker("network", "inspect", net))[0].items()
                             if k in ("Internal", "Driver")}
        pg = docker("run", "-d", "--name", f"{run}_db", "--network", net, "--network-alias", "db",
                    "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
                    "-e", f"POSTGRES_DB={DB}", a.postgres_ref)
        started.append(pg)
        for _ in range(60):
            if sh(["docker", "exec", pg, "pg_isready", "-U", "postgres", "-d", DB], check=False).returncode == 0:
                break
            time.sleep(1)
        mig = sh(["docker", "run", "--rm", "--network", net, "-e", "SKIP_DOTENV=1",
                  "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{DB}",
                  "--entrypoint", "python", a.candidate_ref, "-m", "alembic", "upgrade", "head"], check=False)
        report["migration_exit"] = mig.returncode
        if mig.returncode != 0:
            report["migration_tail"] = mig.stderr.strip()[-600:]
            raise RuntimeError("migration failed")

        web_env = role_env("web", a.queue_mode, a.app_commit)
        web = docker("run", "-d", "--name", f"{run}_backend", "--network", net, "--network-alias", "backend",
                     *vols, *env_args(web_env),
                     "--health-cmd", "curl -fsS http://localhost:8080/health || exit 1",
                     "--health-interval", "3s", "--health-retries", "60", "--health-start-period", "60s",
                     a.candidate_ref)
        started.append(web)
        report["web_health"] = wait_healthy(web, 300)
        wk_env = role_env("mindmap-worker", a.queue_mode, a.app_commit)
        wk = docker("run", "-d", "--name", f"{run}_mindmap_worker", "--network", net, *vols,
                    *env_args(wk_env), a.candidate_ref, "python", "-m", "app.jobs.guided_worker")
        started.append(wk)
        time.sleep(5)
        roles = {}
        for name, cid in (("backend", web), ("mindmap-worker", wk)):
            i = inspect(cid)
            roles[name] = {"image_id": i["Image"], "path": i["Path"], "args": i["Args"],
                           "running": i["State"]["Running"],
                           "published_ports": sorted(k for k, v in (i["HostConfig"].get("PortBindings") or {}).items() if v),
                           "networks": sorted(i["NetworkSettings"]["Networks"])}
            if i["Image"] != cand_id:
                verdict_fail.append(f"{name}_image_mismatch")
            if not i["State"]["Running"]:
                verdict_fail.append(f"{name}_not_running")
        report["roles"] = roles
        report["role_env_keys"] = {"backend": sorted(web_env), "mindmap-worker": sorted(wk_env)}
        if report["web_health"] != "healthy":
            verdict_fail.append("web_not_healthy")
            raise RuntimeError("web not healthy")

        cfg = {"email_a": f"owner-{run}@example.invalid", "email_b": f"other-{run}@example.invalid",
               "pw": "rehearsal-" + secrets.token_hex(6), "fname": f"m1-upload-{run}.txt",
               "text": ("Synthetic rehearsal document. " * 40) + f"Marker {run}.",
               "timeout": a.timeout, "terminal_source": sorted(TERMINAL_SOURCE),
               "terminal_job": sorted(TERMINAL_JOB)}
        cl = sh(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python",
                 a.candidate_ref, "-I", "-c", CLIENT], input=json.dumps(cfg), check=False)
        if cl.returncode != 0:
            report["client_error"] = cl.stderr.strip()[-600:]
            raise RuntimeError("client failed")
        res = json.loads(cl.stdout.strip().splitlines()[-1])
        sid = res.get("source_id")
        report["upload"] = {k: v for k, v in res.items() if k != "calls"}
        report["http_calls"] = res["calls"]
        if not sid:
            verdict_fail.append("upload_not_accepted")
            if a.queue_mode == "rq-no-consumer":
                wl = sh(["docker", "logs", web], check=False)
                report["executor"] = {"rq_or_fail_closed_lines_in_web": [
                    l for l in (wl.stdout + wl.stderr).splitlines()
                    if l.startswith("queue enqueue_")]}
            raise RuntimeError("upload not accepted; no job to follow")

        web_log = sh(["docker", "logs", web], check=False)
        wk_log = sh(["docker", "logs", wk], check=False)
        wl = (web_log.stdout + web_log.stderr).splitlines()
        kl = (wk_log.stdout + wk_log.stderr).splitlines()
        disp = [l for l in wl if l.startswith("queue ") and sid and sid in l]
        report["executor"] = {
            "dispatcher_lines_in_web": disp,
            "web_log_names_job": any(sid in l for l in wl) if sid else False,
            "worker_log_names_job": any(sid in l for l in kl) if sid else False,
            "rq_lines_in_web": [l for l in wl if l.startswith("queue enqueue_rq")],
        }
        # verdict
        want_line = f"queue enqueue_thread queue=ingest mode=disabled job_id={sid}"
        checks = {
            "register_201": res["register"] == [201, 201],
            "anonymous_upload_401": res["anon_upload"] == 401,
            "owner_upload_accepted": res["owner_upload"] in (200, 201, 202),
            "source_terminal_ready": (res.get("source_final") or {}).get("status") in ("ready", "index_ready"),
            "job_terminal_done": (res.get("job_final") or {}).get("status") == "done",
            "owner_reads_document": res["owner_document"]["status"] == 200 and res["owner_list_has_doc"],
            "other_refused": all(v.get("other") in (403, 404) for k, v in res["refusals"].items() if "list" not in k)
                             and res["refusals"]["/api/documents (list)"]["other_sees_doc"] is False,
            "anonymous_refused": all(v.get("anonymous") == 401 for v in res["refusals"].values()),
            "dispatched_to_web_thread": want_line in disp,
            "no_rq_dispatch": not report["executor"]["rq_lines_in_web"],
            "guided_worker_did_not_run_it": not report["executor"]["worker_log_names_job"],
            "worker_still_running": inspect(wk)["State"]["Running"],
        }
        report["checks"] = checks
        verdict_fail += [k for k, v in checks.items() if not v]
    except Exception as exc:  # recorded, never retried around
        report["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        if "stopped" not in verdict_fail:
            verdict_fail.append("stopped")
    finally:
        for cid in started:
            sh(["docker", "rm", "-f", cid], check=False)
        sh(["docker", "network", "rm", net], check=False)
        report["containers_left"] = docker("ps", "-aq", "--filter", f"name={run}_", check=False).split()
        report["network_left"] = bool(docker("network", "ls", "-q", "--filter", f"name={net}", check=False))
    report["verdict"] = "pass" if not verdict_fail else "fail"
    report["failures"] = verdict_fail
    report["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    Path(a.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(report["verdict"], verdict_fail)


if __name__ == "__main__":
    main()
