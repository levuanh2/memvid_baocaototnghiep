#!/usr/bin/env python3
"""M1 L-M1-4 lifecycle lane on ONE candidate image (test evidence only, fake data).

Scratch rehearsal for the lead plan on #320 (L-M1-4, with Personal Dot's asks on #350/#355).
Reuses the helpers of BE/scripts/m1_upload_executor_rehearsal.py (from #330) unchanged.
One internal Docker network, no published port, no egress, throwaway PostgreSQL on tmpfs,
synthetic users, SKIP_MODEL_LOAD=1 (fake providers). Thread queue mode.

Phases, all with the same image id:
1. pre-traffic admission: web starts; a probe samples /health and /ready until /ready has no
   reason except the fake-provider reason `skip_model_load_in_production` (expected here,
   because the rehearsal runs a production role with fake models); only then does any
   client request run. The posture reasons (auth off, HITL on) must be absent.
2. drain: an owner upload is accepted, then SIGTERM goes to the web container. During the
   drain, /ready must answer 503 with `draining`, a state-changing request 503 with
   Retry-After, and a read 200 (only if the process is still up when probed). The container
   must exit 0 inside the grace period; its drain receipt line is recorded.
3. restart: a NEW web container from the same image on the same data and database; it must
   come back ready (same reason rule), and the uploaded document and its job must be in a
   terminal state (never left processing/pending); owner reads 200, the other user refused.
4. worker stop: the Guided worker (same image) stops with exit 0 inside its grace period.
Not a claim about production topology, queue mode, release or rollback.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("upx", HERE / "m1_upload_executor_rehearsal.py")
upx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upx)
sh, docker, inspect, env_args, role_env, DB = upx.sh, upx.docker, upx.inspect, upx.env_args, upx.role_env, upx.DB

FAKE_PROVIDER_REASON = "skip_model_load_in_production"
POSTURE_REASONS = {"auth_enforcement_off_in_production", "hitl_enabled_in_production"}

PROBE = r'''
import json, sys, time, urllib.request, urllib.error
cfg = json.loads(sys.stdin.read())
BASE = "http://" + cfg["host"] + ":8080"
def get(path, token=None, method="GET", body=None):
    h = {"Authorization": "Bearer " + token} if token else {}
    data = None
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)
    except Exception as e:
        return None, type(e).__name__, {}
def js(t):
    try: return json.loads(t)
    except Exception: return None
out = {"samples": []}
mode = cfg["mode"]
if mode == "admission":
    end = time.time() + cfg["timeout"]
    while time.time() < end:
        hc, ht, _ = get("/health"); rc, rt, _ = get("/ready")
        r = js(rt) or {}
        reasons = [x for x in str(r.get("reason") or "").split(",") if x]
        out["samples"].append({"t": time.time(), "health": hc, "revision": (js(ht) or {}).get("revision"),
                               "ready": rc, "reasons": reasons})
        if hc == 200 and rc is not None and set(reasons) <= set(cfg["allowed"]) and (rc == 200 or reasons):
            out["eligible_at"] = time.time(); break
        time.sleep(0.5)
elif mode == "during_drain":
    # Started just before SIGTERM; samples until the process is gone or a draining
    # answer for all three probes was seen.
    end = time.time() + cfg.get("window", 8)
    seen = {}
    while time.time() < end and len(seen) < 3:
        rc, rt, _ = get("/ready")
        if rc is None:
            if out.get("started"): break
            time.sleep(0.02); continue
        out["started"] = True
        reasons = [x for x in str((js(rt) or {}).get("reason") or "").split(",") if x]
        if "draining" in reasons and "ready" not in seen:
            seen["ready"] = {"status": rc, "reasons": reasons, "t": time.time()}
        if "ready" in seen and "post" not in seen:
            pc, pt, ph = get("/auth/register", method="POST", body={"email": "late@example.invalid", "password": "x" * 12})
            seen["post"] = {"status": pc, "retry_after": ph.get("Retry-After") or ph.get("retry-after")}
            gc, _, _ = get("/health")
            seen["read"] = {"status": gc}
        time.sleep(0.02)
    out.update({k: seen.get(k, {"status": None}) for k in ("ready", "post", "read")})
print(json.dumps(out))
'''

CONNECT_PROBE = r"""
# Characterises what a client sees on the web port after SIGTERM (gunicorn gthread): it
# holds one idle keep-alive connection opened before the signal, polls with a new
# connection every 20 ms, and once a new connection first fails it records how the next
# attempts fail and how fast, then uses the held connection.
import http.client, json, socket, sys, time
cfg = json.loads(sys.stdin.read())
host, end = cfg["host"], time.time() + cfg.get("window", 40)
out = {"held_open": False, "first_new_conn_failure_at": None, "attempts_after_failure": []}
held = None
for _ in range(200):
    try:
        held = http.client.HTTPConnection(host, 8080, timeout=5)
        held.request("GET", "/health"); held.getresponse().read(); out["held_open"] = True
        break
    except Exception:
        held = None; time.sleep(0.1)
def new_conn():
    t = time.time()
    try:
        c = http.client.HTTPConnection(host, 8080, timeout=3)
        c.request("GET", "/ready"); r = c.getresponse(); body = r.read(); c.close()
        try:
            reason = str(json.loads(body).get("reason") or "")
        except Exception:
            reason = ""
        return {"ok": True, "status": r.status, "reason": reason, "t": t, "s": round(time.time() - t, 4)}
    except Exception as e:
        return {"ok": False, "error": type(e).__name__, "t": t, "s": round(time.time() - t, 4)}
recent = []
while time.time() < end:
    r = new_conn()
    if r["ok"]:
        recent = (recent + [r])[-25:]
    out["answered_recent"] = recent
    if not r["ok"]:
        out["first_new_conn_failure_at"] = time.time(); out["first_failure"] = r
        for _ in range(5):
            time.sleep(0.05); out["attempts_after_failure"].append(new_conn())
        break
    time.sleep(0.02)
if held is not None:
    t = time.time()
    try:
        held.request("POST", "/auth/register", body=json.dumps({"email": "late@example.invalid", "password": "x" * 12}),
                     headers={"Content-Type": "application/json"})
        r = held.getresponse(); r.read()
        out["held_after"] = {"ok": True, "status": r.status, "retry_after": r.getheader("Retry-After"),
                             "s": round(time.time() - t, 4)}
    except Exception as e:
        out["held_after"] = {"ok": False, "error": type(e).__name__, "s": round(time.time() - t, 4)}
print(json.dumps(out))
"""

CLIENT = r'''
import json, sys, time, urllib.request, urllib.error
cfg = json.loads(sys.stdin.read())
BASE = "http://" + cfg["host"] + ":8080"
def call(method, path, token=None, body=None, files=None):
    h = {}; data = None
    if token: h["Authorization"] = "Bearer " + token
    if body is not None: data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    if files is not None:
        b = "----m1l4" + "y" * 8; name, content = files
        data = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: text/plain\r\n\r\n").encode() + content.encode() + f"\r\n--{b}--\r\n".encode()
        h["Content-Type"] = f"multipart/form-data; boundary={b}"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r: code, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e: code, text = e.code, e.read().decode()
    try: j = json.loads(text)
    except Exception: j = None
    return code, j
out = {"first_request_at": time.time()}
if cfg["step"] == "upload":
    c1, a = call("POST", "/auth/register", body={"email": cfg["email_a"], "password": cfg["pw"]})
    c2, b = call("POST", "/auth/register", body={"email": cfg["email_b"], "password": cfg["pw"]})
    out["register"] = [c1, c2]
    out["tok_a"], out["tok_b"] = (a or {}).get("token"), (b or {}).get("token")
    c, j = call("POST", "/api/documents/upload", token=out["tok_a"], files=(cfg["fname"], cfg["text"]))
    out["upload"] = {"status": c, "dispatch_state": (j or {}).get("dispatch_state")}
    out["sid"] = (j or {}).get("document_id") or (j or {}).get("source_id") or (j or {}).get("id")
    out["accepted_at"] = time.time()
elif cfg["step"] == "after_restart":
    sid, ta, tb = cfg["sid"], cfg["tok_a"], cfg["tok_b"]
    end = time.time() + cfg["timeout"]; src = job = None
    while time.time() < end:
        c, src = call("GET", f"/sources/{sid}/status", token=ta)
        c2, job = call("GET", f"/api/jobs/{sid}", token=ta)
        if (src or {}).get("status") in ("ready", "index_ready", "error") and \
           (job or {}).get("status") in ("done", "error", "cancelled", "interrupted"):
            break
        time.sleep(1)
    out["source"] = {"http": c, "status": (src or {}).get("status")}
    out["job"] = {"http": c2, "status": (job or {}).get("status"), "error_code": (job or {}).get("error_code"),
                  "current_node": (job or {}).get("current_node")}
    out["owner_doc"] = call("GET", f"/api/documents/{sid}", token=ta)[0]
    out["other_doc"] = call("GET", f"/api/documents/{sid}", token=tb)[0]
    out["anon_doc"] = call("GET", f"/api/documents/{sid}")[0]
print(json.dumps(out))
'''


def pyin(image, net, code, cfg):
    p = sh(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python", image, "-I", "-c", code],
           input=json.dumps(cfg), check=False)
    if p.returncode != 0:
        raise RuntimeError("helper failed: " + p.stderr.strip()[-400:])
    return json.loads(p.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate-ref", required=True)
    ap.add_argument("--postgres-ref", required=True)
    ap.add_argument("--app-commit", required=True)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    work = Path(a.workdir).resolve(); work.mkdir(parents=False)
    run = "m1l4" + secrets.token_hex(4); net = f"{run}_app"
    cand_id = docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    label = docker("image", "inspect", a.candidate_ref, "--format",
                   '{{index .Config.Labels "org.opencontainers.image.revision"}}')
    rep: dict = {"record": "M1 L-M1-4 lifecycle lane (test evidence only, fake providers)",
                 "not_a_claim_about": ["production topology", "production queue mode", "release", "rollback"],
                 "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "app_commit": a.app_commit, "candidate_image_id": cand_id, "candidate_revision_label": label}
    fails: list = []
    started: list = []
    data = work / "data"
    for d in ("index", "memory", "input_docs"):
        (data / d).mkdir(parents=True)
    vols = sum((["-v", f"{data / d}:/app/{d}"] for d in ("index", "memory", "input_docs")), [])
    allowed = [FAKE_PROVIDER_REASON]
    try:
        if label != a.app_commit:
            fails.append("revision_label_mismatch")
        docker("network", "create", "--internal", net)
        pg = docker("run", "-d", "--name", f"{run}_db", "--network", net, "--network-alias", "db",
                    "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
                    "-e", f"POSTGRES_DB={DB}", a.postgres_ref)
        started.append(pg)
        for _ in range(60):
            if sh(["docker", "exec", pg, "pg_isready", "-U", "postgres", "-d", DB], check=False).returncode == 0:
                break
            time.sleep(1)
        mig = sh(["docker", "run", "--rm", "--network", net, "-e", "SKIP_DOTENV=1",
                  "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{DB}", "--entrypoint", "python",
                  a.candidate_ref, "-m", "alembic", "upgrade", "head"], check=False)
        rep["migration_exit"] = mig.returncode
        if mig.returncode:
            raise RuntimeError("migration failed: " + mig.stderr.strip()[-300:])
        web_env = role_env("web", "thread", a.app_commit)
        web_env["GUNICORN_GRACEFUL_TIMEOUT"] = "30"
        web_env["AUTH_SECRET"] = "m1-l4-throwaway-" + secrets.token_hex(8)

        def start_web(name):
            return docker("run", "-d", "--name", name, "--network", net, "--network-alias", "backend",
                          *vols, *env_args(web_env), a.candidate_ref)

        # 1. pre-traffic admission
        web1 = start_web(f"{run}_web1"); started.append(web1)
        adm = pyin(a.candidate_ref, net, PROBE, {"host": "backend", "mode": "admission", "timeout": 300,
                                                 "allowed": allowed})
        last = adm["samples"][-1] if adm["samples"] else {}
        rep["admission"] = {"samples": len(adm["samples"]), "eligible": "eligible_at" in adm,
                            "last": last, "first_ready_reasons": adm["samples"][0]["reasons"] if adm["samples"] else None}
        chk = {"admission_eligible_before_traffic": "eligible_at" in adm,
               "health_revision_is_candidate": last.get("revision") == a.app_commit,
               "no_posture_reason": not (set(last.get("reasons") or []) & POSTURE_REASONS),
               "only_fake_provider_reason": set(last.get("reasons") or []) <= set(allowed)}
        if "eligible_at" not in adm:
            raise RuntimeError("web never became admission-eligible")
        # 2. drain with accepted work
        cfg = {"host": "backend", "step": "upload", "email_a": f"owner-{run}@example.invalid",
               "email_b": f"other-{run}@example.invalid", "pw": "l4-" + secrets.token_hex(6),
               "fname": f"m1-l4-{run}.txt", "text": ("Synthetic lifecycle document. " * 3000) + f"Marker {run}."}
        import subprocess as _sp
        probe = _sp.Popen(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python",
                           a.candidate_ref, "-I", "-c", PROBE], stdin=_sp.PIPE, stdout=_sp.PIPE,
                          stderr=_sp.PIPE, text=True)
        probe.stdin.write(json.dumps({"host": "backend", "mode": "during_drain", "window": 40}))
        probe.stdin.close()
        cprobe = _sp.Popen(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python",
                            a.candidate_ref, "-I", "-c", CONNECT_PROBE], stdin=_sp.PIPE, stdout=_sp.PIPE,
                           stderr=_sp.PIPE, text=True)
        cprobe.stdin.write(json.dumps({"host": "backend", "window": 40}))
        cprobe.stdin.close()
        time.sleep(3)                       # the drain probe is up and sampling before any upload
        up = pyin(a.candidate_ref, net, CLIENT, cfg)
        chk["traffic_after_admission"] = up["first_request_at"] > adm["eligible_at"]
        rep["upload"] = {k: up.get(k) for k in ("register", "upload")}
        chk["upload_accepted_confirmed"] = (up.get("upload") or {}).get("status") in (200, 201) and \
            (up.get("upload") or {}).get("dispatch_state") == "confirmed" and bool(up.get("sid"))
        t0 = time.time()
        docker("kill", "--signal", "TERM", web1)
        pout, perr = probe.communicate(timeout=60)
        dd = json.loads(pout.strip().splitlines()[-1]) if pout.strip() else {"ready": {"status": None},
             "post": {"status": None}, "read": {"status": None}, "probe_error": perr[-300:]}
        rep["during_drain"] = dd
        cout, cerr = cprobe.communicate(timeout=60)
        try:
            cp = json.loads(cout.strip().splitlines()[-1])
        except Exception:
            cp = {"probe_error": cerr[-300:]}
        cp["sigterm_at"] = t0
        rep["after_sigterm_connections"] = cp
        exit_code = None
        for _ in range(450):
            st = inspect(web1)["State"]
            if not st["Running"]:
                exit_code = st["ExitCode"]; break
            time.sleep(0.1)
        rep["drain"] = {"seconds_to_exit": round(time.time() - t0, 2), "exit_code": exit_code}
        logs = sh(["docker", "logs", web1], check=False)
        lines = (logs.stdout + logs.stderr).splitlines()
        receipt = [l for l in lines if l.startswith("lifecycle drain_done")]
        rep["drain"]["receipt"] = receipt[-1] if receipt else None
        rep["drain"]["begin"] = [l for l in lines if l.startswith("lifecycle drain_begin")][-1:] or None
        rep["drain"]["web1_tail"] = [l[:240] for l in lines if any(k in l for k in ("Traceback", "Error", "lifecycle", "Worker exiting", "Handling signal"))][-15:]
        # A new connection that reaches the app in the short window between SIGTERM and gunicorn
        # closing its listener gets the app's draining answer; whether one does is a race, so
        # these answers are checked when observed and not required.
        obs = {k: dd[k] for k in ("ready", "post", "read") if (dd.get(k) or {}).get("status") is not None}
        rep["during_drain_observed"] = sorted(obs)
        if "ready" in obs:
            chk["observed_ready_is_503_draining"] = obs["ready"]["status"] == 503 and "draining" in obs["ready"]["reasons"]
        if "post" in obs:
            chk["observed_post_is_503_retry_after"] = obs["post"]["status"] == 503 and bool(obs["post"]["retry_after"])
        if not obs:
            rep["during_drain_note"] = ("no new connection was answered after SIGTERM: gunicorn gthread closes "
                                        "its listener and idle keep-alive connections on SIGTERM")
        aft = cp.get("attempts_after_failure") or []
        fails_ = ([cp["first_failure"]] if cp.get("first_failure") else []) + aft
        answered_after = [x for x in (cp.get("answered_recent") or []) if x.get("t", 0) >= t0]
        rep["new_connections_answered_after_sigterm"] = answered_after
        # every new connection after SIGTERM is either answered as not accepting (503 draining)
        # or fails fast with a refusal or a reset; none hangs and none is admitted
        chk["new_connections_after_sigterm_not_admitted_and_fail_fast"] = (
            bool(aft) and (cp.get("first_new_conn_failure_at") or 0) >= t0
            and all((not x["ok"]) and x.get("error") in ("ConnectionRefusedError", "ConnectionResetError")
                    and x["s"] < 0.5 for x in fails_)
            and all(x["status"] == 503 for x in answered_after))
        rep["answered_after_sigterm_reasons"] = sorted({x.get("reason", "") for x in answered_after})
        rep["new_connection_failure_kinds"] = sorted({x.get("error") for x in fails_ if not x["ok"]})
        chk["web_exit_0_within_grace"] = exit_code == 0 and rep["drain"]["seconds_to_exit"] < 30
        chk["drain_receipt_all_accounted"] = bool(receipt) and "all_accounted=True" in receipt[-1]
        if exit_code is None:
            docker("stop", "-t", "5", web1, check=False)
        # 3. restart from the same image
        web2 = start_web(f"{run}_web2"); started.append(web2)
        adm2 = pyin(a.candidate_ref, net, PROBE, {"host": "backend", "mode": "admission", "timeout": 300,
                                                  "allowed": allowed})
        last2 = adm2["samples"][-1] if adm2["samples"] else {}
        rep["restart_admission"] = {"eligible": "eligible_at" in adm2, "last": last2}
        chk["restart_admission_eligible"] = "eligible_at" in adm2 and "draining" not in (last2.get("reasons") or [])
        ar = pyin(a.candidate_ref, net, CLIENT, {"host": "backend", "step": "after_restart", "sid": up["sid"],
                                                 "tok_a": up["tok_a"], "tok_b": up["tok_b"], "timeout": 120})
        rep["after_restart"] = ar
        # The upload was accepted before SIGTERM and the drain had budget left, so it must
        # have finished: document ready, job done. A cut job would show in the receipt.
        chk["accepted_document_ready_after_restart"] = (ar["source"] or {}).get("status") in ("ready", "index_ready")
        chk["accepted_job_done_after_restart"] = (ar["job"] or {}).get("status") == "done"
        begin = (rep["drain"].get("begin") or [""])[0]
        chk["ingest_running_at_sigterm"] = "threads=0" not in begin and "threads=" in begin
        chk["receipt_finished_left_active_zero"] = bool(receipt) and "finished_left_active=0" in receipt[-1]
        chk["owner_reads_200_other_refused"] = ar["owner_doc"] == 200 and ar["other_doc"] in (403, 404) and ar["anon_doc"] == 401
        # 4. Guided worker stop
        wk_env = role_env("mindmap-worker", "thread", a.app_commit)
        wk = docker("run", "-d", "--name", f"{run}_wk", "--network", net, *vols, *env_args(wk_env),
                    a.candidate_ref, "python", "-m", "app.jobs.guided_worker"); started.append(wk)
        time.sleep(6)
        t1 = time.time(); docker("stop", "-t", "60", wk, check=False)
        wst = inspect(wk)["State"]
        rep["worker_stop"] = {"seconds": round(time.time() - t1, 2), "exit_code": wst["ExitCode"]}
        chk["worker_exit_0_within_grace"] = wst["ExitCode"] == 0 and rep["worker_stop"]["seconds"] < 60
        # 5. stop with the job store locked (Personal Dot 6432630746): a running ingest is
        # cut at a tiny budget while another process holds jobs.sqlite's write lock. The
        # worker must leave before graceful_timeout (the master kills at that point, so an
        # exit before it is the worker's own) and report the cut as unrecorded; after the
        # lock is gone, a restart must not leave the job active.
        docker("stop", "-t", "30", web2, check=False)
        lk_env = dict(web_env); lk_env.update({"GUNICORN_GRACEFUL_TIMEOUT": "5", "DRAIN_MARGIN_SECONDS": "4.5"})
        web3 = docker("run", "-d", "--name", f"{run}_web3", "--network", net, "--network-alias", "backend",
                      *vols, *env_args(lk_env), a.candidate_ref); started.append(web3)
        adm3 = pyin(a.candidate_ref, net, PROBE, {"host": "backend", "mode": "admission", "timeout": 300,
                                                  "allowed": allowed})
        if "eligible_at" not in adm3:
            raise RuntimeError("web3 never became admission-eligible")
        cfg3 = dict(cfg, email_a=f"owner3-{run}@example.invalid", email_b=f"other3-{run}@example.invalid",
                    fname=f"m1-l4-locked-{run}.txt")
        up3 = pyin(a.candidate_ref, net, CLIENT, cfg3)
        locker = docker("run", "-d", "--name", f"{run}_lock", "--network", "none", *vols, "--entrypoint", "python",
                        a.candidate_ref, "-I", "-c",
                        "import sqlite3,time\n"
                        "c=sqlite3.connect('/app/memory/jobs.sqlite',timeout=30,isolation_level=None)\n"
                        "c.execute('BEGIN IMMEDIATE'); print('locked',flush=True); time.sleep(900)")
        started.append(locker)
        for _ in range(100):
            if "locked" in sh(["docker", "logs", locker], check=False).stdout:
                break
            time.sleep(0.1)
        rep["locked_store"] = {"lock_held": "locked" in sh(["docker", "logs", locker], check=False).stdout,
                               "upload": {k: up3.get(k) for k in ("upload",)}}
        t3 = time.time()
        docker("kill", "--signal", "TERM", web3)
        ec3 = None
        for _ in range(300):
            st = inspect(web3)["State"]
            if not st["Running"]:
                ec3 = st["ExitCode"]; break
            time.sleep(0.05)
        secs3 = round(time.time() - t3, 2)
        l3 = sh(["docker", "logs", web3], check=False)
        l3 = (l3.stdout + l3.stderr).splitlines()
        rc3 = [l for l in l3 if l.startswith("lifecycle drain_done")]
        b3 = [l for l in l3 if l.startswith("lifecycle drain_begin")]
        rep["locked_store"].update({"seconds_to_exit": secs3, "exit_code": ec3, "graceful_timeout": 5,
                                    "begin": b3[-1:] or None, "receipt": rc3[-1] if rc3 else None})
        sh(["docker", "rm", "-f", locker], check=False)
        web4 = docker("run", "-d", "--name", f"{run}_web4", "--network", net, "--network-alias", "backend",
                      *vols, *env_args(web_env), a.candidate_ref); started.append(web4)
        pyin(a.candidate_ref, net, PROBE, {"host": "backend", "mode": "admission", "timeout": 300, "allowed": allowed})
        ar3 = pyin(a.candidate_ref, net, CLIENT, {"host": "backend", "step": "after_restart", "sid": up3["sid"],
                                                  "tok_a": up3["tok_a"], "tok_b": up3["tok_b"], "timeout": 45})
        rep["locked_store"]["after_restart"] = ar3
        r3 = rc3[-1] if rc3 else ""
        chk["locked_lock_held_at_sigterm"] = rep["locked_store"]["lock_held"]
        chk["locked_upload_accepted"] = (up3.get("upload") or {}).get("status") in (200, 201)
        chk["locked_ingest_running_at_sigterm"] = bool(b3) and "threads=0" not in b3[-1]
        # wait 0.5 s + store window 2.5 s, then 2 s headroom; the master kills at 5 s
        chk["locked_exit_0_before_graceful_timeout"] = ec3 == 0 and secs3 < 5 - 0.1
        chk["locked_receipt_reports_unrecorded"] = bool(r3) and "cut_unrecorded=0" not in r3 \
            and "all_accounted=False" in r3
        rep["locked_store"]["settle_timed_out"] = "settle_timed_out=True" in r3
        chk["locked_job_not_active_after_restart"] = (ar3["job"] or {}).get("status") not in \
            (None, "queued", "running", "pending", "processing")
        imgs = {n: inspect(c)["Image"] for n, c in (("web1", web1), ("web2", web2), ("worker", wk),
                                                    ("web3", web3), ("web4", web4))}
        rep["role_image_ids"] = imgs
        chk["one_image_for_every_role"] = set(imgs.values()) == {cand_id}
        rep["checks"] = chk
        fails += [k for k, v in chk.items() if not v]
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        fails.append("stopped")
    finally:
        for c in started:
            sh(["docker", "rm", "-f", c], check=False)
        sh(["docker", "network", "rm", net], check=False)
    rep["verdict"] = "pass" if not fails else "fail"
    rep["failures"] = fails
    rep["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    Path(a.out).write_text(json.dumps(rep, indent=2, sort_keys=True) + "\n")
    print(rep["verdict"], fails)


if __name__ == "__main__":
    main()
