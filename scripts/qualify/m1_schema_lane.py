#!/usr/bin/env python3
"""M1 schema-change qualification on real Docker (scratch runner only, fake data).

Three images: A (the candidate), B (A plus one fixture Alembic revision that adds a table and
a nullable column) and C (B plus one fixture revision that writes and then fails). The fixture
revisions are written by this lane into a throwaway build context; they never enter the
repository's alembic/versions.

Phases, all through the controller in scripts/_lib.sh with the same steps as deploy.sh 5c-7
(withdraw_before_mutation, scripts.run_migrations --moi-truong production, scripts.verify_db_schema,
activate_replacement, health.sh, reopen_traffic):
  forward  A -> B: the old roles are stopped before the first migration container starts, the
           schema reaches B's revision, the roles run B, data written on A is still read.
  abort    B -> C: the migration fails, the controller holds (ingress closed, roles stopped,
           nothing started on a half-migrated schema), the database is unchanged (PostgreSQL
           rolls the revision back), then restart.sh brings B back and the same readbacks pass.
The backup gate (deploy.sh step 5a) is not part of this lane: it needs a signed manifest of real
backups, and the restore of one is a separate lane.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from m1_controller_lane import Sampler, probe, sh  # noqa: E402

DB = "m1schema"          # not *_test: run_migrations runs in production mode, as deploy.sh does
PG_HOST = "172.17.0.1"   # the bridge gateway: not a test host name either
REV_B = "m1fx_add_note"
REV_C = "m1fx_fail"

FIX_B = '''"""M1 qualification fixture: add a table and a nullable column (scratch only)."""
from alembic import op
import sqlalchemy as sa

revision = "{rev}"
down_revision = "{down}"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("m1_fixture_rows", sa.Column("id", sa.Integer, primary_key=True), sa.Column("note", sa.Text))
    op.add_column("documents", sa.Column("m1_fixture_note", sa.Text, nullable=True))


def downgrade():
    op.drop_column("documents", "m1_fixture_note")
    op.drop_table("m1_fixture_rows")
'''
FIX_C = '''"""M1 qualification fixture: write, then fail inside the migration (scratch only)."""
from alembic import op
import sqlalchemy as sa

revision = "{rev}"
down_revision = "{down}"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("m1_fixture_fail", sa.Column("id", sa.Integer, primary_key=True))
    op.execute("INSERT INTO m1_fixture_rows(note) VALUES ('partial')")
    print("M1FX_REACHED {nonce} after the DDL and the INSERT", flush=True)
    raise RuntimeError("M1FX_FORCED {nonce}")


def downgrade():
    pass
'''


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--image", "--postgres-ref", "--app-sha", "--workspace", "--out", "--stub", "--run-id"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    ws = Path(a.workspace).resolve()
    img_a = sh(["docker", "image", "inspect", a.image, "--format", "{{.Id}}"]).stdout.strip()
    rep: dict = {"run_id": a.run_id, "app_sha": a.app_sha, "image_a": img_a,
                 "record": "M1 schema-change qualification on real Docker (runner only, fake data, fixture revisions)",
                 "not_a_claim_about": ["Cloudflare", "EC2", "production", "deploy.sh end to end",
                                       "the backup gate", "a restore"],
                 "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    chk, logs = {}, {}
    db_url = f"postgresql://postgres@{PG_HOST}:5432/{DB}"
    env = {k: v for k, v in os.environ.items() if not k.startswith("MEMVID_")}
    env.update({"MEMVID_ENV_FILE": "/opt/memvid/env/.env", "MEMVID_DATA_DIR": "/opt/memvid/data",
                "MEMVID_MIGRATION_ENV_FILE": "/opt/memvid/env/migration.env", "MEMVID_BACKUP_DIR": "/opt/memvid/backups",
                "MEMVID_LOCK_FILE": "/opt/memvid/deploy.lock", "MEMVID_DEPLOY_RECEIPTS": "/opt/memvid/deploy-receipts.log",
                "MEMVID_HEALTH_TIMEOUT_SEC": "300", "MEMVID_REOPEN_TIMEOUT_SEC": "240",
                "APP_BUILD_SHA": a.app_sha, "BACKEND_IMAGE": f"memvid-backend:{a.app_sha}",
                "MEMVID_BACKEND_IMAGE": f"memvid-backend:{a.app_sha}"})
    sel = f"memvid-backend:{a.app_sha}"   # the local tag the controller and restart.sh run

    rep["selected"] = []

    def select(tag, why=""):
        # As use_registry_image does on a host: the selected image under the commit's local tag.
        sh(["docker", "tag", tag, sel], check=True)
        rep["selected"].append({"for": why, "tag": sel,
                                "id": sh(["docker", "image", "inspect", sel, "--format", "{{.Id}}"]).stdout.strip()})
    compose = ["docker", "compose", "-f", str(ws / "docker-compose.prod.yml"), "--env-file", "/opt/memvid/env/.env"]

    def lib(name, body, image_tag):
        select(image_tag, name)
        e = dict(env)
        p = subprocess.run(["bash", "-c", f'set -euo pipefail\nsource "{ws}/scripts/_lib.sh"\n{body}\n'],
                           cwd=ws, env=e, capture_output=True, text=True)
        logs[name] = (p.stdout + p.stderr)[-8000:]
        return p.returncode, p.stdout + p.stderr

    def script(name, path, image_tag):
        select(image_tag, name)
        p = subprocess.run(["bash", str(ws / "scripts" / path)], cwd=ws, env=dict(env),
                           capture_output=True, text=True)
        logs[name] = (p.stdout + p.stderr)[-8000:]
        return p.returncode, p.stdout + p.stderr

    def psql(sql):
        return sh(["docker", "exec", "m1schema_db", "psql", "-U", "postgres", "-d", DB, "-tAc", sql]).stdout.strip().splitlines()

    def api(method, path, token=None, body=None, files=None):
        import urllib.request, urllib.error
        h, data = {}, None
        if token:
            h["Authorization"] = "Bearer " + token
        if body is not None:
            data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
        if files is not None:
            bnd = "----m1schema" + os.urandom(4).hex(); name, content = files
            data = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                    f"Content-Type: text/plain\r\n\r\n").encode() + content.encode() + f"\r\n--{bnd}--\r\n".encode()
            h["Content-Type"] = f"multipart/form-data; boundary={bnd}"
        req = urllib.request.Request("http://127.0.0.1:8080" + path, data=data, method=method, headers=h)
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
        return {c: sh(["docker", "inspect", "--format", "{{.Image}} {{.State.Status}}", c]).stdout.strip()
                for c in ("memvid_backend", "memvid_mindmap_worker")}

    def events(since, until):
        out = []
        for line in sh(["docker", "events", "--since", f"{since:.3f}", "--until", f"{until:.3f}",
                        "--filter", "type=container", "--format", "{{json .}}"]).stdout.splitlines():
            try:
                j = json.loads(line)
            except Exception:
                continue
            act = (j.get("Actor") or {}).get("Attributes") or {}
            if j.get("Action") in ("start", "die"):
                out.append({"t": int(j.get("timeNano") or 0), "action": j["Action"], "name": act.get("name"),
                            "id": j.get("id") or (j.get("Actor") or {}).get("ID"),
                            "image": act.get("image"), "exitCode": act.get("exitCode"),
                            "oneoff": act.get("com.docker.compose.oneoff"), "service": act.get("com.docker.compose.service")})
        return out

    def readback(tok, sid, marker):
        c_s, s_ = api("GET", f"/sources/{sid}/status", token=tok)
        c_q, q_ = api("POST", "/api/search", token=tok, body={"query": f"The marker word for this passage is {marker}.", "top_k": 3})
        res = (q_ or {}).get("results") or []
        return {"source": [c_s, (s_ or {}).get("status")], "search_http": c_q,
                "top": [(r_.get("document_id"), marker in (r_.get("text") or "")) for r_ in res[:1]]}

    # Fail closed unless this is a disposable hosted runner with nothing of ours already there:
    # the lane writes /opt/memvid, runs compose down -v and a host-network database.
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
        print(json.dumps({"verdict": "fail", "preflight": pre}))
        raise SystemExit(1)
    samp = Sampler()
    stub = None
    build = Path(tempfile.mkdtemp(prefix="m1schema-build-"))
    try:
        # Images B and C: the fixture revisions on top of A, in a throwaway build context.
        heads = sh(["docker", "run", "--rm", "--entrypoint", "python", a.image, "-m", "alembic", "heads"])
        head_a = (heads.stdout.split() or [""])[0]
        rep["head_a"] = head_a
        if not head_a or len(heads.stdout.strip().splitlines()) != 1:
            raise RuntimeError("image A does not have exactly one Alembic head: " + heads.stdout[-300:] + heads.stderr[-300:])
        (build / "b").mkdir(); (build / "c").mkdir()
        (build / "b" / f"{REV_B}.py").write_text(FIX_B.format(rev=REV_B, down=head_a))
        (build / "b" / "Dockerfile").write_text(f"FROM {a.image}\nCOPY {REV_B}.py /app/alembic/versions/{REV_B}.py\n")
        nonce = os.urandom(6).hex()
        rep["fixture_c_nonce"] = nonce
        (build / "c" / f"{REV_C}.py").write_text(FIX_C.format(rev=REV_C, down=REV_B, nonce=nonce))
        (build / "c" / "Dockerfile").write_text(f"FROM m1schema/b:1\nCOPY {REV_C}.py /app/alembic/versions/{REV_C}.py\n")
        sh(["docker", "tag", a.image, "m1schema/a:1"], check=True)
        sh(["docker", "tag", a.image, sel], check=True)
        sh(["docker", "build", "-q", "-t", "m1schema/b:1", str(build / "b")], check=True)
        sh(["docker", "build", "-q", "-t", "m1schema/c:1", str(build / "c")], check=True)
        img_b = sh(["docker", "image", "inspect", "m1schema/b:1", "--format", "{{.Id}}"]).stdout.strip()
        img_c = sh(["docker", "image", "inspect", "m1schema/c:1", "--format", "{{.Id}}"]).stdout.strip()
        rep.update({"image_b": img_b, "image_c": img_c})

        # Listens on loopback and the bridge gateway only, never the runner's public interface.
        sh(["docker", "run", "-d", "--name", "m1schema_db", "--network", "host", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
            "-e", f"POSTGRES_DB={DB}", "--tmpfs", "/var/lib/postgresql/data", a.postgres_ref,
            "-c", f"listen_addresses=127.0.0.1,{PG_HOST}"], check=True)
        for _ in range(120):
            if sh(["docker", "exec", "m1schema_db", "pg_isready", "-h", "127.0.0.1", "-U", "postgres", "-d", DB]).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        # Read after readiness, with its exit code (Personal Dot 6486111350): the setting the
        # server actually runs with, recorded but not a gate check.
        p_ = sh(["docker", "exec", "m1schema_db", "psql", "-U", "postgres", "-d", DB, "-tAc", "SHOW listen_addresses"])
        rep["pg_listen"] = {"rc": p_.returncode, "value": p_.stdout.strip()}
        Path("/opt/memvid/env/.env").write_text("\n".join([
            f"DATABASE_URL={db_url}", "SUPABASE_URL=http://127.0.0.1:9", "SUPABASE_SECRET_KEY=dummy",
            "SUPABASE_STORAGE_BUCKET=dummy", "AUTH_SECRET=m1schema-throwaway-" + os.urandom(8).hex(),
            "GEMINI_API_KEY=dummy", "FPT_AI_API_KEY=dummy", f"ALEMBIC_PRODUCTION_HOST={PG_HOST}",
            f"ALEMBIC_PRODUCTION_DB={DB}", "INGRESS_TRUSTED_PROXIES=192.0.2.0/24",
            "TRUSTED_PROXY_CIDRS=192.0.2.0/24,172.31.250.2/32", "SKIP_DOTENV=1", "LANG=C.UTF-8",
            "AUTH_PROTECT_APP_APIS=true", "HITL_ENABLED=off", "QUEUE_ENABLED=false", "LATE_CHUNKING=0",
            "EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2", "OLLAMA_HOST=http://172.17.0.1:11434",
            "GUIDED_WORKER_POLL_SECONDS=1", ""]))
        Path("/opt/memvid/env/migration.env").write_text(f"MIGRATION_DATABASE_URL={db_url}\n")
        os.chmod("/opt/memvid/env/migration.env", 0o600)
        # The first schema through the production entry point deploy.sh uses, on image A.
        rc, out = lib("migrate_a", "compose_migration backend python -m scripts.run_migrations --moi-truong production",
                      "m1schema/a:1")
        rep["migrate_a_rc"] = rc
        rep["version_after_a"] = psql("SELECT version_num FROM alembic_version")
        if rc or rep["version_after_a"] != [head_a]:
            raise RuntimeError("first migration on A failed: " + out[-800:])
        stub = subprocess.Popen(["python3", "-I", a.stub], env=dict(os.environ, STUB_PORT="11434"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Path("/opt/memvid/data/prestop/ingress_owns_8080").write_text(
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "\n")
        samp.start()
        select("m1schema/a:1", "start_a")
        r = sh(compose + ["up", "-d"], env=env)
        if r.returncode:
            raise RuntimeError("compose up on A failed: " + r.stderr[-600:])
        for _ in range(200):
            if probe() == "forwarded":
                break
            time.sleep(2)
        chk["a_serving"] = probe() == "forwarded"
        sh(["bash", "-c", f'printf "%s scratch-start %s ref=m1schema/a:1 image=%s\\n" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" '
                          f'"{a.app_sha}" "$(docker inspect --format "{{{{.Image}}}}" memvid_backend)" >>/opt/memvid/deploy-receipts.log'])
        rep["roles_on_a"] = roles()

        # Data written on A.
        c_reg, j_reg = api("POST", "/auth/register", body={"email": f"owner-{a.run_id}@example.invalid",
                                                           "password": "qualify-" + os.urandom(6).hex()})
        tok = (j_reg or {}).get("token")
        marker = "mks" + os.urandom(4).hex()
        text = (f"Passage about lighthouse lens grinding. The marker word for this passage is {marker}. "
                + "This passage explains lighthouse lens grinding in plain terms. " * 8 + "\nEnd.")
        c_up, j_up = api("POST", "/api/documents/upload", token=tok, files=(f"schema-{a.run_id}.txt", text))
        sid = (j_up or {}).get("document_id") or (j_up or {}).get("id")
        for _ in range(120):
            if (api("GET", f"/sources/{sid}/status", token=tok)[1] or {}).get("status") == "ready":
                break
            time.sleep(2)
        rb_a = readback(tok, sid, marker)
        rep["data_on_a"] = {"register": c_reg, "upload": c_up, "sid": sid, "readback": rb_a}
        chk["a_data_readable"] = rb_a == {"source": [200, "ready"], "search_http": 200, "top": [(sid, True)]}

        body = f"""
trap 'rc=$?; [ $rc -ne 0 ] && hold_after_failure; exit $rc' EXIT
withdraw_before_mutation
compose_migration backend python -m scripts.run_migrations --moi-truong production
compose_migration backend python -m scripts.verify_db_schema --moi-truong production \\
  || die "database verification failed after migration; HOLD kept"
activate_replacement
"{ws}/scripts/health.sh"
reopen_traffic
record_receipt scratch-schema
controller_done
"""
        # Forward: A -> B.
        samp.phase = "forward"
        t0 = time.time()
        rc_f, out_f = lib("forward", body, "m1schema/b:1")
        t1 = time.time()
        ev_f = events(t0 - 1, t1 + 1)
        rep["forward"] = {"rc": rc_f, "events": ev_f, "roles": roles(),
                          "version": psql("SELECT version_num FROM alembic_version"),
                          "fixture_table": psql("SELECT to_regclass('public.m1_fixture_rows') IS NOT NULL"),
                          "fixture_column": psql("SELECT count(*) FROM information_schema.columns WHERE table_name = 'documents' "
                                                 "AND column_name = 'm1_fixture_note'")}
        rb_b = readback(tok, sid, marker)
        rep["forward"]["readback_old_data"] = rb_b
        old_dies = [e for e in ev_f if e["action"] == "die" and e["name"] in ("memvid_backend", "memvid_mindmap_worker")
                    and e["image"] in (sel, "m1schema/a:1", img_a)]
        mig_starts = [e for e in ev_f if e["action"] == "start" and e["name"] not in
                      ("memvid_backend", "memvid_mindmap_worker", "memvid_ingress")]
        new_starts = [e for e in ev_f if e["action"] == "start" and e["name"] in ("memvid_backend", "memvid_mindmap_worker")]
        rep["forward"]["first_migration_start_ns"] = min((e["t"] for e in mig_starts), default=None)
        rep["forward"]["last_old_role_die_ns"] = max((e["t"] for e in old_dies), default=None)
        chk["forward_ok"] = rc_f == 0 and "ingress forwarding to the replacement again" in out_f
        chk["forward_old_roles_stopped_cleanly_before_migration"] = len(old_dies) == 2 \
            and all(e["exitCode"] == "0" for e in old_dies) and bool(mig_starts) \
            and max(e["t"] for e in old_dies) < min(e["t"] for e in mig_starts)
        one_shots = {}
        for e in ev_f:
            if e["name"] not in ("memvid_backend", "memvid_mindmap_worker", "memvid_ingress"):
                one_shots.setdefault(e["id"], {})[e["action"]] = e
        rep["forward"]["one_shots"] = [{"id": (k or "")[:12], "start": v.get("start", {}).get("t"),
                                        "die": v.get("die", {}).get("t"), "exit": v.get("die", {}).get("exitCode")}
                                       for k, v in one_shots.items()]
        chk["forward_roles_started_after_migration"] = len(new_starts) == 2 and len(one_shots) == 2 \
            and all("start" in v and "die" in v and v["die"]["exitCode"] == "0" for v in one_shots.values()) \
            and min(e["t"] for e in new_starts) > max(v["die"]["t"] for v in one_shots.values())
        chk["forward_schema_at_b"] = rep["forward"]["version"] == [REV_B] and rep["forward"]["fixture_table"] == ["t"] \
            and rep["forward"]["fixture_column"] == ["1"]
        chk["forward_roles_on_b"] = all(v.split() == [img_b, "running"] for v in rep["forward"]["roles"].values())
        chk["forward_old_data_readable"] = rb_b == rb_a
        chk["forward_only_closed_or_forwarded"] = set(samp.seen("forward")) == {"closed", "forwarded"}

        # Abort: B -> C, the migration fails inside its transaction.
        samp.phase = "abort"
        t0 = time.time()
        rc_x, out_x = lib("abort", body, "m1schema/c:1")
        t1 = time.time()
        rep["abort"] = {"rc": rc_x, "events": events(t0 - 1, t1 + 1), "roles": roles(), "ingress": probe(),
                        "marker": Path("/opt/memvid/data/prestop/pre_stop").exists(),
                        "version": psql("SELECT version_num FROM alembic_version"),
                        "fail_table": psql("SELECT to_regclass('public.m1_fixture_fail') IS NOT NULL"),
                        "partial_rows": psql("SELECT count(*) FROM m1_fixture_rows"),
                        "lines": [l for l in out_x.splitlines() if "HOLD" in l or "ERROR" in l or "fixture" in l][-8:],
                        "output_tail": out_x[-6000:]}
        c_starts = [e for e in rep["abort"]["events"] if e["action"] == "start"
                    and e["name"] in ("memvid_backend", "memvid_mindmap_worker")]
        x_shots = {}
        for e in rep["abort"]["events"]:
            if e["name"] not in ("memvid_backend", "memvid_mindmap_worker", "memvid_ingress"):
                x_shots.setdefault(e["id"], {})[e["action"]] = e
        rep["abort"]["one_shots"] = [{"id": (k or "")[:12], "start": v.get("start", {}).get("t"),
                                      "die": v.get("die", {}).get("t"), "exit": v.get("die", {}).get("exitCode")}
                                     for k, v in x_shots.items()]
        rep["abort"]["reached_forced_error"] = f"M1FX_REACHED {nonce} after the DDL and the INSERT" in out_x \
            and f"RuntimeError: M1FX_FORCED {nonce}" in out_x
        rep["abort"]["b_schema_kept"] = {"table": psql("SELECT to_regclass('public.m1_fixture_rows') IS NOT NULL"),
                                         "column": psql("SELECT count(*) FROM information_schema.columns WHERE "
                                                        "table_name = 'documents' AND column_name = 'm1_fixture_note'")}
        rep["abort"]["readback_old_data"] = None   # read after recovery: the ingress is closed here
        chk["abort_c_migration_reached_its_error"] = rep["abort"]["reached_forced_error"] and len(x_shots) == 1 \
            and all("start" in v and "die" in v and v["die"]["exitCode"] == "1" for v in x_shots.values())
        chk["abort_held"] = rc_x != 0 and rep["abort"]["marker"] and rep["abort"]["ingress"] == "closed" \
            and "HOLD confirmed" in out_x
        chk["abort_nothing_started_on_c"] = not c_starts \
            and all(v.split()[1] != "running" for v in rep["abort"]["roles"].values())
        chk["abort_database_unchanged"] = rep["abort"]["version"] == [REV_B] and rep["abort"]["fail_table"] == ["f"] \
            and rep["abort"]["partial_rows"] == ["0"] and rep["abort"]["b_schema_kept"] == {"table": ["t"], "column": ["1"]}
        chk["abort_only_closed_or_forwarded"] = bool(samp.seen("abort")) and set(samp.seen("abort")) <= {"closed", "forwarded"} \
            and samp.events and samp.events[-1][1] == "abort" and samp.events[-1][2] == "closed"

        # Forward only: back on B through restart.sh. The owner re-selects the recorded image (on a
        # host: the recorded digest pulled again), so restart.sh's own checks see B.
        samp.phase = "recover"
        rc_r, out_r = script("recover", "restart.sh", "m1schema/b:1")
        rb_r = readback(tok, sid, marker)
        rep["recover"] = {"rc": rc_r, "roles": roles(), "readback_old_data": rb_r,
                          "version": psql("SELECT version_num FROM alembic_version")}
        chk["recover_reopened_on_b"] = rc_r == 0 and probe() == "forwarded" \
            and all(v.split() == [img_b, "running"] for v in rep["recover"]["roles"].values()) \
            and rep["recover"]["version"] == [REV_B]
        chk["recover_old_data_readable"] = rb_r == rb_a
        # Its own subject and marker, so it cannot tie with the document written on A.
        marker2 = "mkt" + os.urandom(4).hex()
        text2 = (f"Passage about glacier ice core sampling. The marker word for this passage is {marker2}. "
                 + "This passage explains glacier ice core sampling in plain terms. " * 8 + "\nEnd.")
        c2, j2 = api("POST", "/api/documents/upload", token=tok, files=(f"schema-{a.run_id}-2.txt", text2))
        sid2 = (j2 or {}).get("document_id") or (j2 or {}).get("id")
        for _ in range(120):
            if (api("GET", f"/sources/{sid2}/status", token=tok)[1] or {}).get("status") == "ready":
                break
            time.sleep(2)
        rb_n = readback(tok, sid2, marker2)
        rep["recover"]["new_upload"] = {"upload": c2, "sid": sid2, "readback": rb_n}
        chk["recover_new_upload_works"] = c2 in (200, 201, 202) and bool(sid2) \
            and rb_n == {"source": [200, "ready"], "search_http": 200, "top": [(sid2, True)]}
        chk["recover_only_closed_or_forwarded"] = bool(samp.seen("recover")) and set(samp.seen("recover")) <= {"closed", "forwarded"} \
            and "forwarded" in samp.seen("recover")
        rf = Path("/opt/memvid/deploy-receipts.log")
        rep["receipts"] = rf.read_text().splitlines() if rf.exists() else []
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:800]
    finally:
        samp.stop_.set()
        rep["timeline"] = samp.events
        sh(compose + ["down", "-v", "--remove-orphans"], env=env)
        sh(["docker", "rm", "-f", "m1schema_db"])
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
