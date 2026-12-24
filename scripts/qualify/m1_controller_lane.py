"""M1 controller qualification on real Docker (runner only, fake data): the commit's own
scripts/_lib.sh, restart.sh, stop.sh, health.sh and docker-compose.prod.yml, the pinned Caddy,
the selected backend image (by digest in the release workflow), a throwaway PostgreSQL and an
Ollama-compatible stub on the runner. Run by .github/workflows/deploy.yml before every deploy
(365-PD-003), and by scratch lanes. Never touches EC2, Cloudflare or production data.

deploy.sh itself is not run: its CI-provenance, pinned-checkout and signed-backup steps need
GitHub's main and an owner-signed manifest, and are covered by scripts/tests. The phases below
call the controller functions in deploy.sh's order, with the migration done once at setup.
--legacy-sha names the layout the release starts from (the previous main): without the
ingress it is the first cutover; with it, the run starts from the candidate behind the ingress.

Phases (a sampler classifies what answers on 127.0.0.1:8080 every 0.2 s throughout):
  legacy      : the base commit's compose file (backend publishes 8080) is running.
  unauthorized: the controller refuses the legacy topology; nothing changes.
  cutover     : authorized first cutover; the old roles stop, 8080 frees, backend without
                8080, then the ingress; reopen only after the receipts.
  routine     : marker, ingress closed, roles stopped and replaced, receipts, reopen.
  hold        : the worker is stopped after activation while an unrelated worker id keeps
                heartbeating: receipts not met, HOLD confirmed.
  incident    : the ingress is stopped while controlled: an incident is recorded, and the
                next withdrawal refuses; ingress-down refuses too.
  stop/restart: scripts/stop.sh leaves a HOLD; scripts/restart.sh reopens through the gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

DB = "m1ctl_test"


def sh(cmd, check=False, **kw):
    p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, **kw)
    if check and p.returncode:
        raise RuntimeError(f"{cmd!r} failed: {p.stderr[-800:]}")
    return p


def probe() -> str:
    p = sh(["curl", "-s", "-D", "-", "--max-time", "2", "http://127.0.0.1:8080/health"])
    out = p.stdout.replace("\r", "")
    if not out:
        return "unreachable"
    lines = out.split("\n")
    code = lines[0].split(" ")[1] if " " in lines[0] else ""
    low = out.lower()
    if code == "200" and "\nx-upstream: backend" in low:
        return "forwarded"
    if code == "503" and "x-upstream" not in low and "\nretry-after: 5" in low and '"error":"ingress_unavailable"' in out:
        return "closed"
    if code == "200" and "x-upstream" not in low:
        return "legacy"
    return "other:" + code


class Sampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.events, self.phase, self.stop_ = [], "setup", threading.Event()

    def run(self):
        last = None
        while not self.stop_.is_set():
            s = probe()
            if (self.phase, s) != last:
                self.events.append([round(time.time(), 2), self.phase, s])
                last = (self.phase, s)
            time.sleep(0.2)

    def seen(self, phase):  # states seen while a phase ran (a set; order is in self.events)
        return sorted({e[2] for e in self.events if e[1] == phase})


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--image", "--postgres-ref", "--app-sha", "--legacy-sha", "--workspace", "--out", "--stub", "--run-id"):
        ap.add_argument(k, required=True)
    # legacy: start from --legacy-sha's compose file (a layout without the ingress, first cutover);
    # candidate: start from this commit's own compose file behind the ingress.
    ap.add_argument("--start", required=True, choices=("legacy", "candidate"))
    # The registry reference of the image, recorded as on EC2 (receipts, pending record).
    ap.add_argument("--ref", default="local-build")
    a = ap.parse_args()
    ws = Path(a.workspace).resolve()
    img = sh(["docker", "image", "inspect", a.image, "--format", "{{.Id}} {{json .RepoDigests}}"]).stdout.strip()
    img_id, _, digests = img.partition(" ")
    rep: dict = {"ref": a.ref, "image_inspected": img, "image_id": img_id, "repo_digests": json.loads(digests or "null"),
                 "run_id": a.run_id,"record": "M1 controller qualification on real Docker (runner only, fake data)",
                 "not_a_claim_about": ["Cloudflare", "EC2", "production", "deploy.sh end to end"],
                 "app_sha": a.app_sha, "legacy_compose_from": a.legacy_sha,
                 "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    chk, logs = {}, {}
    env = {k: v for k, v in os.environ.items() if not k.startswith("MEMVID_")}
    env.update({"MEMVID_ENV_FILE": "/opt/memvid/env/.env", "MEMVID_DATA_DIR": "/opt/memvid/data",
                "MEMVID_MIGRATION_ENV_FILE": "/opt/memvid/env/migration.env", "MEMVID_BACKUP_DIR": "/opt/memvid/backups",
                "MEMVID_LOCK_FILE": "/opt/memvid/deploy.lock", "MEMVID_DEPLOY_RECEIPTS": "/opt/memvid/deploy-receipts.log",
                "MEMVID_HEALTH_TIMEOUT_SEC": "300", "MEMVID_REOPEN_TIMEOUT_SEC": "240",
                "APP_BUILD_SHA": a.app_sha, "BACKEND_IMAGE": f"memvid-backend:{a.app_sha}",
                "MEMVID_BACKEND_IMAGE": a.ref})
    compose = ["docker", "compose", "-f", str(ws / "docker-compose.prod.yml"), "--env-file", "/opt/memvid/env/.env"]

    def lib(name, body, extra_env=None):
        e = dict(env, **(extra_env or {}))
        script = f'set -euo pipefail\nsource "{ws}/scripts/_lib.sh"\n{body}\n'
        p = subprocess.run(["bash", "-c", script], cwd=ws, env=e, capture_output=True, text=True)
        logs[name] = (p.stdout + p.stderr)[-6000:]
        return p.returncode, p.stdout + p.stderr

    def script(name, path, extra_env=None):
        p = subprocess.run(["bash", str(ws / "scripts" / path)], cwd=ws, env=dict(env, **(extra_env or {})),
                           capture_output=True, text=True)
        logs[name] = (p.stdout + p.stderr)[-6000:]
        return p.returncode, p.stdout + p.stderr

    rep["role_images"] = {}

    def roles_seen(tag):  # the image ID each role runs, for the release gate's digest check
        rep["role_images"][tag] = {c: sh(["docker", "inspect", "--format", "{{.Image}}", c]).stdout.strip()
                                   for c in ("memvid_backend", "memvid_mindmap_worker")}

    marker = Path("/opt/memvid/data/prestop/pre_stop")
    incident = Path("/opt/memvid/data/prestop/incident")
    cut = Path("/opt/memvid/data/prestop/ingress_owns_8080")
    samp = Sampler()
    stub = None
    try:
        sh(["docker", "run", "-d", "--name", "m1ctl_db", "--network", "host", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
            "-e", f"POSTGRES_DB={DB}", "--tmpfs", "/var/lib/postgresql/data", a.postgres_ref], check=True)
        for _ in range(120):
            if sh(["docker", "exec", "m1ctl_db", "pg_isready", "-h", "127.0.0.1", "-U", "postgres", "-d", DB]).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        # The migration container is kept until its own identity and exit status are read.
        mig = sh(["docker", "run", "--name", "m1ctl_migration", "--network", "host", "-e", "SKIP_DOTENV=1", "-e",
                  f"TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/{DB}", "--entrypoint", "python", a.image,
                  "-m", "alembic", "upgrade", "head"])
        rep["migration_image"] = sh(["docker", "inspect", "--format", "{{.Image}}", "m1ctl_migration"]).stdout.strip()
        rep["migration_exit_code"] = sh(["docker", "inspect", "--format", "{{.State.ExitCode}}", "m1ctl_migration"]).stdout.strip()
        sh(["docker", "rm", "-f", "m1ctl_migration"])
        if mig.returncode or rep["migration_exit_code"] != "0":
            raise RuntimeError("migration failed: " + mig.stderr[-600:])
        stub = subprocess.Popen(["python3", "-I", a.stub], env=dict(os.environ, STUB_PORT="11434"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        db_url = f"postgresql://postgres@172.17.0.1:5432/{DB}"
        Path("/opt/memvid/env/.env").write_text("\n".join([
            f"DATABASE_URL={db_url}", "SUPABASE_URL=http://127.0.0.1:9", "SUPABASE_SECRET_KEY=dummy",
            "SUPABASE_STORAGE_BUCKET=dummy", "AUTH_SECRET=m1ctl-throwaway-" + os.urandom(8).hex(),
            "GEMINI_API_KEY=dummy", "FPT_AI_API_KEY=dummy", "ALEMBIC_PRODUCTION_HOST=dummy",
            "ALEMBIC_PRODUCTION_DB=dummy", "INGRESS_TRUSTED_PROXIES=192.0.2.0/24",
            "TRUSTED_PROXY_CIDRS=192.0.2.0/24,172.31.250.2/32", "SKIP_DOTENV=1", "LANG=C.UTF-8",
            "AUTH_PROTECT_APP_APIS=true", "HITL_ENABLED=off", "QUEUE_ENABLED=false", "LATE_CHUNKING=0",
            "EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2", "OLLAMA_HOST=http://172.17.0.1:11434",
            "GUIDED_WORKER_POLL_SECONDS=1", ""]))
        Path("/opt/memvid/env/migration.env").write_text("MIGRATION_DATABASE_URL=dummy-not-used\n")
        os.chmod("/opt/memvid/env/migration.env", 0o600)
        legacy_text = sh(["git", "-C", str(ws), "show", f"{a.legacy_sha}:docker-compose.prod.yml"], check=True).stdout
        # The release workflow qualifies both starts on every release. In both, the roles that run
        # before the first controlled change are this same candidate image, not the artifact that
        # was deployed before (reported as preexisting_roles_image).
        start_from = a.start
        if start_from == "legacy" and "\n  ingress:\n" in legacy_text:
            raise RuntimeError(f"--start legacy needs a layout without the ingress; {a.legacy_sha} has it")
        rep["start_from"] = start_from
        rep["preexisting_roles_image"] = "candidate"
        if start_from == "legacy":
            # legacy layout: the base commit's compose file in the same project directory
            legacy = ws / "docker-compose.legacy-scratch.yml"
            legacy.write_text(sh(["git", "-C", str(ws), "show", f"{a.legacy_sha}:docker-compose.prod.yml"], check=True).stdout)
            lc = ["docker", "compose", "-f", str(legacy), "--env-file", "/opt/memvid/env/.env"]
            proj = json.loads(sh(lc + ["config", "--format", "json"], check=True, env=env).stdout)["name"]
            rep["compose_project"] = proj
            for svc in ("backend", "mindmap-worker"):   # the base layout builds; reuse the one image instead
                sh(["docker", "tag", a.image, f"{proj}-{svc}"], check=True)
            r = sh(lc + ["up", "-d", "--no-build", "backend", "mindmap-worker"], env=env)
            rep["legacy_up_exit"] = r.returncode
            if r.returncode:
                raise RuntimeError("legacy up failed: " + r.stderr[-600:])
            samp.start()
            for _ in range(200):
                if probe() == "legacy":
                    break
                time.sleep(2)
            chk["legacy_serving_8080"] = probe() == "legacy"
            time.sleep(20)
            rep["legacy_roles_before_cutover"] = {c: sh(["docker", "inspect", "--format",
                "{{json .State}} restarts={{.RestartCount}} stop_timeout={{.Config.StopTimeout}} signal={{.Config.StopSignal}}", c]).stdout.strip()
                for c in ("memvid_backend", "memvid_mindmap_worker")}
            rep["projects"] = sh(["docker", "ps", "--format", "{{.Names}} {{.Label \"com.docker.compose.project\"}} {{.Ports}}"]).stdout.split("\n")

            samp.phase = "unauthorized"
            rc, out = lib("unauthorized", "withdraw_before_mutation")
            chk["unauthorized_refused"] = rc != 0 and "first cutover is not authorized" in out
            chk["unauthorized_nothing_changed"] = not marker.exists() and probe() == "legacy"

            samp.phase = "cutover"
            with open("/opt/memvid/env/.env", "a") as f:
                f.write("MEMVID_INGRESS_FIRST_CUTOVER=1\n")
            t0 = time.time()
            rc, out = lib("cutover", f"""
    trap 'rc=$?; [ $rc -ne 0 ] && hold_after_failure; exit $rc' EXIT
    withdraw_before_mutation
    echo "TOPOLOGY_AFTER_STOP=$(ingress_topology)"
    activate_replacement
    "{ws}/scripts/health.sh"
    reopen_traffic
    record_receipt scratch-cutover
    controller_done
    """)
            rep["cutover_seconds"] = round(time.time() - t0, 1)
            rep["roles_after_cutover_stop"] = {c: sh(["docker", "inspect", "--format",
                "{{json .State}} restarts={{.RestartCount}}", c]).stdout.strip() for c in ("memvid_backend", "memvid_mindmap_worker")}
            p_ = sh(["docker", "logs", "--tail", "60", "memvid_mindmap_worker"]); rep["worker_log_after_cutover"] = (p_.stdout + p_.stderr)[-4000:]
            if "8080 now belongs to the ingress" not in out:
                raise RuntimeError("cutover did not complete; later phases would only cascade")
            chk["cutover_ok"] = rc == 0 and "8080 now belongs to the ingress" in out
            chk["cutover_recorded"] = cut.exists() and not marker.exists()
            chk["cutover_ingress_owns_8080"] = bool(sh(["docker", "port", "memvid_ingress", "8080/tcp"]).stdout.strip()) \
                and not sh(["docker", "port", "memvid_backend", "8080/tcp"]).stdout.strip()
            chk["cutover_forwarding"] = probe() == "forwarded"
            chk["cutover_no_unknown_answers"] = set(samp.seen("cutover")) <= {"legacy", "unreachable", "closed", "forwarded"}

        else:
            cut.write_text(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "\n")
            samp.start()
            r = sh(compose + ["up", "-d"], env=env)
            rep["candidate_up_exit"] = r.returncode
            if r.returncode:
                raise RuntimeError("candidate up failed: " + r.stderr[-600:])
            for _ in range(200):
                if probe() == "forwarded":
                    break
                time.sleep(2)
            chk["candidate_serving_through_ingress"] = probe() == "forwarded"
            sh(["bash", "-c", f'printf "%s scratch-start %s ref={a.ref} image=%s\\n" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "{a.app_sha}" "$(docker inspect --format "{{{{.Image}}}}" memvid_backend)" >>/opt/memvid/deploy-receipts.log'])
            rep["cutover_seconds"] = None
        roles_seen("after_start")
        samp.phase = "routine"
        rc, out = lib("routine", f"""
trap 'rc=$?; [ $rc -ne 0 ] && hold_after_failure; exit $rc' EXIT
withdraw_before_mutation
activate_replacement
"{ws}/scripts/health.sh"
reopen_traffic
record_receipt scratch-routine
controller_done
""")
        chk["routine_ok"] = rc == 0 and "ingress closed" in out and "reopen receipts met" in out
        chk["routine_no_pending_records"] = not Path("/opt/memvid/data/prestop/records_pending").exists()
        chk["routine_old_roles_exited_0"] = "not a graceful drain" not in out
        chk["routine_only_closed_or_forwarded"] = set(samp.seen("routine")) <= {"closed", "forwarded"}
        chk["routine_forwarding"] = probe() == "forwarded"

        # Personal Dot 6468831704: incomplete states, a missing handover record, interrupted records
        # and a worker on another image are refused with nothing changed, on real Docker.
        # Accepted work across a controlled change (Personal Dot 6474082355): an owner upload is
        # accepted through the ingress and held mid-flight at the test provider; the controller
        # then withdraws, stops, replaces and reopens, gracefully. Recorded and required:
        # - provider calls, append-only by id, at each point: before the stop, after the stop,
        #   after the replacement started, after the reopen, and 10 s after the provider is
        #   released; the only non-warm-up call in the whole phase is the one the job made;
        # - authorized 200 readbacks of the exact job and source: the job `interrupted`, the
        #   source `index_ready` (the held call is the summary after indexing);
        # - the staged input at its original path with the same SHA-256;
        # - the job's own reservation before and after, the owner's quota before the upload,
        #   while held and after, the usage events for that job (no charge), then the maintenance
        #   sweep run at a time past the lease: the reservation `expired`, the quota back.
        # A non-graceful stop fails this phase (accepted_work_graceful); it is recorded and only
        # then reconciled so the later phases can run. Thread mode only: not RQ, Guided V3 or
        # checkpoints, and no schema change.
        samp.phase = "accepted_work"
        acc = rep["accepted_work"] = {}
        stub.terminate(); stub.wait(10)
        stub = subprocess.Popen(["python3", "-I", a.stub], env=dict(os.environ, STUB_PORT="11434", STUB_HOLD="1"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)

        def api(method, path, token=None, body=None, files=None, base="http://127.0.0.1:8080"):
            import urllib.request, urllib.error
            h, data = {}, None
            if token:
                h["Authorization"] = "Bearer " + token
            if body is not None:
                data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
            if files is not None:
                bnd = "----m1qualify" + os.urandom(4).hex(); name, content = files
                data = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                        f"Content-Type: text/plain\r\n\r\n").encode() + content.encode() + f"\r\n--{bnd}--\r\n".encode()
                h["Content-Type"] = f"multipart/form-data; boundary={bnd}"
            req = urllib.request.Request(base + path, data=data, method=method, headers=h)
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    code, text = r.status, r.read().decode()
            except urllib.error.HTTPError as e:
                code, text = e.code, e.read().decode()
            except Exception as e:
                return None, {"error": type(e).__name__}
            try:
                return code, json.loads(text)
            except Exception:
                return code, None

        def stub_log():
            return (api("GET", "/__stub/stats", base="http://127.0.0.1:11434")[1] or {}).get("log", [])

        def calls(log_):
            return [{"id": e.get("id"), "warmup": e.get("warmup"), "held": bool(e.get("held_at"))} for e in log_]

        def staged():
            out_ = {}
            for p_ in Path("/opt/memvid/data/input_docs").rglob("*"):
                if p_.is_file():
                    out_[str(p_)] = hashlib.sha256(p_.read_bytes()).hexdigest()
            return out_

        def psql(sql):
            return sh(["docker", "exec", "m1ctl_db", "psql", "-U", "postgres", "-d", DB, "-tAc", sql]).stdout.strip().splitlines()

        def quota(tok_):
            c_, j_ = api("GET", "/usage/me", token=tok_)
            return {"http": c_, "used": (j_ or {}).get("used"), "reserved": (j_ or {}).get("reserved")}

        topics = ["volcanic soil minerals", "medieval trade routes", "photosynthesis in algae",
                  "binary search trees", "ocean tide prediction", "baroque violin making",
                  "glacier retreat measurement", "railway signal timing", "honeybee navigation",
                  "solar panel efficiency"]
        # The second upload has its own subjects, so the two documents never tie in a search.
        topics_k = ["coral reef bleaching", "printing press history", "lithium battery chemistry",
                    "desert irrigation canals", "chess opening theory", "wind turbine blades",
                    "migratory bird routes", "concrete curing time", "tea leaf fermentation",
                    "satellite orbit decay"]

        def doc_text(tag, subjects):
            # Distinct passages, each with its own marker word, so a search can be checked
            # against the exact passage it should find.
            marks = {t: f"mk{tag}{i:02d}{os.urandom(3).hex()}" for i, t in enumerate(subjects)}
            body = "\n\n".join(
                f"Passage about {t}. The marker word for this passage is {m}. " + (
                    f"This passage explains {t} in plain terms, with {t} as its only subject. " * 12)
                for t, m in marks.items())
            return body + "\nEnd.", marks

        def search(tok_, q_):
            c_, j_ = api("POST", "/api/search", token=tok_, body={"query": q_, "top_k": 3})
            rs = (j_ or {}).get("results") or []
            return {"http": c_, "results": [{"document_id": r_.get("document_id"), "chunk_id": r_.get("chunk_id"),
                                             "score": r_.get("score"), "text_head": (r_.get("text") or "")[:120]}
                                            for r_ in rs],
                    "texts": [r_.get("text") or "" for r_ in rs]}

        def search_ok(res_, sid_, mark_):
            return res_["http"] == 200 and bool(res_["results"]) and res_["results"][0]["document_id"] == sid_ \
                and mark_ in res_["texts"][0]

        pw = "qualify-" + os.urandom(6).hex()
        c_reg, j_reg = api("POST", "/auth/register", body={"email": f"owner-{a.run_id}@example.invalid", "password": pw})
        tok = (j_reg or {}).get("token")
        acc["quota_before_upload"] = quota(tok)
        staged_before = staged()
        c_up, j_up = api("POST", "/api/documents/upload", token=tok,
                         files=(f"qualify-{a.run_id}.txt", (aw_doc := doc_text("a", topics))[0]))
        sid = (j_up or {}).get("document_id") or (j_up or {}).get("source_id") or (j_up or {}).get("id")
        acc.update({"register": c_reg, "upload": c_up, "dispatch_state": (j_up or {}).get("dispatch_state"), "sid": sid})
        job_before = None
        for _ in range(120):
            c_jb, job_before = api("GET", f"/api/jobs/{sid}", token=tok)
            if any(e.get("held_at") for e in stub_log()) and (job_before or {}).get("status") == "running":
                break
            time.sleep(1)
        staged_new = {k: v for k, v in staged().items() if k not in staged_before}
        acc["staged_input"] = staged_new
        acc["job_before_stop"] = {"http": c_jb, "status": (job_before or {}).get("status")}
        acc["quota_while_held"] = quota(tok)
        res_sql = (f"SELECT id, status, reserved_tokens, expires_at FROM usage_reservations "
                   f"WHERE job_id = '{sid}' ORDER BY created_at")
        ev_sql = f"SELECT count(*) FROM usage_events WHERE job_id = '{sid}'"
        acc["reservation_before"] = psql(res_sql)
        acc["usage_events_before"] = psql(ev_sql)
        acc["provider_before_stop"] = calls(stub_log())
        aw_topic = topics[3]; aw_mark = aw_doc[1][aw_topic]
        aw_q = f"Passage about {aw_topic}. The marker word for this passage is {aw_mark}."
        s_before = search(tok, aw_q)
        acc["search_before_stop"] = {k: v for k, v in s_before.items() if k != "texts"}
        acc["provider_after_search"] = calls(stub_log())
        hook = 'curl -s http://127.0.0.1:11434/__stub/stats > /opt/memvid/aw_{0}.json'
        rc, out = lib("accepted_work_change", f"""
trap 'rc=$?; [ $rc -ne 0 ] && hold_after_failure; exit $rc' EXIT
withdraw_before_mutation
{hook.format("after_stop")}
activate_replacement
{hook.format("after_start")}
"{ws}/scripts/health.sh"
reopen_traffic
{hook.format("after_reopen")}
record_receipt scratch-accepted-work
controller_done
""")
        for k in ("after_stop", "after_start", "after_reopen"):
            f_ = Path(f"/opt/memvid/aw_{k}.json")
            acc[f"provider_{k}"] = calls(json.loads(f_.read_text()).get("log", [])) if f_.exists() else None
        acc["controller_rc"] = rc
        acc["controller_stop_lines"] = [l for l in out.splitlines() if "stopping the old roles" in l or "graceful" in l or "UNCLEAN" in l][-6:]
        graceful = rc == 0 and "not a graceful drain" not in out and "UNCLEAN" not in out
        acc["outcome"] = "graceful" if graceful else "not graceful"
        unclean_aw = Path("/opt/memvid/data/prestop/unclean_stop")
        if not graceful and unclean_aw.exists():
            acc["unclean_stop_record"] = unclean_aw.read_text()     # kept before any acknowledgement
            evs = [l.split()[2] for l in unclean_aw.read_text().splitlines() if l.strip()]
            with open("/opt/memvid/data/prestop/reconciled_stops", "a") as f:
                f.write("".join(e + "\n" for e in evs))
            unclean_aw.unlink()
            acc["restart_after_reconcile_rc"] = script("accepted_work_restart", "restart.sh")[0]
        job_after = src_after = None
        for _ in range(60):
            c_ja, job_after = api("GET", f"/api/jobs/{sid}", token=tok)
            c_sa, src_after = api("GET", f"/sources/{sid}/status", token=tok)
            if (job_after or {}).get("status") not in (None, "queued", "pending", "running"):
                break
            time.sleep(2)
        acc["job_after"] = {"http": c_ja, "status": (job_after or {}).get("status"),
                            "error_code": (job_after or {}).get("error_code"), "current_node": (job_after or {}).get("current_node")}
        acc["source_after"] = {"http": c_sa, "status": (src_after or {}).get("status")}
        acc["quota_after_reopen"] = quota(tok)
        s_after = search(tok, aw_q)
        acc["search_after_reopen"] = {k: v for k, v in s_after.items() if k != "texts"}
        c_o, j_o = api("POST", "/auth/register", body={"email": f"other-{a.run_id}@example.invalid", "password": pw + "x"})
        s_other = search((j_o or {}).get("token"), aw_q)
        acc["search_other_owner"] = {"register": c_o, **{k: v for k, v in s_other.items() if k != "texts"}}
        api("POST", "/__stub/release", base="http://127.0.0.1:11434")
        time.sleep(10)                                   # a replay would call the provider here
        acc["provider_final"] = calls(stub_log())
        acc["staged_after"] = {k: staged().get(k) for k in staged_new}
        acc["reservation_after_reopen"] = psql(res_sql)
        acc["usage_events_after"] = psql(ev_sql)
        # The maintenance sweep at a time past the lease, on this throwaway database.
        sweep = sh(compose + ["exec", "-T", "backend", "python", "-I", "-c",
                              "import sys; sys.path.insert(0, '/app'); from datetime import datetime, timedelta, timezone; "
                              "from app.domains.usage.metering import reconcile_stale_reservations as r; "
                              "print(r(now=datetime.now(timezone.utc) + timedelta(seconds=901)))"], env=env)
        acc["sweep"] = {"rc": sweep.returncode, "expired": sweep.stdout.strip()[-20:]}
        acc["reservation_after_sweep"] = psql(res_sql)
        acc["quota_after_sweep"] = quota(tok)
        acc["usage_events_after_sweep"] = psql(ev_sql)

        def non_warmup(cs):
            return [c_ for c_ in (cs or []) if not c_["warmup"]]
        nw_final = non_warmup(acc["provider_final"])
        ids = [c_["id"] for c_ in acc["provider_final"]]
        res_b = [r_.split("|") for r_ in acc["reservation_before"]]
        res_a = [r_.split("|") for r_ in acc["reservation_after_reopen"]]
        res_s = [r_.split("|") for r_ in acc["reservation_after_sweep"]]
        qb, qh, qa, qs = (acc[k] for k in ("quota_before_upload", "quota_while_held", "quota_after_reopen", "quota_after_sweep"))
        chk["accepted_upload_forwarded"] = c_reg in (200, 201) and c_up in (200, 201, 202) and bool(sid)
        chk["accepted_work_mid_flight"] = c_jb == 200 and acc["job_before_stop"]["status"] == "running" \
            and len(non_warmup(acc["provider_before_stop"])) == 1 and non_warmup(acc["provider_before_stop"])[0]["held"]
        chk["accepted_work_graceful"] = graceful and probe() == "forwarded"
        chk["accepted_job_interrupted"] = c_ja == 200 and acc["job_after"]["status"] == "interrupted"
        chk["accepted_source_index_ready"] = c_sa == 200 and acc["source_after"]["status"] == "index_ready"
        chk["accepted_no_replay"] = ids == sorted(ids) and len(nw_final) == 1 \
            and all(acc[k] is not None and non_warmup(acc[k]) == non_warmup(acc["provider_before_stop"])
                    for k in ("provider_after_stop", "provider_after_start", "provider_after_reopen")) \
            and nw_final[0]["id"] == non_warmup(acc["provider_before_stop"])[0]["id"]
        chk["accepted_staged_input_same"] = len(staged_new) == 1 and acc["staged_after"] == staged_new
        chk["accepted_reservation_held_for_lease"] = len(res_b) == 1 and len(res_a) == 1 and res_b[0][0] == res_a[0][0] \
            and res_b[0][1] == res_a[0][1] == "reserved" and res_b[0][3] == res_a[0][3]
        chk["accepted_no_charge"] = acc["usage_events_before"] == acc["usage_events_after"] == acc["usage_events_after_sweep"] == ["0"]
        chk["accepted_quota_held_then_restored"] = all(q_["http"] == 200 for q_ in (qb, qh, qa, qs)) \
            and qh["reserved"] > qb["reserved"] and qa["reserved"] == qh["reserved"] \
            and qs["reserved"] == qb["reserved"] and qs["used"] == qb["used"]
        chk["accepted_search_no_provider_call"] = acc["provider_after_search"] == acc["provider_before_stop"]
        chk["accepted_index_found_before"] = search_ok(s_before, sid, aw_mark)
        chk["accepted_index_same_after_restart"] = search_ok(s_after, sid, aw_mark) \
            and acc["search_after_reopen"]["results"] == acc["search_before_stop"]["results"]
        chk["accepted_index_owner_scoped"] = c_o in (200, 201) and s_other["http"] == 200 and s_other["results"] == []
        chk["accepted_sweep_expired_it"] = acc["sweep"]["rc"] == 0 and len(res_s) == 1 and res_s[0][0] == res_b[0][0] \
            and res_s[0][1] == "expired"
        # Accepted work across a forced stop: the same, but the web is killed (SIGKILL) as the
        # controller stops it. Required: the controller holds and records the unclean stop, a
        # restart is refused until the owner acknowledges it, then the job reads `interrupted`
        # (startup marks active jobs), the provider call is not replayed, the staged input and
        # the index survive (the same search finds the passage), the reservation is held and
        # then swept, nothing is charged, and traffic was only closed or forwarded.
        samp.phase = "accepted_unclean"
        acu = rep["accepted_unclean"] = {}
        stub.terminate(); stub.wait(10)
        stub = subprocess.Popen(["python3", "-I", a.stub], env=dict(os.environ, STUB_PORT="11434", STUB_HOLD="1"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        unclean_f = Path("/opt/memvid/data/prestop/unclean_stop")
        acu["unclean_before"] = unclean_f.exists()
        acu["quota_before_upload"] = quota(tok)
        staged_before2 = staged()
        c_up2, j_up2 = api("POST", "/api/documents/upload", token=tok,
                           files=(f"qualify-{a.run_id}-k.txt", (ku_doc := doc_text("k", topics_k))[0]))
        sid2 = (j_up2 or {}).get("document_id") or (j_up2 or {}).get("source_id") or (j_up2 or {}).get("id")
        acu.update({"upload": c_up2, "sid": sid2})
        job_b2 = None
        for _ in range(120):
            c_jb2, job_b2 = api("GET", f"/api/jobs/{sid2}", token=tok)
            if any(e.get("held_at") for e in stub_log()) and (job_b2 or {}).get("status") == "running":
                break
            time.sleep(1)
        staged_new2 = {k: v for k, v in staged().items() if k not in staged_before2}
        acu["staged_input"] = staged_new2
        acu["job_before_stop"] = {"http": c_jb2, "status": (job_b2 or {}).get("status")}
        acu["quota_while_held"] = quota(tok)
        res_sql2 = (f"SELECT id, status, reserved_tokens, expires_at FROM usage_reservations "
                    f"WHERE job_id = '{sid2}' ORDER BY created_at")
        ev_sql2 = f"SELECT count(*) FROM usage_events WHERE job_id = '{sid2}'"
        acu["reservation_before"] = psql(res_sql2)
        acu["usage_events_before"] = psql(ev_sql2)
        acu["provider_before_stop"] = calls(stub_log())
        ku_topic = topics_k[6]; ku_mark = ku_doc[1][ku_topic]
        ku_q = f"Passage about {ku_topic}. The marker word for this passage is {ku_mark}."
        ks_before = search(tok, ku_q)
        acu["search_before_stop"] = {k: v for k, v in ks_before.items() if k != "texts"}
        acu["backend_id_before"] = sh(["docker", "inspect", "--format", "{{.Id}}", "memvid_backend"]).stdout.strip()
        rc, out = lib("accepted_unclean_change", f"""
trap 'rc=$?; [ $rc -ne 0 ] && hold_after_failure; exit $rc' EXIT
( for i in $(seq 1 1200); do [ -f "$DATA_DIR/prestop/stop_intent" ] && break; sleep 0.05; done
  docker kill -s KILL memvid_backend >/dev/null 2>&1 ) &
withdraw_before_mutation
activate_replacement
"{ws}/scripts/health.sh"
reopen_traffic
record_receipt scratch-accepted-unclean
controller_done
""")
        acu["controller_rc"] = rc
        acu["controller_lines"] = [l for l in out.splitlines() if "UNCLEAN" in l or "graceful" in l or "nothing migrated" in l][-6:]
        acu["backend_exit_code"] = sh(["docker", "inspect", "--format", "{{.State.ExitCode}}", "memvid_backend"]).stdout.strip()
        acu["unclean_stop_record"] = unclean_f.read_text() if unclean_f.exists() else ""
        acu["ingress_after_hold"] = probe()
        acu["provider_after_hold"] = calls(stub_log())
        rc_r, out_r = script("accepted_unclean_restart_refused", "restart.sh")
        acu["restart_refused_rc"] = rc_r
        acu["ingress_at_refusal"] = probe()
        refused = rc_r != 0 and "unclean stop is recorded" in out_r and acu["ingress_at_refusal"] == "closed"
        # The owner's acknowledgement (checklist, Unclean stop), then a restart.
        evs2 = [l.split()[2] for l in acu["unclean_stop_record"].splitlines() if l.strip()]
        with open("/opt/memvid/data/prestop/reconciled_stops", "a") as f:
            f.write("".join(e + "\n" for e in evs2))
        unclean_f.unlink(missing_ok=True)
        rc_a, out_a = script("accepted_unclean_restart", "restart.sh")
        acu["restart_rc"] = rc_a
        acu["provider_after_restart"] = calls(stub_log())
        job_a2 = src_a2 = None
        for _ in range(60):
            c_ja2, job_a2 = api("GET", f"/api/jobs/{sid2}", token=tok)
            c_sa2, src_a2 = api("GET", f"/sources/{sid2}/status", token=tok)
            if (job_a2 or {}).get("status") not in (None, "queued", "pending", "running"):
                break
            time.sleep(2)
        acu["job_after"] = {"http": c_ja2, "status": (job_a2 or {}).get("status"),
                            "error_code": (job_a2 or {}).get("error_code")}
        acu["source_after"] = {"http": c_sa2, "status": (src_a2 or {}).get("status")}
        acu["quota_after_restart"] = quota(tok)
        ks_after = search(tok, ku_q)
        acu["search_after_restart"] = {k: v for k, v in ks_after.items() if k != "texts"}
        api("POST", "/__stub/release", base="http://127.0.0.1:11434")
        time.sleep(10)
        acu["provider_final"] = calls(stub_log())
        acu["staged_after"] = {k: staged().get(k) for k in staged_new2}
        acu["reservation_after_restart"] = psql(res_sql2)
        acu["usage_events_after"] = psql(ev_sql2)
        sweep2 = sh(compose + ["exec", "-T", "backend", "python", "-I", "-c",
                               "import sys; sys.path.insert(0, '/app'); from datetime import datetime, timedelta, timezone; "
                               "from app.domains.usage.metering import reconcile_stale_reservations as r; "
                               "print(r(now=datetime.now(timezone.utc) + timedelta(seconds=901)))"], env=env)
        acu["sweep"] = {"rc": sweep2.returncode, "expired": sweep2.stdout.strip()[-20:]}
        acu["reservation_after_sweep"] = psql(res_sql2)
        acu["quota_after_sweep"] = quota(tok)
        acu["usage_events_after_sweep"] = psql(ev_sql2)
        nw2 = non_warmup(acu["provider_before_stop"])
        nwf2 = non_warmup(acu["provider_final"])
        ids2 = [c_["id"] for c_ in acu["provider_final"]]
        rb2 = [r_.split("|") for r_ in acu["reservation_before"]]
        ra2 = [r_.split("|") for r_ in acu["reservation_after_restart"]]
        rs2 = [r_.split("|") for r_ in acu["reservation_after_sweep"]]
        qb2, qh2, qa2, qs2 = (acu[k] for k in ("quota_before_upload", "quota_while_held", "quota_after_restart", "quota_after_sweep"))
        chk["unclean_work_mid_flight"] = c_up2 in (200, 201, 202) and bool(sid2) and not acu["unclean_before"] \
            and c_jb2 == 200 and acu["job_before_stop"]["status"] == "running" and len(nw2) == 1 and nw2[0]["held"]
        chk["unclean_work_held_and_recorded"] = rc != 0 and acu["backend_exit_code"] == "137" \
            and acu["unclean_stop_record"].count("\n") == 1 \
            and acu["unclean_stop_record"].split()[1] == "memvid_backend" and bool(acu["backend_id_before"]) \
            and acu["unclean_stop_record"].split()[2].startswith(acu["backend_id_before"] + "@") \
            and "exit code 137" in acu["unclean_stop_record"] and acu["ingress_after_hold"] == "closed"
        chk["unclean_work_restart_refused"] = refused
        chk["unclean_work_reopened_after_ack"] = rc_a == 0 and probe() == "forwarded"
        chk["unclean_job_interrupted"] = c_ja2 == 200 and acu["job_after"]["status"] == "interrupted"
        chk["unclean_no_replay"] = ids2 == sorted(ids2) and len(nwf2) == 1 and nwf2[0]["id"] == nw2[0]["id"] \
            and all(non_warmup(acu[k]) == nw2 for k in ("provider_after_hold", "provider_after_restart"))
        chk["unclean_staged_input_same"] = len(staged_new2) == 1 and acu["staged_after"] == staged_new2
        chk["unclean_index_found_before"] = search_ok(ks_before, sid2, ku_mark)   # the precondition, on its own
        chk["unclean_index_same_after_restart"] = search_ok(ks_after, sid2, ku_mark) \
            and acu["search_after_restart"]["results"] == acu["search_before_stop"]["results"]
        chk["unclean_reservation_held_then_swept"] = len(rb2) == 1 and len(ra2) == 1 and len(rs2) == 1 \
            and rb2[0][0] == ra2[0][0] == rs2[0][0] and rb2[0][1] == ra2[0][1] == "reserved" and rb2[0][3] == ra2[0][3] \
            and acu["sweep"]["rc"] == 0 and rs2[0][1] == "expired"
        chk["unclean_no_charge"] = acu["usage_events_before"] == acu["usage_events_after"] == acu["usage_events_after_sweep"] == ["0"]
        chk["unclean_quota_held_then_restored"] = all(q_["http"] == 200 for q_ in (qb2, qh2, qa2, qs2)) \
            and qh2["reserved"] > qb2["reserved"] and qh2["reserved"] == int(rb2[0][2]) + qb2["reserved"] \
            and qa2["reserved"] == qh2["reserved"] and qs2["reserved"] == qb2["reserved"] and qs2["used"] == qb2["used"]
        chk["unclean_only_closed_or_forwarded"] = set(samp.seen("accepted_unclean")) <= {"closed", "forwarded"}
        stub.terminate(); stub.wait(10)
        stub = subprocess.Popen(["python3", "-I", a.stub], env=dict(os.environ, STUB_PORT="11434"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)

        # An upload cut after its FAISS append and before its chunk rows are committed. A test
        # session holds an exclusive lock on document_chunks, so the ingest waits in EmbedAndIndex
        # at replace_chunks (delete, then insert), after the FAISS append reached the disk. The
        # cut point is checked BEFORE the signal: the lock held only by the test, one waiting
        # statement and it is that delete, the target document the only one processing, the
        # FAISS file grown, the job running, no usage event and no provider call since the upload.
        # If any of it is missing the phase records NOT EXERCISED, sends no signal and fails.
        # Otherwise the web process is killed from the host (as an OOM kill would; not the
        # controller's path), Docker restarts it (restart: unless-stopped) and restart.sh runs.
        # The lock is always released. This is not a test of a cut before any indexing.
        samp.phase = "cut_mid_index"
        cmi = rep["cut_mid_index"] = {}
        bi_topics = ["harbour crane logistics", "maple syrup grading", "bridge cable inspection",
                     "seed bank storage", "radio telescope arrays"]
        bi_marks = {t: f"mkb{i:02d}{os.urandom(3).hex()}" for i, t in enumerate(bi_topics)}
        bi_text = "\n\n".join(f"Passage about {t}. The marker word for this passage is {m}. "
                               + f"This passage explains {t} in plain terms. " * 8 for t, m in bi_marks.items()) + "\nEnd."
        bi_q = f"Passage about {bi_topics[2]}. The marker word for this passage is {bi_marks[bi_topics[2]]}."
        idx_files = lambda: {p_.name: (p_.stat().st_size, p_.stat().st_mtime) for p_ in Path("/opt/memvid/data/index").glob("*") if p_.is_file()}
        cmi["index_files_before"] = idx_files()
        cmi["quota_before_upload"] = quota(tok)
        cmi["provider_before_upload"] = calls(stub_log())
        staged_before3 = staged()
        cmi["prerequisite_met"] = False
        cmi["kill_rc"] = None
        locker = subprocess.Popen(["docker", "exec", "-i", "m1ctl_db", "psql", "-U", "postgres", "-d", DB, "-tAq"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        sid3 = None
        try:
            locker.stdin.write("BEGIN; LOCK TABLE document_chunks IN ACCESS EXCLUSIVE MODE; "
                               "SELECT 'locked ' || pg_backend_pid();\n"); locker.stdin.flush()
            lk = locker.stdout.readline().strip().split()
            cmi["lock_taken"] = len(lk) == 2 and lk[0] == "locked"
            lock_pid = lk[1] if cmi["lock_taken"] else ""
            up3 = {}
            th3 = threading.Thread(target=lambda: up3.update(zip(("code", "body"), api(
                "POST", "/api/documents/upload", token=tok, files=(f"qualify-{a.run_id}-b.txt", bi_text)))), daemon=True)
            th3.start()
            waiters = []
            for _ in range(600):
                waiters = psql(f"SELECT pid || '|' || left(query, 90) FROM pg_stat_activity WHERE datname = '{DB}' "
                               "AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()")
                if waiters and not th3.is_alive():
                    break
                time.sleep(0.2)
            c_up3, j_up3 = up3.get("code"), up3.get("body")
            sid3 = (j_up3 or {}).get("document_id") or (j_up3 or {}).get("source_id") or (j_up3 or {}).get("id")
            cmi.update({"upload": c_up3, "sid": sid3, "waiting_statements": waiters})
            cmi["lock_holders"] = psql("SELECT l.pid || '|' || l.mode FROM pg_locks l JOIN pg_class c ON c.oid = l.relation "
                                       "WHERE c.relname = 'document_chunks' AND l.granted")
            c_jb3, job_b3 = api("GET", f"/api/jobs/{sid3}", token=tok)
            cmi["job_at_cut"] = {"http": c_jb3, "status": (job_b3 or {}).get("status")}
            doc_sql3 = f"SELECT status, metadata_json->>'ingest_status' FROM documents WHERE id = '{sid3}'"
            chunks_sql3 = f"SELECT count(*) FROM document_chunks WHERE document_id = '{sid3}'"
            cmi["document_at_cut"] = psql(doc_sql3)
            cmi["documents_processing"] = psql("SELECT id FROM documents WHERE metadata_json->>'ingest_status' = 'processing'")
            res_sql3 = (f"SELECT id, status, reserved_tokens, expires_at FROM usage_reservations "
                        f"WHERE job_id = '{sid3}' ORDER BY created_at")
            ev_sql3 = f"SELECT count(*) FROM usage_events WHERE job_id = '{sid3}'"
            cmi["reservation_at_cut"] = psql(res_sql3)
            cmi["usage_events_at_cut"] = psql(ev_sql3)
            cmi["provider_at_cut"] = calls(stub_log())
            cmi["index_files_at_cut"] = idx_files()
            staged_new3 = {k: v for k, v in staged().items() if k not in staged_before3}
            cmi["staged_input"] = staged_new3
            fb = cmi["index_files_before"].get("index.faiss"); fc = cmi["index_files_at_cut"].get("index.faiss")
            w_ = [x_.split("|", 1) for x_ in waiters]
            cmi["prerequisite"] = pre = {
                "lock_held_only_by_test": cmi["lock_taken"] and cmi["lock_holders"] == [f"{lock_pid}|AccessExclusiveLock"],
                "one_waiting_statement_the_chunk_delete": len(w_) == 1 and w_[0][0] != lock_pid
                    and w_[0][1].startswith("DELETE FROM document_chunks WHERE document_chunks.document_id"),
                "upload_accepted": c_up3 in (200, 201, 202) and bool(sid3),
                "target_only_document_processing": cmi["documents_processing"] == [sid3]
                    and len(cmi["document_at_cut"]) == 1 and cmi["document_at_cut"][0].split("|")[1] == "processing",
                "job_running": c_jb3 == 200 and cmi["job_at_cut"]["status"] == "running",
                "faiss_grew": bool(fb and fc and fc[0] > fb[0]),
                "one_reservation_held": len(cmi["reservation_at_cut"]) == 1 and cmi["reservation_at_cut"][0].split("|")[1] == "reserved",
                "no_usage_event": cmi["usage_events_at_cut"] == ["0"],
                "no_provider_call_since_upload": non_warmup(cmi["provider_at_cut"]) == non_warmup(cmi["provider_before_upload"]),
            }
            cmi["prerequisite_met"] = all(pre.values())
            if cmi["prerequisite_met"]:
                pid3 = sh(["docker", "inspect", "--format", "{{.State.Pid}}", "memvid_backend"]).stdout.strip()
                id_before3 = sh(["docker", "inspect", "--format", "{{.Id}}", "memvid_backend"]).stdout.strip()
                cmi["backend_id"] = id_before3
                cmi["backend_started_at_before"] = sh(["docker", "inspect", "--format", "{{.State.StartedAt}}", "memvid_backend"]).stdout.strip()
                t_cut = time.time()
                cmi["kill_at"] = datetime.now(timezone.utc).isoformat()
                cmi["kill_rc"] = sh(["sudo", "-n", "kill", "-9", pid3]).returncode
        finally:
            try:
                locker.stdin.write("ROLLBACK;\n\\q\n"); locker.stdin.close()
            except Exception:
                pass
            try:
                locker.wait(30)
            except Exception:
                locker.kill()
            cmi["lock_released"] = locker.returncode == 0
        cmi["outcome"] = "exercised" if cmi["prerequisite_met"] else "NOT EXERCISED"
        chk["cut_mid_index_exercised"] = cmi["prerequisite_met"]
        if cmi["prerequisite_met"]:
            # Wait for Docker's own restart (the container's StartedAt changes) before restart.sh,
            # so the two restarts are told apart by time.
            started_before3 = cmi["backend_started_at_before"]
            for _ in range(60):
                if sh(["docker", "inspect", "--format", "{{.State.StartedAt}}", "memvid_backend"]).stdout.strip() != started_before3:
                    break
                time.sleep(0.5)
            cmi["docker_restarted_before_restart_sh"] = \
                sh(["docker", "inspect", "--format", "{{.State.StartedAt}}", "memvid_backend"]).stdout.strip() != started_before3
            t_restart = time.time()
            cmi["restart_sh_started_at_ns"] = int(t_restart * 1e9)
            rc3, out3 = script("cut_mid_index_restart", "restart.sh")
            cmi["restart_rc"] = rc3
            t_after = time.time()
            evs = sh(["docker", "events", "--since", f"{t_cut - 2:.0f}", "--until", f"{t_after + 1:.0f}",
                      "--filter", f"container={id_before3}", "--format", "{{json .}}"]).stdout.splitlines()
            cmi["container_events"] = []
            for e_ in evs:
                try:
                    j_ = json.loads(e_)
                except Exception:
                    continue
                cmi["container_events"].append({"time": j_.get("timeNano"), "action": j_.get("Action") or j_.get("status"),
                                                "exitCode": (j_.get("Actor") or {}).get("Attributes", {}).get("exitCode")})
            job_a3 = src_a3 = None
            for _ in range(60):
                c_ja3, job_a3 = api("GET", f"/api/jobs/{sid3}", token=tok)
                c_sa3, src_a3 = api("GET", f"/sources/{sid3}/status", token=tok)
                if (job_a3 or {}).get("status") not in (None, "queued", "pending", "running") \
                        and (src_a3 or {}).get("status") not in (None, "processing"):
                    break
                time.sleep(2)
            cmi["job_after"] = {"http": c_ja3, "status": (job_a3 or {}).get("status"), "error_code": (job_a3 or {}).get("error_code")}
            cmi["source_after"] = {"http": c_sa3, "status": (src_a3 or {}).get("status")}
            cmi["document_after"] = psql(doc_sql3)
            cmi["chunks_after"] = psql(chunks_sql3)
            cmi["index_files_after"] = idx_files()
            bs_after = search(tok, bi_q)
            cmi["search_after_restart"] = {k: v for k, v in bs_after.items() if k != "texts"}
            cmi["staged_after"] = {k: staged().get(k) for k in staged_new3}
            cmi["reservation_after_restart"] = psql(res_sql3)
            cmi["quota_after_restart"] = quota(tok)
            cmi["provider_after_restart"] = calls(stub_log())
            sweep3 = sh(compose + ["exec", "-T", "backend", "python", "-I", "-c",
                                   "import sys; sys.path.insert(0, '/app'); from datetime import datetime, timedelta, timezone; "
                                   "from app.domains.usage.metering import reconcile_stale_reservations as r; "
                                   "print(r(now=datetime.now(timezone.utc) + timedelta(seconds=901)))"], env=env)
            cmi["sweep"] = {"rc": sweep3.returncode, "expired": sweep3.stdout.strip()[-20:]}
            cmi["reservation_after_sweep"] = psql(res_sql3)
            cmi["quota_after_sweep"] = quota(tok)
            cmi["usage_events_after_sweep"] = psql(ev_sql3)
            # The owner uploads the same file again: a new document and a new job, run to the end.
            c_up4, j_up4 = api("POST", "/api/documents/upload", token=tok, files=(f"qualify-{a.run_id}-b2.txt", bi_text))
            sid4 = (j_up4 or {}).get("document_id") or (j_up4 or {}).get("source_id") or (j_up4 or {}).get("id")
            src_a4 = job_a4 = None
            c_sa4 = c_ja4 = None
            for _ in range(150):
                c_sa4, src_a4 = api("GET", f"/sources/{sid4}/status", token=tok)
                c_ja4, job_a4 = api("GET", f"/api/jobs/{sid4}", token=tok)
                if (src_a4 or {}).get("status") in ("ready", "error") and (job_a4 or {}).get("status") not in (None, "queued", "pending", "running"):
                    break
                time.sleep(2)
            time.sleep(3)
            bs_again = search(tok, bi_q)
            cmi["reupload"] = {"upload": c_up4, "sid": sid4, "source": {"http": c_sa4, "status": (src_a4 or {}).get("status")},
                               "job": {"http": c_ja4, "status": (job_a4 or {}).get("status")},
                               "chunks": psql(f"SELECT count(*) FROM document_chunks WHERE document_id = '{sid4}'"),
                               "reservation": psql(f"SELECT id, status, reserved_tokens FROM usage_reservations WHERE job_id = '{sid4}'"),
                               "usage_events": psql(f"SELECT count(*) FROM usage_events WHERE job_id = '{sid4}'"),
                               "quota_after": quota(tok),
                               "search": {k: v for k, v in bs_again.items() if k != "texts"}}
            cmi["old_usage_events_after_reupload"] = psql(ev_sql3)
            cmi["old_reservation_after_reupload"] = psql(res_sql3)
            rb3 = [r_.split("|") for r_ in cmi["reservation_at_cut"]]
            ra3 = [r_.split("|") for r_ in cmi["reservation_after_restart"]]
            rs3 = [r_.split("|") for r_ in cmi["reservation_after_sweep"]]
            qb3, qa3, qs3 = cmi["quota_before_upload"], cmi["quota_after_restart"], cmi["quota_after_sweep"]
            hit4 = [i_ for i_, r_ in enumerate(bs_again["results"]) if r_["document_id"] == sid4]
            die = [e_ for e_ in cmi["container_events"] if e_["action"] == "die"]
            starts = [e_ for e_ in cmi["container_events"] if e_["action"] == "start"]
            r4 = [r_.split("|") for r_ in cmi["reupload"]["reservation"]]
            q4 = cmi["reupload"]["quota_after"]
            # Docker's own restart: a start between the die (exit 137) and the moment restart.sh began.
            t_kill_ns = int(t_cut * 1e9)
            chk["cut_mid_index_killed"] = cmi["kill_rc"] == 0 and cmi["lock_released"] and len(die) >= 1 \
                and die[0]["exitCode"] == "137" and int(die[0]["time"]) >= t_kill_ns \
                and any(int(die[0]["time"]) < int(st_["time"]) < cmi["restart_sh_started_at_ns"] for st_ in starts)
            chk["cut_mid_index_restarted"] = rc3 == 0 and probe() == "forwarded"
            chk["cut_mid_index_job_interrupted"] = c_ja3 == 200 and cmi["job_after"]["status"] == "interrupted"
            chk["cut_mid_index_document_error"] = c_sa3 == 200 and cmi["source_after"]["status"] == "error" \
                and len(cmi["document_after"]) == 1 and cmi["document_after"][0].split("|")[1] == "error"
            chk["cut_mid_index_no_chunk_no_hit"] = cmi["chunks_after"] == ["0"] and bs_after["http"] == 200 \
                and all(r_["document_id"] != sid3 for r_ in bs_after["results"])
            chk["cut_mid_index_no_provider_call"] = non_warmup(cmi["provider_after_restart"]) == non_warmup(cmi["provider_before_upload"])
            chk["cut_mid_index_staged_input_same"] = len(staged_new3) == 1 and cmi["staged_after"] == staged_new3
            chk["cut_mid_index_reservation_held_then_swept"] = len(rb3) == 1 and len(ra3) == 1 and len(rs3) == 1 \
                and rb3[0][0] == ra3[0][0] == rs3[0][0] and rb3[0][1] == ra3[0][1] == "reserved" and rb3[0][3] == ra3[0][3] \
                and cmi["sweep"]["rc"] == 0 and rs3[0][1] == "expired"
            chk["cut_mid_index_no_charge"] = cmi["usage_events_at_cut"] == cmi["usage_events_after_sweep"] \
                == cmi["old_usage_events_after_reupload"] == ["0"] \
                and [r_.split("|")[1] for r_ in cmi["old_reservation_after_reupload"]] == ["expired"]
            chk["cut_mid_index_quota_restored"] = all(q_["http"] == 200 for q_ in (qb3, qa3, qs3)) \
                and qa3["reserved"] == qb3["reserved"] + int(rb3[0][2]) and qs3["reserved"] == qb3["reserved"] \
                and qs3["used"] == qb3["used"]
            chk["cut_mid_index_reupload_completed"] = c_up4 in (200, 201, 202) and bool(sid4) and sid4 != sid3 \
                and c_sa4 == 200 and cmi["reupload"]["source"]["status"] == "ready" \
                and c_ja4 == 200 and cmi["reupload"]["job"]["status"] == "done" \
                and int((cmi["reupload"]["chunks"] or ["0"])[0]) > 0 and len(r4) == 1 and r4[0][1] == "committed" \
                and int((cmi["reupload"]["usage_events"] or ["0"])[0]) > 0 \
                and q4["http"] == 200 and q4["reserved"] == qb3["reserved"] and q4["used"] > qb3["used"]
            chk["cut_mid_index_reupload_found"] = bs_again["http"] == 200 and bool(hit4) \
                and bi_marks[bi_topics[2]] in bs_again["texts"][hit4[0]] \
                and all(r_["document_id"] != sid3 for r_ in bs_again["results"])
        else:
            # Nothing after the cut is judged: the phase fails as not exercised.
            if "th3" in locals():
                th3.join(120)
        cmi["ingress_states_seen"] = sorted(set(samp.seen("cut_mid_index")))
        chk["cut_mid_index_only_closed_or_forwarded"] = set(samp.seen("cut_mid_index")) <= {"closed", "forwarded"}

        roles_seen("after_routine")
        samp.phase = "refusals"
        pending = Path("/opt/memvid/data/prestop/records_pending")
        sh(["docker", "pause", "memvid_mindmap_worker"], check=True)
        rc, out = lib("paused_worker", "withdraw_before_mutation")
        sh(["docker", "unpause", "memvid_mindmap_worker"], check=True)
        chk["paused_role_refused"] = rc != 0 and "topology 'unknown'" in out and not marker.exists()
        cut_aside = cut.with_name("ingress_owns_8080.aside"); cut.rename(cut_aside)
        rc, out = lib("no_handover_record", "withdraw_before_mutation")
        cut_aside.rename(cut)
        chk["missing_handover_refused"] = rc != 0 and "topology 'unknown'" in out and not marker.exists()
        pending.write_text("2026-12-22T00:00:00Z scratch sha256:scratch\n")
        rc, out = script("pending_restart", "restart.sh")
        pending.unlink()
        chk["pending_records_refused"] = rc != 0 and "records were not all written" in out and not marker.exists()
        sh(["docker", "commit", "memvid_mindmap_worker", "m1ctl/other-worker:1"], check=True)
        lib("worker_other_image", "BACKEND_IMAGE=m1ctl/other-worker:1 compose up -d --no-deps mindmap-worker")
        rc, out = script("restart_worker_mismatch", "restart.sh")
        chk["restart_refuses_other_worker_image"] = rc != 0 and "the worker container runs" in out and not marker.exists()
        lib("worker_restore", "compose up -d --no-deps mindmap-worker")
        time.sleep(5)
        # A stop recorded by a run that never verified it (killed during the stop), and a worker that
        # in fact died: the next run checks that container by its id on real Docker and refuses.
        wid = sh(["docker", "inspect", "--format", "{{.Id}}", "memvid_mindmap_worker"]).stdout.strip()
        Path("/opt/memvid/data/prestop/stop_intent").write_text(f"memvid_mindmap_worker {wid}\n")
        sh(["docker", "kill", "memvid_mindmap_worker"])
        rc, out = script("unverified_stop", "restart.sh")
        unclean_f = Path("/opt/memvid/data/prestop/unclean_stop")
        chk["unverified_stop_checked_by_id"] = rc != 0 and "earlier stop did not end cleanly" in out \
            and unclean_f.exists() and wid in unclean_f.read_text() and not marker.exists()
        # The owner reconciles the stop the file names (container id @ time it finished).
        evs = [l.split()[2] for l in unclean_f.read_text().splitlines() if l.strip()]
        rep["unverified_stop_events"] = evs
        with open("/opt/memvid/data/prestop/reconciled_stops", "a") as f:
            f.write("".join(e + "\n" for e in evs))
        unclean_f.unlink()
        lib("worker_restore2", "compose up -d --no-deps mindmap-worker")
        time.sleep(5)
        chk["refusals_kept_forwarding"] = set(samp.seen("refusals")) <= {"forwarded"} and probe() == "forwarded"

        # Interrupted runs on the real stack (365-PD-001/002): the controller is killed (SIGKILL,
        # no traps) during the stop, then after the reopen and before its records.
        samp.phase = "interrupt_stop"
        intent = Path("/opt/memvid/data/prestop/stop_intent")
        body = f'set -euo pipefail\nsource "{ws}/scripts/_lib.sh"\nwithdraw_before_mutation\n'
        pr = subprocess.Popen(["bash", "-c", body], cwd=ws, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, start_new_session=True)
        seen_stop = False
        for line in pr.stdout:
            if "stopping the old roles" in line:
                seen_stop = True
                break
        time.sleep(0.5)
        os.killpg(pr.pid, 9)
        pr.wait()
        rep["interrupt_stop_intent"] = intent.read_text() if intent.exists() else ""
        chk["interrupt_stop_left_intent"] = seen_stop and intent.exists() and "memvid_mindmap_worker" in rep["interrupt_stop_intent"]
        for _ in range(90):   # the daemon finishes the stop on its own
            if all(sh(["docker", "inspect", "--format", "{{.State.Status}}", c]).stdout.strip() == "exited"
                   for c in ("memvid_backend", "memvid_mindmap_worker")):
                break
            time.sleep(1)
        rep["interrupt_stop_exit_codes"] = {c: sh(["docker", "inspect", "--format", "{{.State.ExitCode}}", c]).stdout.strip()
                                            for c in ("memvid_backend", "memvid_mindmap_worker")}
        rc, out = script("restart_after_interrupted_stop", "restart.sh")
        if set(rep["interrupt_stop_exit_codes"].values()) == {"0"}:
            chk["interrupt_stop_verified_then_reopened"] = rc == 0 and "earlier unverified stop checked" in out \
                and not intent.exists() and probe() == "forwarded"
        else:
            unclean_f = Path("/opt/memvid/data/prestop/unclean_stop")
            chk["interrupt_stop_unclean_refused"] = rc != 0 and "earlier stop did not end cleanly" in out and unclean_f.exists()
            evs = [l.split()[2] for l in unclean_f.read_text().splitlines() if l.strip()] if unclean_f.exists() else []
            with open("/opt/memvid/data/prestop/reconciled_stops", "a") as f:
                f.write("".join(e + "\n" for e in evs))
            unclean_f.unlink(missing_ok=True)
            rc, out = script("restart_after_interrupted_stop_reconciled", "restart.sh")
            chk["interrupt_stop_reopened_after_reconcile"] = rc == 0 and probe() == "forwarded"

        samp.phase = "interrupt_records"
        rc, out = lib("interrupt_records", f"""
withdraw_before_mutation
activate_replacement
"{ws}/scripts/health.sh"
reopen_traffic
kill -9 $$
""")
        rep["records_pending_after_kill"] = pending.read_text() if pending.exists() else ""
        chk["interrupt_records_left_pending"] = rc != 0 and pending.exists() and probe() == "forwarded"
        rc, out = script("restart_with_pending", "restart.sh")
        chk["interrupt_records_refused"] = rc != 0 and "records were not all written" in out and probe() == "forwarded"
        # The owner's step (checklist, Records pending): compare, remove the file, run through the
        # controller again so every record is written.
        pending.unlink()
        rc, out = script("restart_after_pending_reconciled", "restart.sh")
        chk["interrupt_records_reconciled_reopened"] = rc == 0 and not pending.exists() and probe() == "forwarded"
        chk["interrupt_only_closed_or_forwarded"] = set(samp.seen("interrupt_stop")) | set(samp.seen("interrupt_records")) <= {"closed", "forwarded"}

        roles_seen("after_interrupts")
        samp.phase = "hold"
        # An unrelated worker keeps heartbeating the whole time: it must not satisfy the receipt.
        other_stop = threading.Event()

        def other_worker():
            while not other_stop.is_set():
                sh(["docker", "exec", "m1ctl_db", "psql", "-U", "postgres", "-d", DB, "-qc",
                    "INSERT INTO guided_mindmap_worker_heartbeats(worker_id, heartbeat_at, ttl_seconds) "
                    "VALUES ('mindmap-worker:otherhost000:x', NOW(), 90) ON CONFLICT (worker_id) "
                    "DO UPDATE SET heartbeat_at = NOW()"])
                other_stop.wait(1)
        ow = threading.Thread(target=other_worker, daemon=True); ow.start()
        rc, out = lib("hold", f"""
trap 'rc=$?; [ $rc -ne 0 ] && hold_after_failure; exit $rc' EXIT
withdraw_before_mutation
activate_replacement
"{ws}/scripts/health.sh"
docker stop -t 5 memvid_mindmap_worker >/dev/null
reopen_traffic
""", {"MEMVID_REOPEN_TIMEOUT_SEC": "20"})
        other_stop.set(); ow.join(10)
        rep["unrelated_heartbeat_row"] = sh(["docker", "exec", "m1ctl_db", "psql", "-U", "postgres", "-d", DB, "-tAc",
                                             "SELECT worker_id, heartbeat_at FROM guided_mindmap_worker_heartbeats ORDER BY heartbeat_at DESC LIMIT 3"]).stdout.strip().split("\n")
        chk["hold_receipts_refused"] = rc != 0 and "reopen receipts not met" in out
        chk["hold_confirmed"] = "HOLD confirmed after the failure" in out and marker.exists() and probe() == "closed"
        hs = [e[2] for e in samp.events if e[1] == "hold"]
        chk["hold_no_forward_after_close"] = "closed" in hs and "forwarded" not in hs[hs.index("closed"):]

        samp.phase = "incident"
        rc, out = lib("incident", """
CONTROLLED=1
docker stop -t 5 memvid_ingress >/dev/null
hold_after_failure
""")
        chk["incident_recorded"] = incident.exists()
        rc, out = lib("incident_refusal", "withdraw_before_mutation")
        chk["incident_blocks_withdrawal"] = rc != 0 and "an ingress incident is recorded" in out
        rc, out = script("incident_restart", "restart.sh")
        chk["incident_blocks_restart"] = rc != 0 and "an ingress incident is recorded" in out
        incident.unlink()
        rc, out = lib("ingress_down", "withdraw_before_mutation")
        chk["ingress_down_refused"] = rc != 0 and "ingress-down" in out

        samp.phase = "restart"
        sh(["docker", "start", "memvid_ingress"], check=True)
        # Another commit checked out (same scripts): restart must refuse, the receipt names the candidate.
        sh(["git", "-C", str(ws), "-c", "user.name=scratch", "-c", "user.email=scratch@example.invalid",
            "commit", "-q", "--allow-empty", "-m", "scratch: another checkout"], check=True)
        rc, out = script("restart_other_checkout", "restart.sh")
        chk["restart_refuses_other_checkout"] = rc != 0 and "restart refused: last receipt" in out
        sh(["git", "-C", str(ws), "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", a.app_sha], check=True)
        # The worker stopped during the hold: if it did not exit 0, restart refuses until the owner
        # reconciles that container (checklist, Unclean stop), and refuses again on a second run.
        unclean = Path("/opt/memvid/data/prestop/unclean_stop")
        wcode = sh(["docker", "inspect", "--format", "{{.State.ExitCode}}", "memvid_mindmap_worker"]).stdout.strip()
        rep["hold_worker_exit_code"] = wcode
        if wcode != "0":
            rc1, out1 = script("restart_unreconciled", "restart.sh")
            rc2, out2 = script("restart_unreconciled_again", "restart.sh")
            chk["unclean_stop_remembered"] = rc1 != 0 and "never reconciled" in out1 and rc2 != 0 \
                and "an unclean stop is recorded" in out2 and unclean.exists()
            ids = [l.split()[2] for l in unclean.read_text().splitlines() if l.strip()]
            with open("/opt/memvid/data/prestop/reconciled_stops", "a") as f:
                f.write("".join(i + "\n" for i in ids))
            unclean.unlink()
        rc, out = script("restart_after_hold", "restart.sh")
        chk["restart_reopens_after_gate"] = rc == 0 and "reopen receipts met" in out and probe() == "forwarded"

        samp.phase = "stop"
        rc, out = script("stop", "stop.sh")
        chk["stop_leaves_hold"] = rc == 0 and marker.exists() and probe() == "closed"
        samp.phase = "restart2"
        rc, out = script("restart_after_stop", "restart.sh")
        chk["restart_after_stop_reopens"] = rc == 0 and probe() == "forwarded" and not marker.exists()
        chk["stop_restart_only_closed_or_forwarded"] = set(samp.seen("stop")) | set(samp.seen("restart2")) <= {"closed", "forwarded"}
        roles_seen("final")
        rf = Path("/opt/memvid/deploy-receipts.log")
        rep["receipts"] = rf.read_text().splitlines() if rf.exists() else []
        chk["receipts_recorded"] = any((" scratch-cutover " if start_from == "legacy" else " scratch-start ") in l for l in rep["receipts"]) \
            and any(" restart " in l for l in rep["receipts"])
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:800]
    finally:
        samp.stop_.set()
        rep["timeline"] = samp.events
        rep["docker_ps"] = sh(["docker", "ps", "-a", "--format", "{{.Names}} {{.Status}} {{.Ports}}"]).stdout.split("\n")
        for c in ("memvid_backend", "memvid_mindmap_worker", "memvid_ingress"):
            p_ = sh(["docker", "logs", "--tail", "40", c]); logs["container_" + c] = (p_.stdout + p_.stderr)[-3000:]
        sh(compose + ["down", "-v", "--remove-orphans"], env=env)
        sh(["docker", "rm", "-f", "m1ctl_db"])
        if stub:
            stub.terminate()
    rep["checks"] = chk
    fails = [k for k, v in chk.items() if v is not True] + (["stopped"] if "stopped" in rep else [])
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    rep["logs"] = logs
    Path(a.out).write_text(json.dumps(rep, indent=1))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails, "checks": chk}, indent=1))
    raise SystemExit(0 if rep["verdict"] == "pass" else 1)


if __name__ == "__main__":
    main()
