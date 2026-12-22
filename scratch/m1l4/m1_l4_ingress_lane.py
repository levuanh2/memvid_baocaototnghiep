#!/usr/bin/env python3
"""M1 ingress qualification: a real reverse proxy (Caddy) in front of the candidate (scratch, fake data).

Production today is Cloudflare -> EC2 port 8080 with nothing in between that can take the web
out of rotation. This lane tests the proposed fix on scratch: Caddy runs on the same host in
front of the backend, actively checks backend /ready every 250 ms, and answers every client
itself (503 + Retry-After, no upstream) while the backend is not ready, so clients never see
the backend's own listener close.

Order, each step from its own observation:
1. Caddy starts before the backend: clients get Caddy's 503, nothing reaches a backend.
2. Backend becomes ready; requests through Caddy reach it (X-Upstream on the response).
3. An owner upload is accepted through Caddy; its ingest is held at the test provider.
4. A trusted controller container is the only writer of the marker directory (web mounts it
   read-only; a write from web must fail). Control first: a wrongly named file must not close the
   ingress, and the lane then holds (no release, no SIGTERM, no reopen). Then the real marker:
   backend /ready 503 pre_stop, and the lane goes on only after a request through Caddy is seen
   to get Caddy's own 503 (positive barrier). An SSE stream opened before the marker is read
   until the server ends it. A watcher samples Caddy with a new connection every 20 ms and reuses one
   keep-alive connection every second for the whole rest of the lane.
5. The same job is still running after the withdrawal; provider released; job done.
6. SIGTERM; exit 0 with all_accounted=True. Clients of Caddy see only Caddy's 503: no reset,
   refusal or broken pipe on either connection kind.
7. Replacement backend on the same marker directory (the marker survives, startup never
   clears it): /ready 503 pre_stop, Caddy keeps it out for at least 10 s.
8. Owner reopen, simulated by removing the marker: Caddy forwards again within a second.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import secrets
import subprocess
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

CADDYFILE = """{
\tadmin off
\tauto_https off
}
:8080 {
\treverse_proxy backend:8080 {
\t\thealth_uri /ready
\t\thealth_interval 250ms
\t\thealth_timeout 1s
\t\thealth_status 200
\t\tlb_try_duration 0
\t\theader_down +X-Upstream backend
\t}
\thandle_errors {
\t\theader Retry-After 5
\t\theader Content-Type application/json
\t\trespond `{"error":"ingress_unavailable"}` 503
\t}
}
"""

EDGE_ONCE = r"""
import http.client, json, sys, time
cfg = json.loads(sys.stdin.read())
def once(path):
    t = time.time()
    try:
        c = http.client.HTTPConnection("edge", 8080, timeout=5)
        c.request("GET", path); r = c.getresponse(); r.read(); c.close()
        return {"t": t, "status": r.status, "upstream": r.getheader("X-Upstream"), "retry_after": r.getheader("Retry-After")}
    except Exception as e:
        return {"t": t, "error": type(e).__name__}
end = time.time() + cfg.get("timeout", 0); out = {"samples": []}
while True:
    s = once(cfg.get("path", "/health")); out["samples"] = (out["samples"] + [s])[-20:]
    if cfg.get("until") == "upstream" and s.get("upstream"): break
    if cfg.get("until") == "closed" and s.get("status") == 503 and not s.get("upstream"): break
    if time.time() >= end: break
    time.sleep(0.25)
out["last"] = out["samples"][-1]
print(json.dumps(out))
"""

WATCH = r"""
import http.client, json, select, sys, time
cfg = json.loads(sys.stdin.readline())
def req(conn, path):
    t = time.time()
    try:
        conn.request("GET", path); r = conn.getresponse(); r.read()
        port = conn.sock.getsockname()[1] if conn.sock else None
        return {"t": t, "status": r.status, "upstream": r.getheader("X-Upstream"),
                "retry_after": r.getheader("Retry-After"), "s": round(time.time() - t, 4), "local_port": port}
    except Exception as e:
        return {"t": t, "error": type(e).__name__, "s": round(time.time() - t, 4)}
new, keep = [], []
kc = http.client.HTTPConnection("edge", 8080, timeout=5)
keep.append(req(kc, "/health"))
last_keep = time.time(); end = time.time() + cfg["max_s"]
while time.time() < end:
    if select.select([sys.stdin], [], [], 0)[0] and sys.stdin.readline().strip() == "stop":
        break
    c = http.client.HTTPConnection("edge", 8080, timeout=5)
    new.append(req(c, "/health")); c.close()
    if time.time() - last_keep >= 1.0:
        keep.append(req(kc, "/health")); last_keep = time.time()
    time.sleep(0.02)
keep.append(req(kc, "/health"))
print(json.dumps({"new": new, "keep": keep}))
"""

STREAM = r"""
# An already-open long-lived response through the ingress: the SSE status stream of the
# accepted upload job, read event by event until the server ends it (bounded by max_s).
import http.client, json, sys, time
cfg = json.loads(sys.stdin.readline())
out = {"events": [], "opened_at": time.time()}
try:
    c = http.client.HTTPConnection("edge", 8080, timeout=cfg["max_s"])
    c.request("GET", "/query-stream/" + cfg["sid"], headers={"Authorization": "Bearer " + cfg["tok"]})
    r = c.getresponse()
    out["headers_at"] = time.time()
    out["status"], out["upstream"] = r.status, r.getheader("X-Upstream")
    out["content_type"] = r.getheader("Content-Type")
    out["local_port"] = c.sock.getsockname()[1] if c.sock else None
    end = time.time() + cfg["max_s"]
    while time.time() < end:
        line = r.readline()   # decodes the chunked body; b"" once the server ends it
        if not line:
            out["end"] = "server_end"; break
        line = line.decode("utf-8", "replace").strip()
        if line.startswith("data:"):
            try:
                ev = json.loads(line[5:]); valid = isinstance(ev, dict)
            except Exception:
                ev, valid = {}, False
            out["events"].append({"t": time.time(), "valid": valid and ev.get("job_id") == cfg["sid"]
                                  and ev.get("type") == "status",
                                  "status": ev.get("status"), "type": ev.get("type"),
                                  "error": (ev.get("error") or "")[:60] or None})
        elif line:
            out.setdefault("other_lines", []).append(line[:120])
    else:
        out["end"] = "client_bound"
except Exception as e:
    out["end"] = "error:" + type(e).__name__
out["closed_at"] = time.time()
print(json.dumps(out))
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--candidate-ref", "--postgres-ref", "--caddy-ref", "--app-commit", "--workdir", "--out"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    work = Path(a.workdir).resolve(); work.mkdir(parents=False)
    run = "m1ing" + secrets.token_hex(4); net = f"{run}_app"
    cand_id = docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    caddy_digest = docker("image", "inspect", a.caddy_ref, "--format", "{{json .RepoDigests}}")
    rep = {"record": "M1 ingress qualification with Caddy in front of the candidate (scratch, fake data)",
           "not_a_claim_about": ["Cloudflare", "EC2", "production", "release", "operation approval"],
           "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "app_commit": a.app_commit, "candidate_image_id": cand_id, "caddy_ref": a.caddy_ref,
           "caddy_repo_digests": caddy_digest, "caddyfile": CADDYFILE}
    fails, started, chk = [], [], {}
    data = work / "data"
    for d in ("index", "memory", "input_docs"):
        (data / d).mkdir(parents=True)
    marker_dir = work / "prestop"; marker_dir.mkdir()
    (work / "caddy").mkdir(); (work / "caddy" / "Caddyfile").write_text(CADDYFILE)
    (work / "llm").mkdir(); (work / "llm" / "stub.py").write_text((HERE / "m1_l4_llm_stub.py").read_text())
    vols = sum((["-v", f"{data / d}:/app/{d}"] for d in ("index", "memory", "input_docs")), [])
    watcher = None
    streamer = None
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
        hf = work / "hf"; hf.mkdir()
        pre = sh(["docker", "run", "--rm", "-v", f"{hf}:/hf", "-e", "HF_HOME=/hf", "--entrypoint", "python",
                  a.candidate_ref, "-c", "from sentence_transformers import SentenceTransformer as S; "
                  "S('sentence-transformers/all-MiniLM-L6-v2')"], check=False)
        rep["model_prefetch_exit"] = pre.returncode
        stub = docker("run", "-d", "--name", f"{run}_llm", "--network", net, "--network-alias", "llm",
                      "-e", "STUB_HOLD=1", "-v", f"{work / 'llm'}:/llm:ro", "--entrypoint", "python",
                      a.candidate_ref, "-I", "/llm/stub.py"); started.append(stub)
        env = role_env("web", "thread", a.app_commit)
        env.pop("SKIP_MODEL_LOAD", None)
        env.update({"HF_HOME": "/hf", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "LATE_CHUNKING": "0",
                    "EMBEDDING_MODEL_NAME": "sentence-transformers/all-MiniLM-L6-v2",
                    "OLLAMA_HOST": "http://llm:11434", "READINESS_PRESTOP_DIR": "/run/prestop",
                    "GUNICORN_GRACEFUL_TIMEOUT": "30", "SSE_TIMEOUT_SEC": "180", "AUTH_SECRET": "m1-ing-throwaway-" + secrets.token_hex(8)})

        def start_web(name):
            return docker("run", "-d", "--name", name, "--network", net, "--network-alias", "backend",
                          "-v", f"{marker_dir}:/run/prestop:ro", "-v", f"{hf}:/hf:ro", *vols, *env_args(env),
                          a.candidate_ref)

        # trusted controller: the only writer of the marker directory (web mounts it read-only)
        ctl = docker("run", "-d", "--name", f"{run}_ctl", "--network", "none", "--user", "0",
                     "-v", f"{marker_dir}:/run/prestop", "--entrypoint", "sleep", a.candidate_ref, "infinity")
        started.append(ctl)

        def edge_closed_barrier(timeout):
            """Positive observation: a new request through the ingress gets the ingress's own 503."""
            o = pyin(a.candidate_ref, net, EDGE_ONCE, {"path": "/health", "timeout": timeout, "until": "closed"})
            last = o["last"]
            ok = last.get("status") == 503 and not last.get("upstream") and last.get("retry_after") == "5"
            return ok, last

        # 1. Caddy first: nothing to forward to yet
        edge = docker("run", "-d", "--name", f"{run}_caddy", "--network", net, "--network-alias", "edge",
                      "-v", f"{work / 'caddy' / 'Caddyfile'}:/etc/caddy/Caddyfile:ro", a.caddy_ref)
        started.append(edge)
        time.sleep(2)
        b0 = pyin(a.candidate_ref, net, EDGE_ONCE, {"path": "/health", "timeout": 0})
        rep["before_backend"] = b0["last"]
        chk["no_backend_clients_get_ingress_503"] = b0["last"].get("status") == 503 and \
            not b0["last"].get("upstream") and b0["last"].get("retry_after") == "5"
        # 2. backend ready -> forwarded
        web = start_web(f"{run}_web1"); started.append(web)
        o1 = pyin(a.candidate_ref, net, EDGE_ONCE, {"path": "/health", "timeout": 300, "until": "upstream"})
        rep["admitted"] = o1["last"]
        chk["admitted_after_ready"] = o1["last"].get("status") == 200 and o1["last"].get("upstream") == "backend"
        # 3. accepted work, held at the provider
        cfg = {"host": "edge", "step": "upload", "email_a": f"owner-{run}@example.invalid",
               "email_b": f"other-{run}@example.invalid", "pw": "ing-" + secrets.token_hex(6),
               "fname": f"m1-ing-{run}.txt", "text": ("Synthetic ingress document. " * 1500) + f"Marker {run}."}
        up = pyin(a.candidate_ref, net, life.CLIENT, cfg)
        rep["upload"] = {k: up.get(k) for k in ("register", "upload")}
        chk["upload_accepted_through_ingress"] = (up.get("upload") or {}).get("status") in (200, 201) and bool(up.get("sid"))
        bnd = pyin(a.candidate_ref, net, OBS, {"op": "boundary", "sid": up.get("sid") or "-", "tok": up.get("tok_a"),
                                               "timeout": 240, "need_held": True})
        rep["boundary"] = bnd
        chk["work_held_in_flight"] = bool(bnd.get("ok"))
        # web cannot write the marker itself
        wr = sh(["docker", "exec", web, "touch", "/run/prestop/pre_stop"], check=False)
        rep["web_marker_write_exit"] = wr.returncode
        chk["web_cannot_write_marker"] = wr.returncode != 0 and not (marker_dir / "pre_stop").exists()
        # control: a failed withdrawal (wrong file name) must HOLD: no release, no SIGTERM, no reopen
        st0 = inspect(web)["State"]
        docker("exec", ctl, "touch", "/run/prestop/pre_stop.wrong")
        hold_ok, hold_last = edge_closed_barrier(2)
        st1 = inspect(web)["State"]
        still_fwd = pyin(a.candidate_ref, net, EDGE_ONCE, {"path": "/health", "timeout": 0})["last"]
        rep["failed_withdrawal_control"] = {"barrier_confirmed": hold_ok, "last": hold_last,
                                            "web_running": st1["Running"], "still_forwarding": still_fwd}
        chk["failed_withdrawal_holds"] = (not hold_ok) and st1["Running"] and \
            st1.get("StartedAt") == st0.get("StartedAt") and still_fwd.get("upstream") == "backend"
        docker("exec", ctl, "rm", "-f", "/run/prestop/pre_stop.wrong")
        # 4. watcher and an already-open stream, then the marker from the controller
        watcher = subprocess.Popen(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python",
                                    a.candidate_ref, "-I", "-c", WATCH], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        watcher.stdin.write(json.dumps({"max_s": 600}) + "\n"); watcher.stdin.flush()
        streamer = subprocess.Popen(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python",
                                     a.candidate_ref, "-I", "-c", STREAM], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        streamer.stdin.write(json.dumps({"sid": up.get("sid") or "-", "tok": up.get("tok_a"), "max_s": 75}) + "\n")
        streamer.stdin.close()
        time.sleep(3)
        t_marker = time.time()
        docker("exec", ctl, "touch", "/run/prestop/pre_stop")
        rep["marker_at"] = t_marker
        confirmed, conf_last = edge_closed_barrier(3)
        rep["withdrawal_barrier"] = {"confirmed": confirmed, "last": conf_last}
        if not confirmed:
            rep["hold"] = "withdrawal not observed at the ingress: no release, no SIGTERM, no reopen"
            raise RuntimeError("withdrawal not confirmed; held")
        time.sleep(1)
        # 5. same job still running after withdrawal, then release
        post = pyin(a.candidate_ref, net, OBS, {"op": "job_now", "sid": up.get("sid") or "-", "tok": up.get("tok_a")})
        rep["job_after_withdrawal"] = post
        rel = a5.pyin_raw_post(a.candidate_ref, net)
        rep["provider_release"] = {k: rel.get(k) for k in ("released_at", "held")}
        o4 = pyin(a.candidate_ref, net, OBS, {"op": "wait_job", "sid": up.get("sid") or "-", "timeout": 300,
                                              "tok": up.get("tok_a")})
        rep["accepted_job"] = o4
        chk["job_done_after_release"] = o4["job"]["status"] == "done" and \
            o4["source"]["status"] in ("ready", "index_ready") and o4.get("t_done", 0) > (rel.get("released_at") or 9e18)
        sout, serr = streamer.communicate(timeout=150)
        try:
            sm = json.loads(sout.strip().splitlines()[-1])
        except Exception:
            sm = {"end": "no_output", "stderr": serr[-200:]}
        evs = sm.pop("events", [])
        t_closed = conf_last.get("t") or 9e18          # first request seen closed at the barrier
        sm.update({"events": len(evs), "invalid_events": len([e for e in evs if not e["valid"]]),
                   "valid_before_marker": len([e for e in evs if e["valid"] and e["t"] < t_marker]),
                   "valid_after_confirmed_closure": len([e for e in evs if e["valid"] and e["t"] > t_closed]),
                   "statuses": sorted({str(e["status"]) for e in evs}), "first": evs[:2], "last": evs[-2:],
                   "closure_confirmed_at": t_closed})
        rep["open_stream"] = sm
        rep["open_stream_closed_before_sigterm_s"] = None
        # the stream opened before the marker: headers and a valid event before the marker, valid
        # events after the confirmed closure, then the server ends it after `done` (not the client)
        chk["open_stream_served_through_withdrawal_and_ended_by_server"] = sm.get("status") == 200 and \
            sm.get("upstream") == "backend" and str(sm.get("content_type", "")).startswith("text/event-stream") and \
            sm.get("headers_at", 9e18) < t_marker and sm["valid_before_marker"] >= 1 and \
            sm["valid_after_confirmed_closure"] >= 1 and sm["invalid_events"] == 0 and \
            sm.get("end") == "server_end" and bool(evs) and evs[-1]["status"] == "done"
        # 6. SIGTERM
        t_term = time.time(); rep["sigterm_at"] = t_term
        rep["open_stream_closed_before_sigterm_s"] = round(t_term - sm.get("closed_at", 9e18), 3)
        chk["open_stream_closed_before_sigterm"] = sm.get("closed_at", 9e18) < t_term
        docker("kill", "--signal", "TERM", web)
        code = None
        for _ in range(450):
            st = inspect(web)["State"]
            if not st["Running"]:
                code = st["ExitCode"]; break
            time.sleep(0.1)
        lines = (lambda p: (p.stdout + p.stderr).splitlines())(sh(["docker", "logs", web], check=False))
        receipt = [l for l in lines if l.startswith("lifecycle drain_done")]
        rep["stop"] = {"seconds_to_exit": round(time.time() - t_term, 2), "exit_code": code,
                       "receipt": receipt[-1] if receipt else None}
        chk["clean_exit"] = code == 0 and bool(receipt) and "all_accounted=True" in receipt[-1]
        time.sleep(3)
        # 7. replacement on the same marker directory
        web2 = start_web(f"{run}_web2"); started.append(web2)
        rd = None
        for _ in range(150):
            p = sh(["docker", "exec", web2, "python", "-c",
                    "import urllib.request,json\ntry:\n r=urllib.request.urlopen('http://127.0.0.1:8080/ready',timeout=3);print(r.status, json.loads(r.read()).get('reason'))\n"
                    "except urllib.error.HTTPError as e:\n print(e.code, json.loads(e.read()).get('reason'))\nexcept Exception as e:\n print('none', type(e).__name__)"],
                   check=False)
            rd = p.stdout.strip()
            if rd.startswith("503") and "pre_stop" in rd:
                break
            time.sleep(1)
        rep["replacement_ready_direct"] = rd
        chk["replacement_starts_withdrawn_by_marker"] = bool(rd) and rd.startswith("503") and "pre_stop" in rd
        t_repl_seen = time.time()
        time.sleep(10)
        # 8. owner reopen, only when the replacement meets the criteria: /ready 503 with pre_stop as
        # its only reason, /health 200 on the candidate revision
        hc = sh(["docker", "exec", web2, "python", "-c",
                 "import urllib.request,json;r=urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=3);"
                 "print(r.status, json.loads(r.read()).get('revision'))"], check=False).stdout.strip()
        rep["replacement_health_direct"] = hc
        crit = bool(rd) and rd.split(" ", 1)[0] == "503" and rd.split(" ", 1)[1:] == ["pre_stop"] and \
            hc == f"200 {a.app_commit}"
        rep["reopen_criteria_met"] = crit
        chk["reopen_criteria_met_before_reopen"] = crit
        if not crit:
            raise RuntimeError("reopen criteria not met; marker kept")
        t_reopen = time.time(); rep["owner_reopen_at"] = t_reopen
        docker("exec", ctl, "rm", "-f", "/run/prestop/pre_stop")
        o6 = pyin(a.candidate_ref, net, EDGE_ONCE, {"path": "/health", "timeout": 30, "until": "upstream"})
        rep["after_reopen"] = o6["last"]
        time.sleep(1)
        watcher.stdin.write("stop\n"); watcher.stdin.flush()
        wout, werr = watcher.communicate(timeout=60); watcher = None
        w = json.loads(wout.strip().splitlines()[-1])
        new, keep = w["new"], w["keep"]
        fwd = lambda s: s.get("status") is not None and s.get("upstream") == "backend"
        ing503 = lambda s: s.get("status") == 503 and not s.get("upstream") and s.get("retry_after") == "5"
        first_out = next((s for s in new if s["t"] >= t_marker and ing503(s)), None)
        withdrawn_at = first_out["t"] if first_out else None
        first_back = next((s for s in new if s["t"] >= t_reopen and fwd(s)), None)
        reopened_at = first_back["t"] if first_back else None
        closed = [s for s in new if withdrawn_at and s["t"] >= withdrawn_at and (reopened_at is None or s["t"] < reopened_at)]
        closed_keep = [s for s in keep if withdrawn_at and s["t"] >= withdrawn_at and (reopened_at is None or s["t"] < reopened_at)]
        rep["watch"] = {"new_samples": len(new), "keep_samples": len(keep),
                        "withdrawal_delay_s": round(withdrawn_at - t_marker, 3) if withdrawn_at else None,
                        "reopen_delay_s": round(reopened_at - t_reopen, 3) if reopened_at else None,
                        "closed_window_s": round((reopened_at or time.time()) - (withdrawn_at or 0), 1) if withdrawn_at else None,
                        "closed_new": len(closed), "closed_keep": len(closed_keep),
                        "client_errors": [s for s in new + keep if s.get("error")][:10],
                        "forwarded_while_closed": [s for s in closed + closed_keep if fwd(s)][:10],
                        "non_503_while_closed": [s for s in closed + closed_keep if not ing503(s)][:10],
                        "sigterm_window_new": len([s for s in new if t_term <= s["t"] <= t_term + 5]),
                        "replacement_window_new": len([s for s in new if t_repl_seen <= s["t"] < t_reopen])}
        W = rep["watch"]
        chk["withdrawn_within_1s_of_marker"] = withdrawn_at is not None and W["withdrawal_delay_s"] < 1.0
        chk["job_still_running_after_withdrawal"] = post.get("status") in ("running", "processing") and \
            withdrawn_at is not None and post["t"] > withdrawn_at
        chk["closed_only_ingress_503"] = bool(closed) and not W["non_503_while_closed"]
        chk["no_client_connection_error"] = not W["client_errors"]
        ports = {s.get("local_port") for s in keep if not s.get("error")}
        rep["keepalive_local_ports"] = sorted(p for p in ports if p is not None)
        chk["keepalive_same_tcp_connection_across_stop"] = bool(closed_keep) and all(ing503(s) for s in closed_keep) and \
            any(s["t"] > t_term for s in closed_keep) and len(ports) == 1 and None not in ports
        chk["sigterm_window_sampled"] = W["sigterm_window_new"] >= 20
        # nothing is forwarded from the withdrawal until the owner removes the marker
        chk["stays_closed_on_replacement_until_owner"] = W["replacement_window_new"] >= 20 and \
            not [s for s in new + keep if withdrawn_at and withdrawn_at <= s["t"] < t_reopen and fwd(s)]
        chk["reopened_within_1s_of_owner"] = reopened_at is not None and W["reopen_delay_s"] < 1.0 and \
            rep["after_reopen"].get("status") == 200
        rep["one_image"] = {inspect(c)["Image"] for c in (web, web2)} == {cand_id}
        chk["one_candidate_image"] = rep["one_image"]
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        fails.append("stopped")
    finally:
        if watcher is not None:
            watcher.kill()
        try:
            streamer.kill()
        except Exception:
            pass
        for c in started:
            sh(["docker", "rm", "-f", c], check=False)
        sh(["docker", "network", "rm", net], check=False)
    rep["checks"] = chk
    fails += [k for k, v in chk.items() if not v]
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True, default=list))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails}, indent=1))


if __name__ == "__main__":
    main()
