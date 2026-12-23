#!/usr/bin/env python3
"""M1 restore qualification on real Docker (scratch runner only, fake data).

scripts/restore.sh restores the EC2 data directory from a scripts/backup.sh archive through the
controller. This lane runs it on a candidate stack behind the ingress:

  markers  A: a document uploaded and indexed before the backup (before every cutoff);
           C: a document uploaded and indexed after the backup, before the restore.
           (B, between a file/object capture and a PostgreSQL snapshot, does not arise here:
           only the EC2 data is restored; PostgreSQL keeps running untouched.)
  restore  restore.sh <archive> --yes: closed before the stop, roles stopped with exit 0, the
           live controller state kept (the handover record unchanged, the archive's copy set
           aside), roles started on the recorded image, reopen; A reads back.
           C is reported, never passed: PostgreSQL still has C as ready while the restored
           index lacks its vectors; the lane records what a read-only reconciliation shows.
  failure  a second restore whose reopen fails (the worker is paused once the roles start):
           HOLD with the ingress closed, an incident naming the restored and the previous data,
           restart.sh refused; then the owner's step (unpause, remove the incident) and
           restart.sh reopens.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from m1_controller_lane import Sampler, probe, sh  # noqa: E402

DB = "m1restore"
PG_HOST = "172.17.0.1"
ROLES = ("memvid_backend", "memvid_mindmap_worker")


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--image", "--postgres-ref", "--app-sha", "--workspace", "--out", "--stub", "--run-id"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    ws = Path(a.workspace).resolve()
    img = sh(["docker", "image", "inspect", a.image, "--format", "{{.Id}}"]).stdout.strip()
    rep: dict = {"run_id": a.run_id, "app_sha": a.app_sha, "image": img,
                 "record": "M1 restore qualification on real Docker (runner only, fake data)",
                 "not_a_claim_about": ["Cloudflare", "EC2", "production", "a PostgreSQL or Storage restore",
                                       "the backup gate", "the owner's reconciliation"],
                 "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    chk, logs = {}, {}
    pre = {"github_hosted": os.environ.get("GITHUB_ACTIONS") == "true"
                            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
           "opt_memvid_fresh": sorted(str(p_.relative_to("/opt/memvid")) for p_ in Path("/opt/memvid").rglob("*") if p_.is_file())
                               == ["data/memory/checkpoints.sqlite"],
           "no_containers": (lambda p_: p_.returncode == 0 and p_.stdout.strip() == "")(sh(["docker", "ps", "-aq"])),
           "port_5432_free": sh(["bash", "-c", "! (exec 3<>/dev/tcp/127.0.0.1/5432) 2>/dev/null"]).returncode == 0}
    rep["preflight"] = pre
    if not all(pre.values()):
        rep.update({"verdict": "fail", "failures": ["preflight"], "stopped": f"preflight refused: {pre}"})
        Path(a.out).write_text(json.dumps(rep, indent=1))
        raise SystemExit(1)
    db_url = f"postgresql://postgres@{PG_HOST}:5432/{DB}"
    env = {k: v for k, v in os.environ.items() if not k.startswith("MEMVID_")}
    sel = f"memvid-backend:{a.app_sha}"
    env.update({"MEMVID_ENV_FILE": "/opt/memvid/env/.env", "MEMVID_DATA_DIR": "/opt/memvid/data",
                "MEMVID_MIGRATION_ENV_FILE": "/opt/memvid/env/migration.env", "MEMVID_BACKUP_DIR": "/opt/memvid/backups",
                "MEMVID_LOCK_FILE": "/opt/memvid/deploy.lock", "MEMVID_DEPLOY_RECEIPTS": "/opt/memvid/deploy-receipts.log",
                "MEMVID_HEALTH_TIMEOUT_SEC": "300", "MEMVID_REOPEN_TIMEOUT_SEC": "120",
                "APP_BUILD_SHA": a.app_sha, "BACKEND_IMAGE": sel, "MEMVID_BACKEND_IMAGE": sel})
    compose = ["docker", "compose", "-f", str(ws / "docker-compose.prod.yml"), "--env-file", "/opt/memvid/env/.env"]
    data = Path("/opt/memvid/data")
    cut = data / "prestop" / "ingress_owns_8080"
    incident = data / "prestop" / "incident"

    def lib(name, body):
        p = subprocess.run(["bash", "-c", f'set -euo pipefail\nsource "{ws}/scripts/_lib.sh"\n{body}\n'],
                           cwd=ws, env=env, capture_output=True, text=True)
        logs[name] = (p.stdout + p.stderr)[-8000:]
        return p.returncode, p.stdout + p.stderr

    def script(name, *args):
        p = subprocess.run(["bash", str(ws / "scripts" / args[0]), *args[1:]], cwd=ws, env=env,
                           capture_output=True, text=True)
        logs[name] = (p.stdout + p.stderr)[-8000:]
        return p.returncode, p.stdout + p.stderr

    def psql(sql):
        return sh(["docker", "exec", "m1restore_db", "psql", "-U", "postgres", "-d", DB, "-tAc", sql]).stdout.strip().splitlines()

    def api(method, path, token=None, body=None, files=None):
        import urllib.request, urllib.error
        h, payload = {}, None
        if token:
            h["Authorization"] = "Bearer " + token
        if body is not None:
            payload = json.dumps(body).encode(); h["Content-Type"] = "application/json"
        if files is not None:
            bnd = "----m1restore" + os.urandom(4).hex(); name, content = files
            payload = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                       f"Content-Type: text/plain\r\n\r\n").encode() + content.encode() + f"\r\n--{bnd}--\r\n".encode()
            h["Content-Type"] = f"multipart/form-data; boundary={bnd}"
        req = urllib.request.Request("http://127.0.0.1:8080" + path, data=payload, method=method, headers=h)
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

    def roles():
        return {c: sh(["docker", "inspect", "--format", "{{.Image}} {{.State.Status}}", c]).stdout.strip() for c in ROLES}

    def events(since, until):
        out = []
        for line in sh(["docker", "events", "--since", f"{since:.3f}", "--until", f"{until:.3f}",
                        "--filter", "type=container", "--format", "{{json .}}"]).stdout.splitlines():
            try:
                j = json.loads(line)
            except Exception:
                continue
            act = (j.get("Actor") or {}).get("Attributes") or {}
            if j.get("Action") in ("start", "die", "pause"):
                out.append({"t": int(j.get("timeNano") or 0), "action": j["Action"], "name": act.get("name"),
                            "id": j.get("id"), "exitCode": act.get("exitCode")})
        return out

    def doc(tok, topic, tag):
        marker = f"mk{tag}" + os.urandom(4).hex()
        text = (f"Passage about {topic}. The marker word for this passage is {marker}. "
                + f"This passage explains {topic} in plain terms. " * 8 + "\nEnd.")
        c_, j_ = api("POST", "/api/documents/upload", token=tok, files=(f"restore-{a.run_id}-{tag}.txt", text))
        sid = (j_ or {}).get("document_id") or (j_ or {}).get("id")
        for _ in range(120):
            if (api("GET", f"/sources/{sid}/status", token=tok)[1] or {}).get("status") == "ready":
                break
            time.sleep(2)
        return {"upload": c_, "sid": sid, "marker": marker}

    def readback(tok, d):
        c_s, s_ = api("GET", f"/sources/{d['sid']}/status", token=tok)
        c_q, q_ = api("POST", "/api/search", token=tok,
                      body={"query": f"The marker word for this passage is {d['marker']}.", "top_k": 3})
        res = (q_ or {}).get("results") or []
        return {"source": [c_s, (s_ or {}).get("status")], "search_http": c_q,
                "hits": [r_.get("document_id") for r_ in res], "marker_top": bool(res) and d["marker"] in (res[0].get("text") or ""),
                "chunks": psql(f"SELECT count(*) FROM document_chunks WHERE document_id = '{d['sid']}'")}

    def tree_hash(root: Path, skip=("prestop", "memory")):
        # index/ and input_docs/: the running web writes its SQLite files under memory/ until it stops.
        h = hashlib.sha256()
        for p_ in sorted(root.rglob("*")):
            rel = p_.relative_to(root)
            # SQLite files are left out: the web checkpoints them (index/chunks.sqlite too) as it stops.
            if p_.is_file() and rel.parts[0] not in skip and ".sqlite" not in p_.name:
                h.update(str(rel).encode()); h.update(p_.read_bytes())
        return h.hexdigest()

    samp = Sampler()
    stub = None
    try:
        sh(["docker", "run", "-d", "--name", "m1restore_db", "--network", "host", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
            "-e", f"POSTGRES_DB={DB}", "--tmpfs", "/var/lib/postgresql/data", a.postgres_ref,
            "-c", f"listen_addresses=127.0.0.1,{PG_HOST}"], check=True)
        for _ in range(120):
            if sh(["docker", "exec", "m1restore_db", "pg_isready", "-h", "127.0.0.1", "-U", "postgres", "-d", DB]).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        rep["pg_listen"] = psql("SHOW listen_addresses")
        Path("/opt/memvid/env/.env").write_text("\n".join([
            f"DATABASE_URL={db_url}", "SUPABASE_URL=http://127.0.0.1:9", "SUPABASE_SECRET_KEY=dummy",
            "SUPABASE_STORAGE_BUCKET=dummy", "AUTH_SECRET=m1restore-throwaway-" + os.urandom(8).hex(),
            "GEMINI_API_KEY=dummy", "FPT_AI_API_KEY=dummy", f"ALEMBIC_PRODUCTION_HOST={PG_HOST}",
            f"ALEMBIC_PRODUCTION_DB={DB}", "INGRESS_TRUSTED_PROXIES=192.0.2.0/24",
            "TRUSTED_PROXY_CIDRS=192.0.2.0/24,172.31.250.2/32", "SKIP_DOTENV=1", "LANG=C.UTF-8",
            "AUTH_PROTECT_APP_APIS=true", "HITL_ENABLED=off", "QUEUE_ENABLED=false", "LATE_CHUNKING=0",
            "EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2", "OLLAMA_HOST=http://172.17.0.1:11434",
            "GUIDED_WORKER_POLL_SECONDS=1", ""]))
        Path("/opt/memvid/env/migration.env").write_text(f"MIGRATION_DATABASE_URL={db_url}\n")
        os.chmod("/opt/memvid/env/migration.env", 0o600)
        rc, out = lib("migrate", "compose_migration backend python -m scripts.run_migrations --moi-truong production")
        if rc:
            raise RuntimeError("migration failed: " + out[-800:])
        stub = subprocess.Popen(["python3", "-I", a.stub], env=dict(os.environ, STUB_PORT="11434"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cut.write_text(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "\n")
        samp.start()
        r = sh(compose + ["up", "-d"], env=env)
        if r.returncode:
            raise RuntimeError("compose up failed: " + r.stderr[-600:])
        for _ in range(200):
            if probe() == "forwarded":
                break
            time.sleep(2)
        chk["serving"] = probe() == "forwarded"
        sh(["bash", "-c", f'printf "%s %s scratch-start ref={sel} image=%s\\n" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" '
                          f'"{a.app_sha}" "$(docker inspect --format "{{{{.Image}}}}" memvid_backend)" >>/opt/memvid/deploy-receipts.log'])
        c_reg, j_reg = api("POST", "/auth/register", body={"email": f"owner-{a.run_id}@example.invalid",
                                                           "password": "qualify-" + os.urandom(6).hex()})
        tok = (j_reg or {}).get("token")

        # A, then the backup, then C.
        d_a = doc(tok, "lighthouse lens grinding", "a")
        rep["marker_a"] = {**d_a, "readback": readback(tok, d_a)}
        t_b0 = datetime.now(timezone.utc).isoformat()
        rc_b, out_b = script("backup", "backup.sh")
        t_b1 = datetime.now(timezone.utc).isoformat()
        archives = sorted(Path("/opt/memvid/backups").glob("memvid-data-*.tar.gz"))
        rep["backup"] = {"rc": rc_b, "started": t_b0, "finished": t_b1, "archives": [p_.name for p_ in archives]}
        chk["backup_ok"] = rc_b == 0 and len(archives) == 1
        archive = archives[-1]
        d_c = doc(tok, "glacier ice core sampling", "c")
        rep["marker_c"] = {**d_c, "readback_before_restore": readback(tok, d_c)}
        cut_before = cut.read_bytes()
        live_files_before = tree_hash(data)

        # Restore.
        samp.phase = "restore"
        t0 = time.time()
        rc_r, out_r = script("restore", "restore.sh", str(archive), "--yes")
        t1 = time.time()
        ev = events(t0 - 1, t1 + 1)
        asides = sorted(Path("/opt/memvid").glob("data.pre-restore-*"))
        arch_state = sorted(Path("/opt/memvid").glob(".restore-archive-prestop-*"))
        rep["restore"] = {"rc": rc_r, "events": ev, "roles": roles(), "asides": [p_.name for p_ in asides],
                          "archive_state": [p_.name for p_ in arch_state],
                          "lines": [l for l in out_r.splitlines() if "restore" in l or "HOLD" in l or "ERROR" in l][-10:]}
        dies = [e for e in ev if e["action"] == "die" and e["name"] in ROLES]
        starts = [e for e in ev if e["action"] == "start" and e["name"] in ROLES]
        rep["restore"]["receipt_tail"] = Path("/opt/memvid/deploy-receipts.log").read_text().splitlines()[-1:]
        chk["restore_ok"] = rc_r == 0 and "restore complete" in out_r and probe() == "forwarded"
        chk["restore_roles_stopped_cleanly_then_started"] = sorted(e["name"] for e in dies) == sorted(ROLES) \
            and all(e["exitCode"] == "0" for e in dies) and sorted(e["name"] for e in starts) == sorted(ROLES) \
            and max(e["t"] for e in dies) < min(e["t"] for e in starts)
        chk["restore_roles_on_recorded_image"] = all(v.split() == [img, "running"] for v in rep["restore"]["roles"].values())
        chk["restore_kept_live_controller_state"] = cut.read_bytes() == cut_before and len(arch_state) == 1 \
            and (arch_state[0] / "ingress_owns_8080").read_bytes() == cut_before
        chk["restore_previous_data_aside_intact"] = len(asides) == 1 and tree_hash(asides[0]) == live_files_before
        chk["restore_receipt"] = bool(rep["restore"]["receipt_tail"]) and " restore " in rep["restore"]["receipt_tail"][0]
        chk["restore_only_closed_or_forwarded"] = set(samp.seen("restore")) == {"closed", "forwarded"}
        rb_a = readback(tok, d_a)
        rb_c = readback(tok, d_c)
        rep["marker_a"]["readback_after_restore"] = rb_a
        rep["marker_c"]["readback_after_restore"] = rb_c
        chk["marker_a_reads_back"] = rb_a == rep["marker_a"]["readback"]
        # C: never a PASS. Recorded as the reconciliation shows it.
        if rb_c["source"] == [200, "ready"] and int((rb_c["chunks"] or ["0"])[0]) > 0 and d_c["sid"] not in rb_c["hits"]:
            rep["marker_c"]["disposition"] = ("unaccounted: PostgreSQL has the document ready with its chunk rows, the "
                                              "restored index has no vectors for it, so search does not find it")
        elif d_c["sid"] in rb_c["hits"]:
            rep["marker_c"]["disposition"] = "found: the restored index still returns it (not expected; check the cutoff)"
        else:
            rep["marker_c"]["disposition"] = "other: " + json.dumps(rb_c)

        # Failure: a second restore whose reopen fails.
        samp.phase = "restore_failure"
        incident.unlink(missing_ok=True)
        stop_pause = threading.Event()

        def pause_worker_when_started():
            seen_stop = False
            while not stop_pause.is_set():
                st = sh(["docker", "inspect", "--format", "{{.State.Status}} {{.State.StartedAt}}", "memvid_mindmap_worker"]).stdout.split()
                if st and st[0] == "exited":
                    seen_stop = True
                if seen_stop and st and st[0] == "running":
                    sh(["docker", "pause", "memvid_mindmap_worker"])
                    return
                time.sleep(0.1)
        th = threading.Thread(target=pause_worker_when_started, daemon=True); th.start()
        live2 = tree_hash(data)
        rc_f, out_f = script("restore_failure", "restore.sh", str(archive), "--yes")
        stop_pause.set(); th.join(5)
        asides2 = sorted(Path("/opt/memvid").glob("data.pre-restore-*"))
        new_aside = [p_ for p_ in asides2 if p_.name not in rep["restore"]["asides"]]
        rep["restore_failure"] = {"rc": rc_f, "ingress": probe(), "incident": incident.read_text() if incident.exists() else "",
                                  "marker": (data / "prestop" / "pre_stop").exists(), "roles": roles(),
                                  "new_aside": [p_.name for p_ in new_aside],
                                  "lines": [l for l in out_f.splitlines() if "HOLD" in l or "ERROR" in l or "INCIDENT" in l][-8:]}
        chk["failure_held"] = rc_f != 0 and rep["restore_failure"]["ingress"] == "closed" and rep["restore_failure"]["marker"]
        chk["failure_incident_names_both_data"] = bool(new_aside) and f"previous data at {new_aside[0]}" in rep["restore_failure"]["incident"] \
            and f"restored data in {data}" in rep["restore_failure"]["incident"]
        chk["failure_previous_data_intact"] = bool(new_aside) and tree_hash(new_aside[0]) == live2
        rc_x, out_x = script("restart_refused_on_incident", "restart.sh")
        chk["failure_restart_refused"] = rc_x != 0 and "incident is recorded" in out_x and probe() == "closed"
        chk["failure_only_closed_or_forwarded"] = set(samp.seen("restore_failure")) <= {"closed", "forwarded"} \
            and "closed" in samp.seen("restore_failure")
        # The owner's step, then restart.sh.
        samp.phase = "owner_reopen"
        sh(["docker", "unpause", "memvid_mindmap_worker"])
        incident.unlink(missing_ok=True)
        rc_o, out_o = script("owner_reopen", "restart.sh")
        rep["owner_reopen"] = {"rc": rc_o, "roles": roles(), "marker_a": readback(tok, d_a)}
        chk["owner_reopen_ok"] = rc_o == 0 and probe() == "forwarded" \
            and all(v.split() == [img, "running"] for v in rep["owner_reopen"]["roles"].values()) \
            and rep["owner_reopen"]["marker_a"] == rep["marker_a"]["readback"]
        rf = Path("/opt/memvid/deploy-receipts.log")
        rep["receipts"] = rf.read_text().splitlines() if rf.exists() else []
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:800]
    finally:
        samp.stop_.set()
        rep["timeline"] = samp.events
        sh(["docker", "unpause", "memvid_mindmap_worker"])
        sh(compose + ["down", "-v", "--remove-orphans"], env=env)
        sh(["docker", "rm", "-f", "m1restore_db"])
        if stub:
            stub.terminate()
    rep["checks"] = chk
    fails = [k for k, v in chk.items() if v is not True] + (["stopped"] if "stopped" in rep else [])
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    rep["logs"] = logs
    Path(a.out).write_text(json.dumps(rep, indent=1))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails, "checks": chk,
                      "marker_c": rep.get("marker_c", {}).get("disposition")}, indent=1))
    raise SystemExit(0 if rep["verdict"] == "pass" else 1)


if __name__ == "__main__":
    main()
