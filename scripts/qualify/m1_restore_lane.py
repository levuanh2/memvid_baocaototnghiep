#!/usr/bin/env python3
"""M1 restore qualification on real Docker (scratch runner only, fake data).

scripts/restore.sh restores the EC2 data directory from a scripts/backup.sh archive through the
controller and never reopens traffic itself. This lane runs it on a candidate stack behind the
ingress; restore_gate.py gives the verdict from the raw receipt.

  markers  A: uploaded and indexed before the backup. C: uploaded and indexed after it.
           (B, between a file capture and a PostgreSQL snapshot, does not arise: only the EC2 data
           is restored and PostgreSQL keeps running; B here is a write attempted while held.)
  restore  closed before the stop, roles stopped with exit 0 and started on the recorded image,
           the live controller state kept, HELD: a bound reader inside the backend reads A back
           before any new write, an upload through the ingress (B) is refused and not admitted,
           the read-only report disposes every PostgreSQL document (A recovered, C retry_required),
           restart.sh is refused while the record outside the data directory stands.
  owner    the owner's step as the runbook gives it: settle C (its retry is a new upload), remove
           the record, restart.sh reopens; A still reads back, C's retry is found.
  failure  a restore whose roles fail health (the worker is paused once started): HOLD, an
           incident naming both data copies, the record says FAILED, restart.sh refused.
  rename   both renames of the swap fail: the data directory is missing, the record outside it
           names the previous data and the staged copy, restart.sh refused; the owner moves the
           previous data back and reopens.
Not covered: Cloudflare, EC2, a PostgreSQL or Storage restore, the signed backup gate.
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
import restore_gate  # noqa: E402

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

    def doc(tok, topic, tag, marker=None):
        marker = marker or (f"mk{tag}" + os.urandom(4).hex())
        text = (f"Passage about {topic}. The marker word for this passage is {marker}. "
                + f"This passage explains {topic} in plain terms. " * 8 + "\nEnd.")
        c_, j_ = api("POST", "/api/documents/upload", token=tok, files=(f"restore-{a.run_id}-{tag}.txt", text))
        sid = (j_ or {}).get("document_id") or (j_ or {}).get("id")
        for _ in range(120):
            if (api("GET", f"/sources/{sid}/status", token=tok)[1] or {}).get("status") == "ready":
                break
            time.sleep(2)
        return {"upload": c_, "sid": sid, "marker": marker, "topic": topic,
                "uploaded_at": datetime.now(timezone.utc).isoformat()}

    def api_inside(method, path, token=None, body=None):
        # The bound reader: from inside the backend container, straight to the web, not through
        # the ingress, so a read works while the ingress holds traffic.
        code = ("import json,sys,urllib.request,urllib.error\n"
                "m,p,t,b=sys.argv[1:5]\n"
                "h={'Authorization':'Bearer '+t} if t else {}\n"
                "d=None\n"
                "if b:\n d=b.encode(); h['Content-Type']='application/json'\n"
                "r=urllib.request.Request('http://127.0.0.1:8080'+p,data=d,method=m,headers=h)\n"
                "try:\n with urllib.request.urlopen(r,timeout=30) as x: print(x.status); print(x.read().decode())\n"
                "except urllib.error.HTTPError as e:\n print(e.code); print(e.read().decode())\n")
        out = sh(["docker", "exec", "memvid_backend", "python3", "-c", code, method, path, token or "",
                  json.dumps(body) if body is not None else ""]).stdout
        head, _, rest = out.partition("\n")
        try:
            return int(head), json.loads(rest)
        except Exception:
            return (int(head) if head.strip().isdigit() else None), None

    def readback(tok, d, via=None):
        via = via or api
        c_s, s_ = via("GET", f"/sources/{d['sid']}/status", token=tok)
        c_q, q_ = via("POST", "/api/search", token=tok,
                      body={"query": f"The marker word for this passage is {d['marker']}.", "top_k": 3})
        res = (q_ or {}).get("results") or []
        return {"source": [c_s, (s_ or {}).get("status")], "search_http": c_q,
                "hits": [r_.get("document_id") for r_ in res], "marker_top": bool(res) and d["marker"] in (res[0].get("text") or ""),
                "chunks": psql(f"SELECT count(*) FROM document_chunks WHERE document_id = '{d['sid']}'")}

    def tree_hash(root: Path, skip=("prestop",)):
        # Every file but prestop/ and the SQLite files (the web checkpoints them as it stops);
        # the claim is scoped to those files (Personal Dot 6483533350).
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
        rep["register"] = {"http": c_reg, "token_present": bool(tok)}

        state_file = Path("/opt/memvid/restore-awaiting-owner")

        def doc_ids():
            return sorted(psql("SELECT id::text FROM documents"))

        def restart(name):
            rc_, out_ = script(name, "restart.sh")
            return {"rc": rc_, "out": out_[-1500:], "probe": probe()}

        def report_offline():
            # The read-only report from a throwaway container on the restored index, mounted
            # read-only, so it runs whether or not the roles are up.
            out_ = sh(["docker", "run", "--rm", "--env-file", "/opt/memvid/env/.env",
                       "-v", "/opt/memvid/data/index:/app/index:ro", sel,
                       "python", "-m", "scripts.restore_reconcile"]).stdout
            try:
                return json.loads(out_)
            except Exception:
                return None

        def owner_reconcile(name):
            """After every actual swap: a report on every PostgreSQL document; each retry_required
            one settled through the application (its owner's delete via the bound reader, only
            while the backend runs); a fresh clean report; only then the records go and
            restart.sh reopens. An unclean report keeps the HOLD (Dot Business 8003125064)."""
            res = {"pg_document_ids": doc_ids(), "report_before": report_offline(), "settled": {}}
            # Diagnostic part, before anything is settled: held, records in place.
            res["probe_while_unclean"] = probe()
            res["record_present_while_unclean"] = state_file.exists()
            for d in (res["report_before"] or {}).get("documents", []):
                if d["disposition"] == "retry_required":
                    c_, j_ = api_inside("DELETE", f"/api/documents/{d['document_id']}", token=tok)
                    res["settled"][d["document_id"]] = [c_, (j_ or {}).get("status")]
            res["report_after"] = report_offline()
            res["pg_document_ids_after"] = doc_ids()
            res["probe_before_reopen"] = probe()
            if (res["report_after"] or {}).get("clean") is True:
                state_file.unlink(missing_ok=True); incident.unlink(missing_ok=True)
                x_ = restart(name)
                res.update({"restart_rc": x_["rc"], "probe": x_["probe"], "readback_a": readback(tok, d_a)})
            else:
                res.update({"restart_rc": None, "probe": probe(), "blocked": True})
            return res

        # A, then the backup, then C.
        d_a = doc(tok, "lighthouse lens grinding", "a")
        rep["marker_a"] = {**d_a, "readback": readback(tok, d_a)}
        backup_started = datetime.now(timezone.utc).isoformat()
        rc_b, out_b = script("backup", "backup.sh")
        archives = sorted(Path("/opt/memvid/backups").glob("memvid-data-*.tar.gz"))
        rep["backup"] = {"rc": rc_b, "started": backup_started, "finished": datetime.now(timezone.utc).isoformat(),
                         "archives": [p_.name for p_ in archives]}
        if rc_b or len(archives) != 1:
            raise RuntimeError("backup failed: " + out_b[-600:])
        archive = archives[-1]
        time.sleep(1)
        d_c = doc(tok, "glacier ice core sampling", "c")
        rep["marker_c"] = {**d_c, "readback_before_restore": readback(tok, d_c)}
        cut_before = cut.read_text()
        live_hash = tree_hash(data)

        # Restore: ends HELD.
        samp.phase = "restore"
        t0 = time.time()
        rc_r, out_r = script("restore", "restore.sh", str(archive), "--yes")
        t1 = time.time()
        asides = sorted(Path("/opt/memvid").glob("data.pre-restore-*"))
        arch_state = sorted(Path("/opt/memvid").glob(".restore-archive-prestop-*"))
        reports = sorted(Path("/opt/memvid").glob("restore-reconcile-*.json"))
        r = {"rc": rc_r, "out_tail": out_r[-1500:], "probe_after": probe(), "events": events(t0 - 1, t1 + 1),
             "roles": roles(), "asides": [p_.name for p_ in asides], "archive_state": [p_.name for p_ in arch_state],
             "state_text": state_file.read_text() if state_file.exists() else "",
             "cut_before": cut_before, "cut_after": cut.read_text() if cut.exists() else None,
             "archive_cut": (arch_state[0] / "ingress_owns_8080").read_text() if arch_state and (arch_state[0] / "ingress_owns_8080").exists() else None,
             "live_hash": live_hash, "aside_hash": tree_hash(asides[0]) if len(asides) == 1 else None,
             "report": (lambda t: json.loads(t) if t.strip() else None)(reports[-1].read_text()) if reports else None, "pg_document_ids": doc_ids()}
        # Held: the bound reader first, before any write is attempted.
        r["bound_readback_a"] = readback(tok, d_a, via=api_inside)
        r["bound_readback_c"] = readback(tok, d_c, via=api_inside)
        r["bound_readback_before_writes"] = r["pg_document_ids"] == doc_ids()
        before = doc_ids()
        c_bw, _ = api("POST", "/api/documents/upload", token=tok, files=(f"restore-{a.run_id}-b.txt", "Passage B, while held."))
        time.sleep(3)
        r["b_attempt"] = {"http": c_bw, "docs_before": len(before), "docs_after": len(doc_ids())}
        r["restart_while_held"] = restart("restart_while_held")
        rep["restore"] = r

        # The owner. Diagnostic first: C is retry_required, so the report is not clean and the owner
        # does not reopen (Dot Business 8002185723). Then the owner settles C through the
        # application while traffic is held: its owner's delete through the bound reader (a soft
        # delete; the rows and their ids stay taken). A fresh report must be clean before the
        # reopen; C's retry must get an id above every PostgreSQL id, held by one row.
        samp.phase = "owner"
        rpt = r["report"] or {"documents": []}
        o = {"dispositions": {d["document_id"]: d["disposition"] for d in rpt["documents"]},
             "first_report_clean": rpt.get("clean"), "reopen_blocked_by_report": rpt.get("clean") is not True,
             "probe_while_blocked": probe(), "state_present_while_blocked": state_file.exists()}
        old_c_ids = psql(f"SELECT embedding_id FROM document_chunks WHERE document_id = '{d_c['sid']}' ORDER BY embedding_id")
        c_del, j_del = api_inside("DELETE", f"/api/documents/{d_c['sid']}", token=tok)
        o["owner_settles_c"] = {"old_c_embedding_ids": old_c_ids, "delete_http": c_del,
                                "delete_status": (j_del or {}).get("status"),
                                "rows_after": psql(f"SELECT count(*) FROM document_chunks WHERE document_id = '{d_c['sid']}'")}
        out_rep = sh(["docker", "exec", "memvid_backend", "python", "-m", "scripts.restore_reconcile"]).stdout
        try:
            o["report_after_remediation"] = json.loads(out_rep)
        except Exception:
            o["report_after_remediation"] = None
        o["pg_document_ids_after_remediation"] = doc_ids()
        o["probe_before_reopen"] = probe()
        if (o["report_after_remediation"] or {}).get("clean") is True:
            state_file.unlink()
        o["state_present_at_reopen"] = state_file.exists()
        x = restart("owner_reopen")
        o.update({"restart_rc": x["rc"], "probe": x["probe"], "roles": roles(), "readback_a": readback(tok, d_a)})
        if x["rc"] == 0:
            retry = doc(tok, d_c["topic"], "c", marker=d_c["marker"])
            o["c_retry"] = {**retry, "readback": readback(tok, retry)}
            ids = psql(f"SELECT embedding_id FROM document_chunks WHERE document_id = '{retry['sid']}'")
            o["c_retry"]["embedding_ids"] = ids
            o["c_retry"]["rows_per_id"] = {i: int((psql(f"SELECT count(*) FROM document_chunks WHERE embedding_id = '{i}'") or ["0"])[0]) for i in ids}
        rep["owner"] = o

        # Failure: a second restore whose backend fails health (paused once it starts again).
        samp.phase = "restore_failure"
        stop_pause = threading.Event()

        def pause_worker_when_started():
            seen_stop = False
            while not stop_pause.is_set():
                st_ = sh(["docker", "inspect", "--format", "{{.State.Status}}", "memvid_backend"]).stdout.strip()
                if st_ == "exited":
                    seen_stop = True
                if seen_stop and st_ == "running":
                    sh(["docker", "pause", "memvid_backend"])
                    return
                time.sleep(0.1)
        th = threading.Thread(target=pause_worker_when_started, daemon=True); th.start()
        live2 = tree_hash(data)
        env["MEMVID_HEALTH_TIMEOUT_SEC"] = "40"
        rc_f, out_f = script("restore_failure", "restore.sh", str(archive), "--yes")
        env["MEMVID_HEALTH_TIMEOUT_SEC"] = "300"
        stop_pause.set(); th.join(5)
        new_aside = [p_.name for p_ in sorted(Path("/opt/memvid").glob("data.pre-restore-*")) if p_.name not in r["asides"]]
        f = {"rc": rc_f, "probe": probe(), "incident": incident.read_text() if incident.exists() else "",
             "marker": (data / "prestop" / "pre_stop").exists(), "roles": roles(), "new_aside": new_aside,
             "state_text": state_file.read_text() if state_file.exists() else "",
             "live_hash": live2, "aside_hash": tree_hash(Path("/opt/memvid") / new_aside[0]) if new_aside else None,
             "lines": [l for l in out_f.splitlines() if "HOLD" in l or "ERROR" in l or "INCIDENT" in l][-8:]}
        f["restart"] = restart("restart_after_failure")
        rep["restore_failure"] = f
        samp.phase = "owner_after_failure"
        sh(["docker", "unpause", "memvid_backend"])
        time.sleep(2)
        rep["owner_after_failure"] = owner_reconcile("owner_after_failure")

        # Both renames of the swap fail: mv refuses any move onto the data directory.
        samp.phase = "rename_failure"
        shim = Path("/opt/memvid-shim"); shim.mkdir(exist_ok=True)
        (shim / "mv").write_text('#!/usr/bin/env bash\nfor x in "$@"; do last="$x"; done\n'
                                 '[ "$last" = /opt/memvid/data ] && { echo "mv: refused by the lane" >&2; exit 1; }\n'
                                 'exec /bin/mv "$@"\n')
        os.chmod(shim / "mv", 0o755)
        live3 = tree_hash(data)
        known = {p_.name for p_ in Path("/opt/memvid").glob("data.pre-restore-*")}
        env_saved = env["PATH"]; env["PATH"] = f"{shim}:{env_saved}"
        rc_n, out_n = script("rename_failure", "restore.sh", str(archive), "--yes")
        env["PATH"] = env_saved
        na = [p_.name for p_ in sorted(Path("/opt/memvid").glob("data.pre-restore-*")) if p_.name not in known]
        st_text = state_file.read_text() if state_file.exists() else ""
        stages = [p_ for p_ in Path("/opt/memvid").glob(".restore-*") if p_.is_dir() and not p_.name.startswith(".restore-archive-")]
        n = {"rc": rc_n, "data_missing": not data.exists(), "aside": na[0] if na else "", "state_text": st_text,
             "staged_kept": any((p_ / "data").is_dir() and f"restored copy at {p_}/data" in st_text for p_ in stages),
             "live_hash": live3, "aside_hash": tree_hash(Path("/opt/memvid") / na[0]) if na else None,
             "lines": out_n.splitlines()[-6:]}
        n["restart"] = restart("restart_after_rename_failure")
        rep["rename_failure"] = n
        samp.phase = "owner_after_rename"
        if na and not data.exists():
            os.rename(Path("/opt/memvid") / na[0], data)
        rep["owner_after_rename"] = owner_reconcile("owner_after_rename")
        rf = Path("/opt/memvid/deploy-receipts.log")
        rep["receipts"] = rf.read_text().splitlines() if rf.exists() else []
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:800]
    finally:
        samp.stop_.set()
        rep["timeline"] = samp.events
        sh(["docker", "unpause", "memvid_backend"])
        sh(compose + ["down", "-v", "--remove-orphans"], env=env)
        sh(["docker", "rm", "-f", "m1restore_db"])
        if stub:
            stub.terminate()
    rep["setup_checks"] = chk
    chk = {**chk, **restore_gate.evaluate(rep, {"app_sha": a.app_sha, "run_id": a.run_id, "image": img})}
    rep["checks"] = chk
    fails = [k for k, v in chk.items() if v is not True]
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    rep["logs"] = logs
    Path(a.out).write_text(json.dumps(rep, indent=1))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails, "checks": chk}, indent=1))
    raise SystemExit(0 if rep["verdict"] == "pass" else 1)


if __name__ == "__main__":
    main()
