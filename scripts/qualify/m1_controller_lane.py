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
        # Accepted work across a controlled change (365-PD-001/003 recovery): an owner upload is
        # accepted through the ingress and held mid-flight at the test provider; the controller
        # then withdraws, stops, replaces and reopens. The job must be settled, not replayed; the
        # document must not stay processing; no usage reservation may stay reserved; the staged
        # input stays. Guided mindmap jobs are not exercised here.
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

        def stub_stats():
            return api("GET", "/__stub/stats", base="http://127.0.0.1:11434")[1] or {}

        def staged_count():
            return sum(1 for p_ in Path("/opt/memvid/data/input_docs").rglob("*") if p_.is_file())

        staged_before = staged_count()
        pw = "qualify-" + os.urandom(6).hex()
        c_reg, j_reg = api("POST", "/auth/register", body={"email": f"owner-{a.run_id}@example.invalid", "password": pw})
        tok = (j_reg or {}).get("token")
        c_up, j_up = api("POST", "/api/documents/upload", token=tok,
                         files=(f"qualify-{a.run_id}.txt", ("Synthetic qualification document. " * 1500) + "End."))
        sid = (j_up or {}).get("document_id") or (j_up or {}).get("source_id") or (j_up or {}).get("id")
        acc.update({"register": c_reg, "upload": c_up, "dispatch_state": (j_up or {}).get("dispatch_state"), "sid": sid})
        job_before = None
        for _ in range(120):
            st_ = stub_stats()
            _, job_before = api("GET", f"/api/jobs/{sid}", token=tok)
            if st_.get("held", 0) >= 1 and (job_before or {}).get("status") == "running":
                break
            time.sleep(1)
        acc["held_before_stop"] = stub_stats().get("held", 0)
        acc["job_before_stop"] = {k: (job_before or {}).get(k) for k in ("status", "current_node", "error_code")}
        calls_before = stub_stats().get("calls", 0)
        rc, out = lib("accepted_work_change", f"""
trap 'rc=$?; [ $rc -ne 0 ] && hold_after_failure; exit $rc' EXIT
withdraw_before_mutation
activate_replacement
"{ws}/scripts/health.sh"
reopen_traffic
record_receipt scratch-accepted-work
controller_done
""")
        acc["controller_rc"] = rc
        acc["backend_exit_code_after_stop"] = [l for l in out.splitlines() if "not a graceful drain" in l or "UNCLEAN" in l][-3:]
        unclean_aw = Path("/opt/memvid/data/prestop/unclean_stop")
        if rc != 0 and unclean_aw.exists():
            # A role that did not drain within its grace period is the real result here: record it,
            # reconcile it as the owner would, and reopen so the later phases can run.
            acc["unclean_stop"] = unclean_aw.read_text()
            evs = [l.split()[2] for l in unclean_aw.read_text().splitlines() if l.strip()]
            with open("/opt/memvid/data/prestop/reconciled_stops", "a") as f:
                f.write("".join(e + "\n" for e in evs))
            unclean_aw.unlink()
            rc, out = script("accepted_work_restart", "restart.sh")
            acc["restart_after_reconcile_rc"] = rc
        t_change_done = time.time()
        job_after = src_after = None
        for _ in range(60):
            _, job_after = api("GET", f"/api/jobs/{sid}", token=tok)
            _, src_after = api("GET", f"/sources/{sid}/status", token=tok)
            if (job_after or {}).get("status") not in (None, "queued", "pending", "running"):
                break
            time.sleep(2)
        calls_after_restart = stub_stats().get("calls", 0)
        api("POST", "/__stub/release", base="http://127.0.0.1:11434")
        time.sleep(10)                                   # a replay would call the provider again here
        log_ = stub_stats().get("log", [])
        acc["provider_calls"] = {"before_change": calls_before, "after_restart": calls_after_restart,
                                 "ten_s_after_release": stub_stats().get("calls", 0),
                                 "non_warmup_after_change": [e for e in log_ if e.get("prompt_head") != "Hi"
                                                             and e.get("t", 0) > t_change_done]}
        acc["job_after"] = {k: (job_after or {}).get(k) for k in ("status", "current_node", "error_code")}
        acc["source_after"] = (src_after or {}).get("status")
        res = sh(["docker", "exec", "m1ctl_db", "psql", "-U", "postgres", "-d", DB, "-tAc",
                  "SELECT status, coalesce(job_id, '-'), round(extract(epoch FROM expires_at - created_at)), "
                  "expires_at > now() FROM usage_reservations ORDER BY created_at"]).stdout.strip()
        acc["usage_reservations"] = res.splitlines()   # status|job|lease seconds|still live
        acc["staged_files"] = {"before": staged_before, "after": staged_count()}
        held_calls = [e for e in log_ if e.get("held_at")]
        chk["accepted_upload_forwarded"] = c_reg in (200, 201) and c_up in (200, 201, 202) and bool(sid)
        chk["accepted_work_mid_flight"] = acc["held_before_stop"] >= 1 and acc["job_before_stop"]["status"] == "running"
        chk["accepted_work_reopened"] = rc == 0 and probe() == "forwarded"
        chk["accepted_job_settled"] = acc["job_after"]["status"] in ("interrupted", "error", "done")
        chk["accepted_document_not_processing"] = acc["source_after"] not in (None, "processing", "pending", "queued")
        acc["held_calls"] = len(held_calls)
        chk["accepted_no_replay"] = not acc["provider_calls"]["non_warmup_after_change"]
        # Found on the real stack: an interrupted ingest leaves its reservation `reserved`; it is not
        # released on interruption, and stops counting once its lease ends, when the maintenance
        # sweep marks it expired. Checked here: every reservation is terminal, or reserved for this
        # job with a lease of at most 900 s (the default), so the hold on the quota is bounded.
        rows = [l.split("|") for l in acc["usage_reservations"] if l.strip()]
        acc["reservation_left_reserved"] = [r for r in rows if r[0] == "reserved"]
        chk["accepted_reservation_terminal_or_bounded"] = bool(rows) and all(
            r[0] in ("committed", "released", "expired", "failed", "overage")
            or (r[0] == "reserved" and r[1] == str(sid) and r[2].isdigit() and int(r[2]) <= 900) for r in rows)
        chk["accepted_staged_input_kept"] = acc["staged_files"]["after"] >= acc["staged_files"]["before"] + 1
        stub.terminate(); stub.wait(10)
        stub = subprocess.Popen(["python3", "-I", a.stub], env=dict(os.environ, STUB_PORT="11434"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)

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
