#!/usr/bin/env python3
"""M1 L-M1-5a: take the web role out of rotation before SIGTERM (scratch, fake data).

Runs on the marker-enabled candidate image (built once by the workflow). Web runs the
image CMD with READINESS_PRESTOP_DIR on a per-container tmpfs; a scratch ingress
(m1_l4_edge_proxy.py, run from the same image's Python) is the only path clients use.

Order, each step timestamped from its own observation:
1. edge opens only after app /ready is 200; a baseline request is forwarded;
2. an owner upload is accepted through the edge (its ingest is the accepted work);
3. the controller creates the marker with ``docker exec``; app /ready, read directly,
   turns 503 with ``pre_stop`` while /health stays 200;
4. the edge withdraws; three new requests (two on one reused keep-alive connection) get
   503 with Retry-After and the edge's forwarded count does not move;
5. the accepted job is waited for (bounded) and must be done;
6. only then SIGTERM; exit 0 and a drain receipt with ``all_accounted=True``;
7. a fresh web container from the same image becomes ready and the edge stays withdrawn.
If withdrawal is not confirmed in time, SIGTERM is not sent and the lane fails.

The ordered trace is checked with Dot Business's ``validate`` (withdrawal_fixture.py,
sha256 e48c205a…), plus its two negative controls on this run's trace.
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


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


upx = _load("upx", HERE / "m1_upload_executor_rehearsal.py")
life = _load("life", HERE / "m1_l4_lifecycle_lane.py")
fx = _load("fx", HERE / "chk" / "withdrawal_fixture.py")
sh, docker, inspect, env_args, role_env = upx.sh, upx.docker, upx.inspect, upx.env_args, upx.role_env
DB = upx.DB

OBS = r"""
import http.client, json, sys, time
cfg = json.loads(sys.stdin.read())
def get(host, path, conn=None):
    c = conn or http.client.HTTPConnection(host, 8080, timeout=10)
    try:
        c.request("GET", path, headers=({"Authorization": "Bearer " + cfg["tok"]} if cfg.get("tok") else {}))
        r = c.getresponse(); b = r.read().decode("utf-8", "replace")
        return r.status, r.getheader("Retry-After"), b
    except Exception as e:
        return None, None, type(e).__name__
    finally:
        if conn is None: c.close()
op = cfg["op"]; out = {"t0": time.time()}
if op == "wait_edge_open":
    end = time.time() + cfg["timeout"]
    while time.time() < end:
        s, _, b = get("edge", "/__edge/stats")
        st = json.loads(b) if s == 200 else {}
        if st.get("state") == "open": break
        time.sleep(0.5)
    out["stats"] = st
    s, ra, b = get("edge", "/api/documents"); out["baseline"] = {"status": s}
    s, _, b = get("edge", "/__edge/stats"); out["stats_after"] = json.loads(b)
elif op == "wait_app_not_ready":
    end = time.time() + cfg["timeout"]
    while time.time() < end:
        s, _, b = get("backend", "/ready")
        try: reason = json.loads(b).get("reason")
        except Exception: reason = None
        if s == 503 and "pre_stop" in str(reason).split(","): break
        time.sleep(0.1)
    out["ready"] = {"status": s, "reason": reason, "t": time.time()}
    s, _, b = get("backend", "/health"); out["health"] = s
elif op == "wait_withdrawn_and_probe":
    end = time.time() + cfg["timeout"]; st = {}
    while time.time() < end:
        s, _, b = get("edge", "/__edge/stats")
        st = json.loads(b) if s == 200 else {}
        if st.get("state") == "withdrawn": break
        time.sleep(0.1)
    out["withdrawn"] = st.get("state") == "withdrawn"; out["stats_before_probes"] = st
    probes = [get("edge", "/api/documents")]
    keep = http.client.HTTPConnection("edge", 8080, timeout=10)
    probes += [get("edge", "/api/documents", keep), get("edge", "/api/documents", keep)]
    keep.close()
    out["probes"] = [{"status": p[0], "retry_after": p[1]} for p in probes]
    s, _, b = get("edge", "/__edge/stats"); out["stats_after_probes"] = json.loads(b)
elif op == "wait_job":
    end = time.time() + cfg["timeout"]; js = None
    while time.time() < end:
        s, _, b = get("backend", "/api/jobs/" + cfg["sid"])
        try: js = json.loads(b)
        except Exception: js = None
        if (js or {}).get("status") in ("done", "error", "cancelled", "interrupted"): break
        time.sleep(0.5)
    out["job"] = {"status": (js or {}).get("status"), "error_code": (js or {}).get("error_code")}
    out["t_done"] = time.time()
    s, _, b = get("backend", "/sources/" + cfg["sid"] + "/status")
    try: out["source"] = {"http": s, "status": json.loads(b).get("status")}
    except Exception: out["source"] = {"http": s, "status": None}
elif op == "boundary":
    end = time.time() + cfg["timeout"]; ok = False; js = None; st = {}
    while time.time() < end:
        c = http.client.HTTPConnection("llm", 11434, timeout=5)
        try:
            c.request("GET", "/__stub/stats"); st = json.loads(c.getresponse().read())
        except Exception:
            st = {}
        finally:
            c.close()
        s, _, b = get("backend", "/api/jobs/" + cfg["sid"])
        try: js = json.loads(b)
        except Exception: js = None
        # The job, read by its own id, is active. Provider calls are recorded separately:
        # the web's startup warm-up ("Hi" to /api/generate) is not the ingest's work.
        held = st.get("held", 0) >= 1
        if (js or {}).get("status") in ("running", "processing") and (held or not cfg.get("need_held")):
            ok = True; break
        if (js or {}).get("status") in ("done", "error", "cancelled", "interrupted"):
            break
        time.sleep(0.2)
    log = st.get("log") or []
    out.update({"ok": ok, "job_status": (js or {}).get("status"), "t": time.time(),
                "provider_calls": len(log),
                "provider_calls_not_warmup": sum(1 for x in log if x.get("prompt_head") != "Hi"),
                "provider_held": st.get("held", 0)})
elif op == "job_now":
    s, _, b = get("backend", "/api/jobs/" + cfg["sid"])
    try: js = json.loads(b)
    except Exception: js = None
    out.update({"t": time.time(), "status": (js or {}).get("status")})
elif op == "edge_stats":
    s, _, b = get("edge", "/__edge/stats"); out["stats"] = json.loads(b)
    s, _, b = get("edge", "/api/documents"); out["probe"] = s
    s, _, b = get("backend", "/ready"); out["backend_ready"] = s
print(json.dumps(out))
"""


RELEASE = r"""
import http.client, json, time
c = http.client.HTTPConnection("llm", 11434, timeout=10)
c.request("POST", "/__stub/release", body=b"{}", headers={"Content-Type": "application/json"})
c.getresponse().read(); c.close()
d = http.client.HTTPConnection("llm", 11434, timeout=10)
d.request("GET", "/__stub/stats"); st = json.loads(d.getresponse().read()); d.close()
print(json.dumps({"t": time.time(), "held": st.get("held"), "released_at": st.get("released_at"),
                  "log": st.get("log")}))
"""


FINAL_STATS = r"""
import http.client, json
d = http.client.HTTPConnection("llm", 11434, timeout=10)
d.request("GET", "/__stub/stats"); st = json.loads(d.getresponse().read()); d.close()
print(json.dumps({"held": st.get("held"), "released_at": st.get("released_at"), "log": st.get("log")}))
"""


def pyin_raw_post_stats(image, net):
    p = sh(["docker", "run", "--rm", "--network", net, "--entrypoint", "python", image, "-I", "-c", FINAL_STATS],
           check=False)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": p.stderr.strip()[-200:]}


def pyin_raw_post(image, net):
    p = sh(["docker", "run", "--rm", "--network", net, "--entrypoint", "python", image, "-I", "-c", RELEASE],
           check=False)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": p.stderr.strip()[-200:]}


def pyin(image, net, code, cfg):
    p = sh(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python", image, "-I", "-c", code],
           input=json.dumps(cfg), check=False)
    if p.returncode != 0:
        raise RuntimeError("helper failed: " + p.stderr.strip()[-400:])
    return json.loads(p.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--candidate-ref", "--postgres-ref", "--app-commit", "--workdir", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--llm-stub", action="store_true",
                    help="success case: an isolated Ollama-compatible test provider on the network")
    a = ap.parse_args()
    work = Path(a.workdir).resolve(); work.mkdir(parents=False)
    run = "m1l4a" + secrets.token_hex(4); net = f"{run}_app"
    cand_id = docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    rep = {"record": "M1 L-M1-5a withdrawal before SIGTERM on the marker-enabled candidate (scratch, fake data)",
           "not_a_claim_about": ["release", "production ingress", "operation approval"],
           "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "app_commit": a.app_commit, "candidate_image_id": cand_id,
           "case": "success_with_isolated_test_provider" if a.llm_stub else "provider_failure_control",
           "fixture_sha256": __import__("hashlib").sha256((HERE / "chk" / "withdrawal_fixture.py").read_bytes()).hexdigest()}
    fails, started, trace = [], [], []
    data = work / "data"
    for d in ("index", "memory", "input_docs"):
        (data / d).mkdir(parents=True)
    (work / "edge").mkdir()
    (work / "edge" / "edge.py").write_text((HERE / "m1_l4_edge_proxy.py").read_text())
    vols = sum((["-v", f"{data / d}:/app/{d}"] for d in ("index", "memory", "input_docs")), [])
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
        # Real model path, offline: the free MiniLM embedding model is fetched once into a
        # cache directory by a separate container with egress, then mounted read-only.
        # Late chunking is off so no other model is needed (a rehearsal setting, not prod).
        hf = work / "hf"; hf.mkdir()
        pre = sh(["docker", "run", "--rm", "-v", f"{hf}:/hf", "-e", "HF_HOME=/hf", "--entrypoint", "python",
                  a.candidate_ref, "-c", "from sentence_transformers import SentenceTransformer as S; "
                  "S('sentence-transformers/all-MiniLM-L6-v2')"], check=False)
        rep["model_prefetch_exit"] = pre.returncode
        env = role_env("web", "thread", a.app_commit)
        env.pop("SKIP_MODEL_LOAD", None)
        env.update({"HF_HOME": "/hf", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "LATE_CHUNKING": "0",
                    "EMBEDDING_MODEL_NAME": "sentence-transformers/all-MiniLM-L6-v2"})
        if a.llm_stub:
            (work / "llm").mkdir()
            (work / "llm" / "stub.py").write_text((HERE / "m1_l4_llm_stub.py").read_text())
            stub = docker("run", "-d", "--name", f"{run}_llm", "--network", net, "--network-alias", "llm",
                          "-e", "STUB_HOLD=1", "-v", f"{work / 'llm'}:/llm:ro", "--entrypoint", "python", a.candidate_ref, "-I",
                          "/llm/stub.py"); started.append(stub)
            env["OLLAMA_HOST"] = "http://llm:11434"
        env.update({"READINESS_PRESTOP_DIR": "/run/prestop", "GUNICORN_GRACEFUL_TIMEOUT": "30",
                    "AUTH_SECRET": "m1-l4a-throwaway-" + secrets.token_hex(8)})

        def start_web(name):
            return docker("run", "-d", "--name", name, "--network", net, "--network-alias", "backend",
                          "--tmpfs", "/run/prestop", "-v", f"{hf}:/hf:ro", *vols, *env_args(env), a.candidate_ref)
        web = start_web(f"{run}_web1"); started.append(web)
        edge = docker("run", "-d", "--name", f"{run}_edge", "--network", net, "--network-alias", "edge",
                      "-v", f"{work / 'edge'}:/edge:ro", "--entrypoint", "python", a.candidate_ref, "-I",
                      "/edge/edge.py"); started.append(edge)
        o1 = pyin(a.candidate_ref, net, OBS, {"op": "wait_edge_open", "timeout": 300})
        rep["edge_open"] = o1
        base_ok = o1["stats"].get("state") == "open" and o1["stats_after"]["forwarded"] >= 1 and \
            o1["baseline"]["status"] is not None
        trace.append(("baseline_forwarded", base_ok))
        cfg = {"host": "edge", "step": "upload", "email_a": f"owner-{run}@example.invalid",
               "email_b": f"other-{run}@example.invalid", "pw": "l4a-" + secrets.token_hex(6),
               "fname": f"m1-l4a-{run}.txt", "text": ("Synthetic withdrawal document. " * (1500 if a.llm_stub else 6000)) + f"Marker {run}."}
        up = pyin(a.candidate_ref, net, life.CLIENT, cfg)
        rep["upload"] = {k: up.get(k) for k in ("register", "upload", "accepted_at")}
        accepted = (up.get("upload") or {}).get("status") in (200, 201) and bool(up.get("sid"))
        if a.llm_stub:
            # observable boundary: the accepted job, read by its own id, is running
            bnd = pyin(a.candidate_ref, net, OBS, {"op": "boundary", "sid": up.get("sid") or "-",
                                                   "tok": up.get("tok_a"), "timeout": 240, "need_held": True})
            rep["boundary"] = bnd
            accepted = accepted and bnd.get("ok")
        t_marker = time.time()
        docker("exec", web, "touch", "/run/prestop/pre_stop")
        o2 = pyin(a.candidate_ref, net, OBS, {"op": "wait_app_not_ready", "timeout": 20})
        rep["marker_at"], rep["app_not_ready"] = t_marker, o2
        trace.append(("backend_not_ready", o2["ready"]["status"] == 503 and o2["health"] == 200
                      and o2["ready"]["t"] >= t_marker))
        o3 = pyin(a.candidate_ref, net, OBS, {"op": "wait_withdrawn_and_probe", "timeout": 20})
        rep["withdrawal"] = o3
        withdrawn = o3["withdrawn"] and o3["stats_before_probes"].get("withdrawn_at", 0) >= t_marker
        trace.append(("proxy_withdrawn", withdrawn))
        fwd0 = o3["stats_before_probes"].get("forwarded"); fwd1 = o3["stats_after_probes"].get("forwarded")
        blocked = all(p["status"] == 503 and p["retry_after"] for p in o3["probes"]) and fwd0 == fwd1 and \
            all(t <= o3["stats_before_probes"]["withdrawn_at"] for t in o3["stats_after_probes"]["forward_times"])
        trace.append(("negative_probe_blocked", blocked))
        if not withdrawn:
            rep["sigterm_skipped"] = "withdrawal not confirmed; ingress kept closed"
            raise RuntimeError("withdrawal not confirmed")
        if a.llm_stub:
            # 5A-PD-001: the same job is still active after the confirmed withdrawal, held at the
            # provider; only then is the provider released.
            post = pyin(a.candidate_ref, net, OBS, {"op": "job_now", "sid": up.get("sid") or "-",
                                                    "tok": up.get("tok_a")})
            rep["job_after_withdrawal"] = post
            still = post.get("status") in ("running", "processing") and \
                post["t"] > (o3["stats_before_probes"].get("withdrawn_at") or 9e18)
            rep["active_after_withdrawal"] = still
            rel = pyin_raw_post(a.candidate_ref, net)
            rep["provider_release"] = rel
            accepted = accepted and still
        o4 = pyin(a.candidate_ref, net, OBS, {"op": "wait_job", "sid": up.get("sid") or "-", "timeout": 300,
                                              "tok": up.get("tok_a")})
        rep["accepted_job"] = o4
        done_ok = accepted and o4["job"]["status"] == "done" and o4["source"]["status"] in ("ready", "index_ready")
        if a.llm_stub:
            rl = rep.get("provider_release") or {}
            # 5A-PD-001 follow-up: read the stub's final log after the job finished, and require a
            # numeric answer time at or after the release for every held call
            fin = pyin_raw_post_stats(a.candidate_ref, net)
            rep["provider_final_stats"] = fin
            rel_at = rl.get("released_at")
            held = [x for x in (fin.get("log") or []) if x.get("held_at")]
            rep["held_calls_final"] = held
            rep["held_call_answered_after_release"] = (
                isinstance(rel_at, (int, float)) and bool(held)
                and all(isinstance(x.get("answered_at"), (int, float)) and x["answered_at"] >= rel_at
                        for x in held))
            done_ok = done_ok and rep["held_call_answered_after_release"]
            done_ok = done_ok and bool(rl.get("released_at")) and o4.get("t_done", 9e18) > rl["released_at"]
        trace.append(("existing_request_finished", done_ok))
        t_term = time.time()
        rep["sigterm_at"] = t_term
        docker("kill", "--signal", "TERM", web)
        trace.append(("sigterm", True))
        code = None
        for _ in range(450):
            st = inspect(web)["State"]
            if not st["Running"]:
                code = st["ExitCode"]; break
            time.sleep(0.1)
        logs = sh(["docker", "logs", web], check=False)
        lines = (logs.stdout + logs.stderr).splitlines()
        receipt = [l for l in lines if l.startswith("lifecycle drain_done")]
        rep["stop"] = {"seconds_to_exit": round(time.time() - t_term, 2), "exit_code": code,
                       "receipt": receipt[-1] if receipt else None,
                       "begin": [l for l in lines if l.startswith("lifecycle drain_begin")][-1:]}
        rep["web_errors"] = [l[:240] for l in lines if any(k in l for k in ("Traceback", "Error", "error"))][-12:]
        trace.append(("clean_exit", code == 0 and bool(receipt) and "all_accounted=True" in receipt[-1]))
        web2 = start_web(f"{run}_web2"); started.append(web2)
        time.sleep(1)
        o5 = None
        for _ in range(120):
            o5 = pyin(a.candidate_ref, net, OBS, {"op": "edge_stats"})
            if o5["backend_ready"] == 200:
                break
            time.sleep(2)
        rep["after_replacement"] = o5
        rep["replacement_ready_edge_stays_withdrawn"] = o5["backend_ready"] == 200 and \
            o5["stats"]["state"] == "withdrawn" and o5["probe"] == 503
        if not rep["replacement_ready_edge_stays_withdrawn"]:
            fails.append("edge_reopened_or_replacement_not_ready")
        rep["one_image"] = {inspect(c)["Image"] for c in (web, web2, edge)} == {cand_id}
        if not rep["one_image"]:
            fails.append("image_mismatch")
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        fails.append("stopped")
    finally:
        for c in started:
            sh(["docker", "rm", "-f", c], check=False)
        sh(["docker", "network", "rm", net], check=False)
    rep["trace"] = [list(t) for t in trace]
    rep["fixture_validate"] = fx.validate(trace)
    if len(trace) == 7:
        early = trace.copy(); early[2], early[5] = early[5], early[2]
        leaked = trace.copy(); leaked[3] = ("negative_probe_blocked", False)
        rep["fixture_controls"] = {"signal_before_withdrawal_rejected": not fx.validate(early),
                                   "edge_leak_rejected": not fx.validate(leaked)}
        if not all(rep["fixture_controls"].values()):
            fails.append("fixture_controls")
    if not rep["fixture_validate"]:
        fails.append("trace_not_valid")
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True, default=list))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails}, indent=1))


if __name__ == "__main__":
    main()
