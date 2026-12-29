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

Queue modes: ``thread`` (QUEUE_ENABLED=false, the web process runs ingest on a daemon
thread); ``rq`` (QUEUE_ENABLED=true, a real ``redis-server`` already on the test machine,
started for this run only, bound to the internal network's host address, no persistence,
plus a third container from the same image running the RQ consumer
``python -m app.jobs.worker``); ``rq-no-consumer`` (negative control, Redis unreachable:
queue on, nothing answers the Redis address; the run's verdict is fail by design and
``control_expected_refusal_observed`` records whether the expected 503, one fail-closed
event and no web-thread fallback were all seen). It is not a control for a reachable queue
with a stalled or missing consumer.

Fake providers only: ``SKIP_MODEL_LOAD=1`` (fake embeddings), no provider keys, no
object storage configured, no network route out. This is NOT a claim about the
production queue mode, production topology, a release, or a rollback.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import shutil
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
out["tokens_distinct"] = bool(cfg["tok_a"] and tok_b and cfg["tok_a"] != tok_b)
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
st_http = None
while sid and time.time() < deadline:
    c, st = call("GET", f"/sources/{sid}/status", token=cfg["tok_a"])
    st_http = c
    s = (st or {}).get("status")
    if not trace or trace[-1] != s:
        trace.append(s)
    if s in cfg["terminal_source"]:
        break
    time.sleep(1)
out["source_trace"] = trace
out["source_final"] = st
out["owner_status_http"] = st_http
job, job_http = None, None
while sid and time.time() < deadline + 30:
    c, job = call("GET", f"/api/jobs/{sid}", token=cfg["tok_a"])
    job_http = c
    if ((job or {}).get("status") or "") in cfg["terminal_job"]:
        break
    time.sleep(1)
out["job_final"] = {k: (job or {}).get(k) for k in ("status", "job_type", "current_node", "progress", "error")}
out["owner_job_http"] = job_http

def list_view(code, body):
    docs = body.get("documents") if isinstance(body, dict) else body
    ok = isinstance(docs, list) and all(
        isinstance(d, dict) and isinstance(d.get("document_id"), str) and d["document_id"]
        for d in docs)
    return {"status": code, "well_formed": ok,
            "ids": [d.get("document_id") for d in docs] if ok else None}
c, doc = call("GET", f"/api/documents/{sid}", token=cfg["tok_a"])
out["owner_document"] = {"status": c, "doc_status": (doc or {}).get("status")}
c, lst = call("GET", "/api/documents", token=cfg["tok_a"])
lv = list_view(c, lst)
out["owner_list"] = {"status": lv["status"], "well_formed": lv["well_formed"],
                     "has_doc": bool(lv["ids"]) and sid in lv["ids"]}
refused = {}
for path in (f"/sources/{sid}/status", f"/api/jobs/{sid}", f"/api/documents/{sid}"):
    refused[path.replace(sid, "<sid>")] = {"other": call("GET", path, token=tok_b)[0],
                                          "anonymous": call("GET", path)[0]}
c, lst_b = call("GET", "/api/documents", token=tok_b)
lvb = list_view(c, lst_b)
refused["/api/documents (list)"] = {
    "other_status": lvb["status"], "other_well_formed": lvb["well_formed"],
    "other_sees_doc": (sid in lvb["ids"]) if lvb["ids"] is not None else None,
    "anonymous": call("GET", "/api/documents")[0]}
out["refusals"] = refused
# Same-owner retrieval probe on the synthetic source (fake providers): does a query scoped
# to this one source come back with any context from it? Records shape and counts only.
stem = (out["source_final"] or {}).get("video_stem")
probe = {"source_stem_known": bool(stem)}
if stem and (out["source_final"] or {}).get("status") == "ready":
    c, qj = call("POST", "/query", token=cfg["tok_a"],
                 body={"q": cfg["marker"], "sources": [stem], "use_memory_tree": True})
    probe["post_status"] = c
    qid = (qj or {}).get("job_id")
    qs, end = None, time.time() + 90
    while qid and time.time() < end:
        c, qs = call("GET", f"/query-status/{qid}", token=cfg["tok_a"])
        if ((qs or {}).get("status") or "") in ("done", "error", "failed", "cancelled", "paused"):
            break
        time.sleep(1)
    qs = qs or {}
    res = qs.get("result") if isinstance(qs.get("result"), dict) else {}
    blob = json.dumps(res, ensure_ascii=False)
    probe.update({
        "final_status": qs.get("status"), "error": qs.get("error"),
        "result_keys": sorted(res),
        "list_lengths": {k: len(v) for k, v in res.items() if isinstance(v, list)},
        "payload_keys": sorted(res["payload"]) if isinstance(res.get("payload"), dict) else None,
        "payload_list_lengths": ({k: len(v) for k, v in res["payload"].items() if isinstance(v, list)}
                                 if isinstance(res.get("payload"), dict) else None),
        "payload_answer_chars": (len(str(res["payload"].get("answer") or ""))
                                 if isinstance(res.get("payload"), dict) else None),
        "marker_in_result": cfg["marker"] in blob,
        "stem_in_result": stem in blob,
    })
out["retrieval_probe"] = probe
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


PER_DOC_ROUTES = ("/sources/<sid>/status", "/api/jobs/<sid>", "/api/documents/<sid>")
LIST_ROUTE = "/api/documents (list)"
SOURCE_PRETERMINAL = ("uploading", "queued", "processing")
JOB_PRETERMINAL = ("pending", "queued")


def upload_checks(res: dict) -> dict:
    """Upload-and-status verdict from the client's raw observations (pure; unit-tested).

    Every owner read must be HTTP 200; the other user's list must be HTTP 200, well formed
    and lack the source, so an error or malformed list can never pass as isolation."""
    refusals = res.get("refusals") or {}
    lst = refusals.get(LIST_ROUTE) or {}
    per_route = {k: refusals.get(k) or {} for k in PER_DOC_ROUTES}
    owner_list = res.get("owner_list") or {}
    return {
        "register_201": res.get("register") == [201, 201],
        "distinct_auth_contexts": res.get("tokens_distinct") is True,
        "anonymous_upload_401": res.get("anon_upload") == 401,
        "owner_upload_accepted": res.get("owner_upload") in (200, 201, 202),
        "owner_status_read_200": res.get("owner_status_http") == 200,
        "source_terminal_ready": (res.get("source_final") or {}).get("status") in ("ready", "index_ready"),
        "owner_job_read_200": res.get("owner_job_http") == 200,
        "job_terminal_done": (res.get("job_final") or {}).get("status") == "done",
        "owner_reads_document": (res.get("owner_document") or {}).get("status") == 200,
        "owner_list_200_well_formed_with_doc": owner_list.get("status") == 200
        and owner_list.get("well_formed") is True and owner_list.get("has_doc") is True,
        "refusal_route_set_exact": set(refusals) == set(PER_DOC_ROUTES) | {LIST_ROUTE},
        "other_refused_per_route": all(v.get("other") in (403, 404) for v in per_route.values()),
        "other_list_200_well_formed_without_doc": lst.get("other_status") == 200
        and lst.get("other_well_formed") is True and lst.get("other_sees_doc") is False,
        "anonymous_refused": all((refusals.get(k) or {}).get("anonymous") == 401
                                 for k in PER_DOC_ROUTES + (LIST_ROUTE,)),
    }


def control_checks(res: dict, web_lines: list) -> dict:
    """Redis-unreachable control (pure; unit-tested): the expected outcome is observed only
    when the owner upload got 503, the web log has exactly one fail-closed ingest event and
    no thread dispatch or thread fallback happened."""
    fail_closed = [l for l in web_lines if l.startswith("queue enqueue_failed_fail_closed queue=ingest")]
    return {
        "owner_upload_503": res.get("owner_upload") == 503,
        "no_source_id_returned": not res.get("source_id"),
        "one_fail_closed_ingest_event": len(fail_closed) == 1,
        "no_thread_dispatch": not any(l.startswith("queue enqueue_thread") for l in web_lines),
        "no_thread_fallback": not any(l.startswith("queue enqueue_failed_fallback_thread") for l in web_lines),
        "no_rq_success": not any(l.startswith("queue enqueue_rq") for l in web_lines),
    }


def stalled_checks(res: dict, web_lines: list, queue_length: str, queue_ids: list, sid) -> dict:
    """Reachable-Redis, no-consumer control (pure; unit-tested): the upload is accepted and
    enqueued to RQ, but nothing runs it: owner reads succeed and show explicit pre-terminal
    source and job states for the whole window, the same job (ingest job id == source id) is
    the one entry waiting in the ingest queue, and the web thread never ran it."""
    src = res.get("source_final") or {}
    job = res.get("job_final") or {}
    trace = res.get("source_trace") or []
    return {
        "owner_upload_accepted": res.get("owner_upload") in (200, 201, 202) and bool(sid),
        "enqueued_to_rq": bool(sid) and f"queue enqueue_rq queue=ingest job_id={sid}" in web_lines,
        "no_thread_dispatch": not any(l.startswith("queue enqueue_thread") for l in web_lines),
        "no_thread_fallback": not any(l.startswith("queue enqueue_failed_fallback_thread") for l in web_lines),
        "owner_status_read_200": res.get("owner_status_http") == 200,
        "owner_job_read_200": res.get("owner_job_http") == 200,
        "source_preterminal_throughout": src.get("status") in SOURCE_PRETERMINAL
        and bool(trace) and all(t in SOURCE_PRETERMINAL for t in trace),
        "job_preterminal": job.get("status") in JOB_PRETERMINAL and not job.get("error"),
        "same_job_waiting_in_queue": bool(sid) and queue_length == "1" and list(queue_ids) == [sid],
    }


def role_env(role: str, queue_mode: str, app_sha: str, redis_url: str = "") -> dict:
    """docker-compose.prod.yml fixed values for the role, plus the rehearsal's own choices."""
    env = {"SKIP_DOTENV": "1", "LANG": "C.UTF-8", "DATA_DIR": "/app",
           "LOG_DB_PATH": "/app/memory/logs.sqlite", "PROCESS_ROLE": role,
           "DATABASE_URL": f"postgresql://postgres@db:5432/{DB}",
           "AUTH_SECRET": "m1-upload-rehearsal-throwaway-" + secrets.token_hex(8),
           "AUTH_PROTECT_APP_APIS": "true", "HITL_ENABLED": "off",
           "QUEUE_ENABLED": "false" if queue_mode == "thread" else "true",
           "SKIP_MODEL_LOAD": "1", "APP_BUILD_SHA": app_sha}
    if queue_mode == "rq-no-consumer":
        env["REDIS_URL"] = "redis://redis:6379/0"  # nothing answers: no Redis on the network
    elif queue_mode in ("rq", "rq-stalled"):
        env["REDIS_URL"] = redis_url
    if role in ("web", "rq-worker"):
        env.update({"PORT": "8080", "WEB_CONCURRENCY": "1", "GUNICORN_THREADS": "4",
                    "GUNICORN_TIMEOUT": "120", "JOBS_DB_PATH": "/app/memory/jobs.sqlite",
                    "CONVERSATIONS_DB_PATH": "/app/memory/conversations.sqlite",
                    "USERS_DB_PATH": "/app/memory/users.sqlite"})
    if role == "rq-worker":
        for k in ("PORT", "WEB_CONCURRENCY", "GUNICORN_THREADS", "GUNICORN_TIMEOUT"):
            env.pop(k)
        env.update({"WORKER_CONCURRENCY": "1", "RQ_JOB_TIMEOUT_SEC": "600"})
    if role == "mindmap-worker":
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
    ap.add_argument("--queue-mode", choices=["thread", "rq", "rq-no-consumer", "rq-stalled"], required=True,
                    help="thread: web daemon thread. rq: real local redis-server plus one RQ consumer "
                         "container. rq-no-consumer: negative control, queue on with no Redis or "
                         "consumer; the verdict must be fail")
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
                       {"chosen": "rq", "QUEUE_ENABLED": "true",
                        "REDIS_URL": "set to the run's local redis-server on the internal network",
                        "rq_consumer": "one container, python -m app.jobs.worker, same image",
                        "intended_ingest_executor": "RQ consumer (rehearsal choice)"}
                       if a.queue_mode == "rq" else
                       {"chosen": "rq-stalled (negative control: Redis reachable, no consumer)",
                        "QUEUE_ENABLED": "true",
                        "REDIS_URL": "set to the run's local redis-server on the internal network",
                        "rq_consumer": "none", "intended_ingest_executor": "RQ consumer (absent)",
                        "expected_verdict": "fail"}
                       if a.queue_mode == "rq-stalled" else
                       {"chosen": "rq-no-consumer (negative control: Redis unreachable)", "QUEUE_ENABLED": "true",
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
    redis_pid = None
    redis_url = ""
    rq = None
    try:
        if label != a.app_commit:
            verdict_fail.append("candidate_revision_label_mismatch")
        docker("network", "create", "--internal", "--label", f"m1run={run}", net)
        net_info = json.loads(docker("network", "inspect", net))[0]
        report["network"] = {k: v for k, v in net_info.items() if k in ("Internal", "Driver")}
        if a.queue_mode in ("rq", "rq-stalled"):
            gw = net_info["IPAM"]["Config"][0]["Gateway"]
            port = 6400 + secrets.randbelow(500)
            binp = shutil.which("redis-server")
            if not binp:
                raise RuntimeError("no local redis-server: rq mode not run")
            pidf = work / "redis.pid"
            sh([binp, "--bind", gw, "--port", str(port), "--save", "", "--appendonly", "no",
                "--protected-mode", "no", "--daemonize", "yes", "--pidfile", str(pidf),
                "--logfile", str(work / "redis.log"), "--dir", str(work)])
            for _ in range(20):
                if pidf.exists():
                    break
                time.sleep(0.25)
            redis_pid = int(pidf.read_text().strip())
            redis_url = f"redis://{gw}:{port}/0"
            report["redis"] = {
                "server": sh([binp, "--version"]).stdout.strip(),
                "binary_sha256": hashlib.sha256(Path(binp).read_bytes()).hexdigest(),
                "bound_to": "the internal network's host address only", "persistence": "off",
                "source": "redis-server already installed on the test machine (no download)"}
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

        web_env = role_env("web", a.queue_mode, a.app_commit, redis_url)
        web = docker("run", "-d", "--name", f"{run}_backend", "--network", net, "--network-alias", "backend",
                     *vols, *env_args(web_env),
                     "--health-cmd", "curl -fsS http://localhost:8080/health || exit 1",
                     "--health-interval", "3s", "--health-retries", "60", "--health-start-period", "60s",
                     a.candidate_ref)
        started.append(web)
        report["web_health"] = wait_healthy(web, 300)
        wk_env = role_env("mindmap-worker", a.queue_mode, a.app_commit, redis_url)
        wk = docker("run", "-d", "--name", f"{run}_mindmap_worker", "--network", net, *vols,
                    *env_args(wk_env), a.candidate_ref, "python", "-m", "app.jobs.guided_worker")
        started.append(wk)
        if a.queue_mode == "rq":
            rq_env = role_env("rq-worker", a.queue_mode, a.app_commit, redis_url)
            rq = docker("run", "-d", "--name", f"{run}_rq_worker", "--network", net, *vols,
                        *env_args(rq_env), a.candidate_ref, "python", "-m", "app.jobs.worker")
            started.append(rq)
        time.sleep(5)

        def guided_sample() -> dict:
            """Separate Guided readiness read: heartbeat rows and Guided job count in the test DB."""
            q = ("SELECT worker_id || '|' || extract(epoch from heartbeat_at) "
                 "FROM guided_mindmap_worker_heartbeats "
                 "ORDER BY worker_id")
            rows = sh(["docker", "exec", pg, "psql", "-U", "postgres", "-d", DB, "-At", "-c", q],
                      check=False).stdout.splitlines()
            jobs = sh(["docker", "exec", pg, "psql", "-U", "postgres", "-d", DB, "-At", "-c",
                       "SELECT count(*) FROM guided_mindmap_jobs"], check=False).stdout.strip()
            return {"rows": [(w, float(t)) for w, t in (r.split("|", 1) for r in rows if "|" in r)],
                    "guided_jobs": jobs}

        g_first = guided_sample()
        roles = {}
        for name, cid in (("backend", web), ("mindmap-worker", wk)) + ((("rq-worker", rq),) if rq else ()):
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
        if rq:
            report["role_env_keys"]["rq-worker"] = sorted(rq_env)
        if report["web_health"] != "healthy":
            verdict_fail.append("web_not_healthy")
            raise RuntimeError("web not healthy")

        cfg = {"email_a": f"owner-{run}@example.invalid", "email_b": f"other-{run}@example.invalid",
               "pw": "rehearsal-" + secrets.token_hex(6), "fname": f"m1-upload-{run}.txt",
               "text": ("Synthetic rehearsal document. " * 40) + f"Marker {run}.",
               "marker": f"Marker {run}",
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
        if a.queue_mode == "rq-no-consumer":
            wl = sh(["docker", "logs", web], check=False)
            qlines = [l for l in (wl.stdout + wl.stderr).splitlines() if l.startswith("queue ")]
            report["executor"] = {"queue_lines_in_web": qlines}
            cc = control_checks(res, qlines)
            report["control_checks"] = cc
            report["control_expected_refusal_observed"] = all(cc.values())
            # The run's verdict stays fail by design (no upload); the control's own result
            # is control_expected_refusal_observed, reported separately.
            verdict_fail.append("upload_not_accepted")
            raise RuntimeError("control: upload not accepted, as designed")
        if a.queue_mode == "rq-stalled":
            wl = sh(["docker", "logs", web], check=False)
            qlines = [l for l in (wl.stdout + wl.stderr).splitlines() if l.startswith("queue ")]
            host, port = redis_url.split("//")[1].split("/")[0].split(":")
            qlen = sh([shutil.which("redis-cli"), "-h", host, "-p", port, "LLEN", "rq:queue:ingest"],
                      check=False).stdout.strip()
            qids = sh([shutil.which("redis-cli"), "-h", host, "-p", port, "LRANGE", "rq:queue:ingest",
                       "0", "-1"], check=False).stdout.split()
            report["executor"] = {"queue_lines_in_web": qlines, "redis_ingest_queue_length": qlen,
                                  "redis_ingest_queue_is_this_job": qids == [sid]}
            sc = stalled_checks(res, qlines, qlen, qids, sid)
            report["control_checks"] = sc
            report["control_expected_stall_observed"] = all(sc.values())
            verdict_fail.append("upload_not_completed")
            raise RuntimeError("control: no consumer, upload not completed, as designed")
        if not sid:
            verdict_fail.append("upload_not_accepted")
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
            "thread_lines_in_web": [l for l in wl if l.startswith("queue enqueue_thread")],
        }
        if rq:
            rq_log = sh(["docker", "logs", rq], check=False)
            rl = (rq_log.stdout + rq_log.stderr).splitlines()
            rcli = shutil.which("redis-cli")
            host, port = redis_url.split("//")[1].split("/")[0].split(":")

            def rcall(*cmd):
                return sh([rcli, "-h", host, "-p", port, *cmd], check=False).stdout.strip()
            report["executor"].update({
                "rq_worker_log_names_job": any(sid in l for l in rl),
                "rq_worker_start_line": [l.replace(redis_url, "<run-local redis>") for l in rl
                                         if l.startswith("[rq-worker] starting")][:1],
                "redis_ingest_queue_length": rcall("LLEN", "rq:queue:ingest"),
                "redis_finished_has_job": rcall("ZSCORE", "rq:finished:ingest", sid) != "",
                "redis_failed_has_job": rcall("ZSCORE", "rq:failed:ingest", sid) != "",
            })
        # verdict
        want_line = (f"queue enqueue_rq queue=ingest job_id={sid}" if a.queue_mode == "rq"
                     else f"queue enqueue_thread queue=ingest mode=disabled job_id={sid}")
        checks = {
            **upload_checks(res),
            "dispatched_as_chosen": want_line in disp,
            "guided_worker_did_not_run_it": not report["executor"]["worker_log_names_job"],
            "worker_still_running": inspect(wk)["State"]["Running"],
        }
        if a.queue_mode == "rq":
            ex = report["executor"]
            checks.update({
                "web_thread_did_not_run_it": not any(sid in l for l in ex["thread_lines_in_web"]),
                "rq_consumer_log_names_job": ex["rq_worker_log_names_job"],
                "ingest_queue_drained": ex["redis_ingest_queue_length"] == "0",
                "rq_finished_registry_has_job": ex["redis_finished_has_job"],
                "rq_failed_registry_lacks_job": not ex["redis_failed_has_job"],
            })
        else:
            checks["no_rq_dispatch"] = not report["executor"]["rq_lines_in_web"]
        report["checks"] = checks
        verdict_fail += [k for k, v in checks.items() if not v]

        # Index evidence, read-only and recorded, not part of the verdict: what the ingest
        # left in the mounted index root, what Postgres holds for the document's chunks, what
        # the executor logged about the vector store, and the same-owner retrieval probe.
        def inventory(d: Path) -> list:
            return sorted([str(f.relative_to(d)), f.stat().st_size] for f in d.rglob("*") if f.is_file())
        exec_log = (sh(["docker", "logs", rq], check=False) if rq else web_log)
        el = (exec_log.stdout + exec_log.stderr).splitlines()
        q = ("SELECT count(*) || '|' || count(embedding_id) || '|' || "
             "coalesce(string_agg(DISTINCT embedding_model, ','), '') "
             f"FROM document_chunks WHERE document_id = '{sid}'")
        chunks = sh(["docker", "exec", pg, "psql", "-U", "postgres", "-d", DB, "-At", "-c", q],
                    check=False).stdout.strip().split("|")
        report["index_evidence"] = {
            "index_root_in_container": "/app/index (bind-mounted from the run's data dir)",
            "index_root_files": inventory(data / "index"),
            "memory_dir_files": inventory(data / "memory"),
            "document_chunks": {"rows": chunks[0] if chunks else None,
                                "with_embedding_id": chunks[1] if len(chunks) > 1 else None,
                                "embedding_models": chunks[2] if len(chunks) > 2 else None},
            "executor_vector_store_lines": [l for l in el if "[vector_store]" in l][:10],
            "retrieval_probe": res.get("retrieval_probe"),
        }

        # Guided readiness, kept apart from the upload checks: one worker row, its id from
        # the Guided worker, heartbeat later than the first sample, and no Guided job created.
        g_last = guided_sample()
        f_rows, l_rows = g_first["rows"], g_last["rows"]
        report["guided_readiness"] = {
            "first_sample": [[w.split(":")[0], t] for w, t in f_rows],
            "last_sample": [[w.split(":")[0], t] for w, t in l_rows],
            "guided_jobs": g_last["guided_jobs"],
        }
        guided_checks = {
            "one_worker_row": len(l_rows) == 1 and len(f_rows) == 1,
            "worker_id_is_mindmap_worker": bool(l_rows) and l_rows[0][0].startswith("mindmap-worker:"),
            "same_worker": bool(f_rows and l_rows) and f_rows[0][0] == l_rows[0][0],
            "heartbeat_advanced": bool(f_rows and l_rows) and l_rows[0][1] > f_rows[0][1],
            "no_guided_job_created": g_last["guided_jobs"] == "0",
        }
        report["guided_checks"] = guided_checks
        verdict_fail += [f"guided_{k}" for k, v in guided_checks.items() if not v]
    except Exception as exc:  # recorded, never retried around
        report["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        if "stopped" not in verdict_fail:
            verdict_fail.append("stopped")
    finally:
        for cid in started:
            sh(["docker", "rm", "-f", cid], check=False)
        sh(["docker", "network", "rm", net], check=False)
        if redis_pid:
            sh(["kill", str(redis_pid)], check=False)
            for _ in range(40):
                if not Path(f"/proc/{redis_pid}").exists():
                    break
                time.sleep(0.25)
            report["redis_left_running"] = Path(f"/proc/{redis_pid}").exists()
        report["containers_left"] = docker("ps", "-aq", "--filter", f"name={run}_", check=False).split()
        report["network_left"] = bool(docker("network", "ls", "-q", "--filter", f"name={net}", check=False))
    report["verdict"] = "pass" if not verdict_fail else "fail"
    report["failures"] = verdict_fail
    report["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    Path(a.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(report["verdict"], verdict_fail)


if __name__ == "__main__":
    main()
