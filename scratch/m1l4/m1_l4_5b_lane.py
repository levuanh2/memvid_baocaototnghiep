#!/usr/bin/env python3
"""M1 L-M1-5b: exact image, no rebuild, readiness before traffic (thread topology).

Test evidence on the scratch runner only, fake data. The workflow built ONE image before
this lane starts; the lane records the engine's image list and image events from that
moment, starts web (image CMD) and the Guided worker (``python -m app.jobs.guided_worker``)
from it, and observes:

- ``/health`` status and body for #353 ``revision_verdict``;
- per-role runtime image IDs (container inspect) and build/tag/load events since the image
  was locked, for #354 ``retained_image_verdict(topology="thread")``;
- an ordered trace for #356 ``admission_verdict("activate", ..., topology="thread")``:
  ``start_isolated`` per container, web ``ready`` only when ``/ready`` answers 200 with the
  real model-load path (SKIP_MODEL_LOAD unset), Guided ``ready`` only when a heartbeat row
  first written after that container started advances while it is the only worker and a
  PostgreSQL session from its address is on the database, then ``traffic_open`` (the first
  client request).

Controls in the same run, from the same observations: traffic opened before readiness, an
extra rebuild after the lock, and a role on another image id must each be refused.
The fake-provider 503 case stays in the other lanes. Not a release or admission approval.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("upx", HERE / "m1_upload_executor_rehearsal.py")
upx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upx)
sh, docker, inspect, env_args, role_env = upx.sh, upx.docker, upx.inspect, upx.env_args, upx.role_env
sys.path.insert(0, str(HERE / "chk"))
import rg05_retained_image_rehearsal as rg05  # noqa: E402
import rg06_revision_rehearsal as rg06  # noqa: E402
import rg12_admission_rehearsal as rg12  # noqa: E402

DB = "m1_l4b_app_test"

PROBE = r"""
import json, sys, time, urllib.request, urllib.error
cfg = json.loads(sys.stdin.read())
def get(path):
    try:
        with urllib.request.urlopen("http://backend:8080" + path, timeout=5) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return None, type(e).__name__
end = time.time() + cfg["timeout"]; samples = []; out = {}
while time.time() < end:
    s, b = get(cfg["path"])
    try:
        js = json.loads(b)
    except Exception:
        js = None
    samples.append({"t": time.time(), "status": s,
                    "reason": (js or {}).get("reason") if isinstance(js, dict) else None})
    if s == 200:
        out["body"] = js
        break
    time.sleep(1)
out["samples"] = samples[-5:]; out["n"] = len(samples)
out["status"] = samples[-1]["status"] if samples else None
out["at"] = samples[-1]["t"] if samples else None
print(json.dumps(out))
"""

CLIENT = r"""
import json, sys, time, urllib.request, urllib.error
t = time.time()
try:
    with urllib.request.urlopen("http://backend:8080/api/documents", timeout=10) as r:
        s = r.status
except urllib.error.HTTPError as e:
    s = e.code
except Exception as e:
    s = None
print(json.dumps({"first_request_at": t, "status": s}))
"""


def pyin(image, net, code, cfg):
    p = sh(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python", image, "-I", "-c", code],
           input=json.dumps(cfg), check=False)
    if p.returncode != 0:
        raise RuntimeError("helper failed: " + p.stderr.strip()[-400:])
    return json.loads(p.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--candidate-ref", "--postgres-ref", "--app-commit", "--workdir", "--out", "--locked-at"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    work = Path(a.workdir).resolve(); work.mkdir(parents=False)
    run = "m1l4b" + secrets.token_hex(4); net = f"{run}_app"
    cand_id = docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    rep = {"record": "M1 L-M1-5b exact image, no rebuild, readiness before traffic (thread topology, fake data)",
           "not_a_claim_about": ["release", "production topology", "registry digest", "RQ topology"],
           "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "app_commit": a.app_commit, "candidate_image_id": cand_id, "image_locked_at": a.locked_at,
           "checker_sha256": {p.name: __import__("hashlib").sha256(p.read_bytes()).hexdigest()
                              for p in sorted((HERE / "chk").glob("*.py"))}}
    fails, started = [], []
    data = work / "data"
    for d in ("index", "memory", "input_docs"):
        (data / d).mkdir(parents=True)
    vols = sum((["-v", f"{data / d}:/app/{d}"] for d in ("index", "memory", "input_docs")), [])
    events: list = []
    try:
        docker("network", "create", "--internal", net)
        pg = docker("run", "-d", "--name", f"{run}_db", "--network", net, "--network-alias", "db",
                    "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
                    "-e", f"POSTGRES_DB={DB}", a.postgres_ref)
        started.append(pg)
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
        q = lambda sql: sh(["docker", "exec", pg, "psql", "-U", "postgres", "-d", DB, "-At", "-c", sql],
                           check=False).stdout.strip()
        beats0 = q("SELECT count(*) FROM guided_mindmap_worker_heartbeats")
        url = f"postgresql://postgres@db:5432/{DB}"
        instances = {}
        for role, key in (("web", "web"), ("mindmap-worker", "guided-worker")):
            env = role_env(role, "thread", a.app_commit)
            env.update({"DATABASE_URL": url, "JOBS_DATABASE_URL": url})
            env.pop("SKIP_MODEL_LOAD", None)          # the real model-load path
            env.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"})
            args = ["run", "-d", "--name", f"{run}_{role}", "--network", net, *vols, *env_args(env)]
            if role == "web":
                c = docker(*args, "--network-alias", "backend", a.candidate_ref)
            else:
                c = docker(*args, a.candidate_ref, "python", "-m", "app.jobs.guided_worker")
            started.append(c)
            instances[key] = c
            events.append(("start_isolated", key, c, inspect(c)["State"]["Running"]))
        rep["heartbeat_rows_before_worker"] = beats0
        health = pyin(a.candidate_ref, net, PROBE, {"path": "/health", "timeout": 300})
        ready = pyin(a.candidate_ref, net, PROBE, {"path": "/ready", "timeout": 300})
        rep["health"], rep["ready"] = health, ready
        events.append(("ready", "web", instances["web"], ready.get("status") == 200))
        w = instances["guided-worker"]
        wip = inspect(w)["NetworkSettings"]["Networks"][net]["IPAddress"]
        b1 = q("SELECT worker_id || '|' || extract(epoch FROM heartbeat_at) FROM guided_mindmap_worker_heartbeats")
        time.sleep(4)
        b2 = q("SELECT worker_id || '|' || extract(epoch FROM heartbeat_at) FROM guided_mindmap_worker_heartbeats")
        sess = q(f"SELECT count(*) FROM pg_stat_activity WHERE host(client_addr) = '{wip}' AND datname = '{DB}'")
        r1 = dict(x.split("|", 1) for x in b1.splitlines() if "|" in x)
        r2 = dict(x.split("|", 1) for x in b2.splitlines() if "|" in x)
        worker_ready = beats0 == "0" and len(r2) == 1 and set(r1) == set(r2) and \
            all(float(r2[k]) > float(r1[k]) for k in r1) and int(sess or 0) > 0 and inspect(w)["State"]["Running"]
        rep["guided_readiness"] = {"rows_before_start": beats0, "rows": len(r2), "advanced": worker_ready,
                                   "sessions_from_worker_address": sess,
                                   "basis": "only worker; heartbeat rows absent before it started; row advances; "
                                            "its address holds a session on this database"}
        events.append(("ready", "guided-worker", w, worker_ready))
        first = pyin(a.candidate_ref, net, CLIENT, {})
        rep["first_request"] = first
        events.append(("traffic_open", "", "", first.get("status") is not None))
        rep["traffic_after_ready"] = ready.get("at") is not None and first["first_request_at"] > ready["at"]
        observed = {"web": inspect(instances["web"])["Image"], "guided-worker": inspect(w)["Image"]}
        evs = sh(["docker", "events", "--since", a.locked_at, "--until", str(int(time.time())),
                  "--filter", "type=image", "--format", "{{.Action}} {{.Actor.ID}}"], check=False).stdout.split("\n")
        builds = [e for e in evs if e.split(" ")[0] in ("build", "tag", "import", "load", "pull") and
                  "postgres" not in e]
        rep["image_events_since_lock"] = [e for e in evs if e]
        rep["observed_images"] = observed
        expected = {"web": cand_id, "guided-worker": cand_id}
        v = {"rg06": rg06.revision_verdict(a.app_commit, health.get("status"), health.get("body")),
             "rg05": rg05.retained_image_verdict(expected, observed, len(builds), topology="thread"),
             "rg12": rg12.admission_verdict("activate", instances, events, topology="thread")}
        rep["trace"] = [list(e) for e in events]
        rep["verdicts"] = v
        # controls from the same observations
        early = [e for e in events if e[0] == "start_isolated"] + [("traffic_open", "", "", True)] + \
                [e for e in events if e[0] == "ready"]
        other = "sha256:" + ("0" * 64 if cand_id[-1] != "0" else "1" * 64)
        rep["controls"] = {
            "traffic_before_readiness": rg12.admission_verdict("activate", instances, early, topology="thread"),
            "rebuild_after_lock": rg05.retained_image_verdict(expected, observed, len(builds) + 1, topology="thread"),
            "role_on_other_image": rg05.retained_image_verdict(expected, dict(observed, web=other), len(builds),
                                                                topology="thread"),
            "revision_mismatch": rg06.revision_verdict("0" * 40, health.get("status"), health.get("body")),
        }
        want = {"rg06": "revision_match", "rg05": "retained_images_match", "rg12": "ordered_simulated_admission"}
        fails += [k for k, x in want.items() if v[k] != x]
        cwant = {"traffic_before_readiness": "traffic_before_readiness", "rebuild_after_lock": "unexpected_build",
                 "role_on_other_image": "role_image_mismatch", "revision_mismatch": "revision_mismatch"}
        fails += ["control_" + k for k, x in cwant.items() if rep["controls"][k] != x]
        if not rep["traffic_after_ready"]:
            fails.append("traffic_not_after_ready")
        logs = sh(["docker", "logs", instances["web"]], check=False)
        rep["web_tail"] = [l[:240] for l in (logs.stdout + logs.stderr).splitlines()
                           if any(k in l for k in ("Traceback", "Error", "error", "model", "Model"))][-12:]
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        fails.append("stopped")
    finally:
        for c in started:
            sh(["docker", "rm", "-f", c], check=False)
        sh(["docker", "network", "rm", net], check=False)
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails}, indent=1))


if __name__ == "__main__":
    main()
