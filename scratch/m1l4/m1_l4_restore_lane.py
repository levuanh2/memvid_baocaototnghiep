#!/usr/bin/env python3
"""M1 L-M1-4r: database restore lane on the EXACT candidate image (test evidence, fake data).

Personal Dot (#350 6434305100) asked for restore on the exact image. The RG-12 restore
harness from #330 ran roles from an rg01 wrapper layer (guarded entrypoint) built over an
earlier candidate. This lane runs web with the image's own CMD and the Guided worker with
``python -m app.jobs.guided_worker``, from the one image the workflow built, and keeps the
RG-12 cases:

Capture on a disposable source database migrated by the candidate: user and document A via
the app's own code, a REPEATABLE READ snapshot, document B after it, ``pg_dump --snapshot``
(A without B); plus ``pre_a`` (before A), ``after_b`` (no snapshot) and ``corrupt`` (the
snapshot archive cut in half).

Each case: stop both roles, restore one archive into a FRESH database with
``pg_restore --single-transaction --exit-on-error``, start the roles bound to the database the
case names, then check before admission: both roles' DATABASE_URL and JOBS_DATABASE_URL name
the target; every PostgreSQL session from each role's address is on the target; the worker
heartbeat advances in the target; ``/health`` revision is the candidate; ``/ready`` shows only
the fake-provider reason; an authenticated ``GET /api/documents`` lists A and not B and the
same read without a token is 401. Only a case that passes everything is admitted, and only a
successful restore writes a ledger line.

Cases: restore_db_activation (admitted, ledger), restore_db_recovery (corrupt archive fails to
restore; roles go back to the previous target, checked the same way and admitted, no ledger),
data_only_db_restore (restored, nothing started, not admitted), and four blocked controls:
neg_wrong_target (roles on a decoy restored from the same archive), neg_missing_a (pre_a),
neg_unexpected_b (after_b), neg_failed_read (documents table renamed after restore).
Not a release, rollback or RTO/RPO claim; no production data or configuration.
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
spec = importlib.util.spec_from_file_location("upx", HERE / "m1_upload_executor_rehearsal.py")
upx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upx)
sh, docker, inspect, env_args, role_env = upx.sh, upx.docker, upx.inspect, upx.env_args, upx.role_env

MAINT_DB = "postgres"
SOURCE_DB = "m1_l4r_source_test"
DOC_A = "00000000-0000-4000-8000-00000000000a"
DOC_B = "00000000-0000-4000-8000-00000000000b"
FAKE_PROVIDER_REASON = "skip_model_load_in_production"
AUTH_SECRET = "m1-l4r-throwaway-" + secrets.token_hex(8)

SEED = """\
import json, secrets, sys
op = sys.argv[1]
if op == "user":
    from app.domains.auth import users_store
    u = users_store.create_user(sys.argv[2], secrets.token_hex(16), display_name="M1 synthetic")
    print(json.dumps({"user_id": u["user_id"], "token_version": u["token_version"]}))
elif op == "doc":
    from app.domains.documents import repository
    repository.create(document_id=sys.argv[2], filename=sys.argv[3], file_type="txt",
                      file_path="synthetic/m1-l4r/" + sys.argv[3], user_id=sys.argv[4])
    print(json.dumps({"document_id": sys.argv[2]}))
elif op == "token":
    from app.domains.auth.tokens import make_token
    print(make_token({"user_id": sys.argv[2], "token_version": int(sys.argv[3])}))
"""

READ = r"""
import json, sys, time, urllib.request, urllib.error
cfg = json.loads(sys.stdin.read())
def get(path, token=None):
    h = {"Authorization": "Bearer " + token} if token else {}
    try:
        with urllib.request.urlopen(urllib.request.Request("http://backend:8080" + path, headers=h), timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return None, type(e).__name__
out = {}
end = time.time() + cfg["timeout"]
while time.time() < end:
    s, b = get("/health")
    if s == 200:
        break
    time.sleep(1)
out["health"] = {"status": s, "revision": (json.loads(b).get("revision") if s == 200 else None)}
end = time.time() + 60
while True:
    s, b = get("/ready")
    try:
        reasons = [x for x in str(json.loads(b).get("reason") or "").split(",") if x]
    except Exception:
        reasons = None
    if s == 200 or (reasons and set(reasons) <= set(cfg["allowed"])) or time.time() > end:
        break
    time.sleep(1)
out["ready"] = {"status": s, "reasons": reasons, "body": b[:300]}
s, b = get("/api/documents", cfg["token"])
out["read"] = {"status": s, "a": cfg["a"] in b, "b": cfg["b"] in b}
s, _ = get("/api/documents")
out["anon"] = s
print(json.dumps(out))
"""

SCENARIOS = {
    "restore_db_activation": dict(dump="snapshot", bind="target", restore_ok=True, admit=True, success=True),
    "restore_db_recovery": dict(dump="corrupt", bind="previous", restore_ok=False, admit=True, success=False),
    "data_only_db_restore": dict(dump="snapshot", bind=None, restore_ok=True, admit=False, success=False),
    "neg_wrong_target": dict(dump="snapshot", bind="decoy", restore_ok=True, admit=False, success=False),
    "neg_missing_a": dict(dump="pre_a", bind="target", restore_ok=True, admit=False, success=False),
    "neg_unexpected_b": dict(dump="after_b", bind="target", restore_ok=True, admit=False, success=False),
    "neg_failed_read": dict(dump="snapshot", bind="target", restore_ok=True, admit=False, success=False,
                            break_read=True),
}
# the checks each control must fail (others may fail too; admission must be refused)
EXPECTED_FAILS = {
    "neg_wrong_target": {"env_names_target", "sessions_on_target", "heartbeat_in_target"},
    "neg_missing_a": {"a_present"},
    "neg_unexpected_b": {"b_absent"},
    "neg_failed_read": {"authenticated_read_ok", "a_present"},
}


class Lane:
    def __init__(self, a, net, run, data):
        self.a, self.net, self.run, self.n = a, net, run, 0
        self.vols = sum((["-v", f"{data / d}:/app/{d}"] for d in ("index", "memory", "input_docs")), [])
        self.seed_dir = data.parent / "seed"
        self.roles: dict = {}
        self.all_role_containers: list = []

    def q(self, db, sql, check=True):
        return sh(["docker", "exec", self.pg, "psql", "-U", "postgres", "-d", db, "-At",
                   "-v", "ON_ERROR_STOP=1", "-c", sql], check=check).stdout.strip()

    def content(self, db):
        a, b = self.q(db, f"SELECT count(*) FILTER (WHERE id = '{DOC_A}') || '|' || "
                          f"count(*) FILTER (WHERE id = '{DOC_B}') FROM documents").split("|")
        return {"a": int(a), "b": int(b)}

    def beats(self, db):
        rows = self.q(db, "SELECT worker_id || '|' || extract(epoch FROM heartbeat_at) "
                          "FROM guided_mindmap_worker_heartbeats", check=False)
        return {k: float(v) for k, v in (r.split("|", 1) for r in rows.splitlines() if "|" in r)}

    def app_py(self, *args, db=SOURCE_DB):
        p = sh(["docker", "run", "--rm", "--network", self.net, "-e", "SKIP_DOTENV=1",
                "-e", f"DATABASE_URL=postgresql://postgres@db:5432/{db}", "-e", f"AUTH_SECRET={AUTH_SECRET}",
                "-v", f"{self.seed_dir}:/m1seed:ro", "--entrypoint", "python", self.a.candidate_ref,
                "-c", "exec(open('/m1seed/seed.py').read())", *args], check=True)
        return p.stdout.strip().splitlines()[-1]

    def dump(self, name, snapshot=None):
        cmd = ["docker", "exec", self.pg, "pg_dump", "-U", "postgres", "--format=custom",
               "--schema=public", "-f", f"/tmp/m1dumps/{name}.dump"]
        if snapshot:
            cmd.append(f"--snapshot={snapshot}")
        p = sh(cmd + [SOURCE_DB], check=False)
        out = docker("exec", self.pg, "sh", "-c", f"sha256sum /tmp/m1dumps/{name}.dump | cut -d' ' -f1")
        return {"dump_exit": p.returncode, "sha256": out.strip()}

    def capture(self):
        self.seed_dir.mkdir()
        (self.seed_dir / "seed.py").write_text(SEED)
        docker("exec", self.pg, "mkdir", "-p", "/tmp/m1dumps")
        u = json.loads(self.app_py("user", "m1-l4r-synthetic@example.invalid"))
        cap = {"pre_a": self.dump("pre_a")}
        self.app_py("doc", DOC_A, "m1-marker-A-before-capture.txt", u["user_id"])
        holder = subprocess.Popen(["docker", "exec", "-i", self.pg, "psql", "-X", "-q", "-A", "-t",
                                   "-U", "postgres", "-d", SOURCE_DB], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            holder.stdin.write("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSELECT pg_export_snapshot();\n"
                               f"SELECT count(*) FILTER (WHERE id = '{DOC_A}') || '|' || "
                               f"count(*) FILTER (WHERE id = '{DOC_B}') FROM documents;\n")
            holder.stdin.flush()
            snap_id = holder.stdout.readline().strip()
            a0, b0 = holder.stdout.readline().strip().split("|")
            self.app_py("doc", DOC_B, "m1-marker-B-after-capture.txt", u["user_id"])
            b_after = self.content(SOURCE_DB)["b"] == 1
            cap["snapshot"] = dict(self.dump("snapshot", snapshot=snap_id), a_at_snapshot=int(a0),
                                   b_at_snapshot=int(b0), b_committed_after_snapshot=b_after)
        finally:
            holder.stdin.write("COMMIT;\n")
            holder.stdin.close()
            holder.wait(timeout=30)
        cap["after_b"] = self.dump("after_b")
        docker("exec", self.pg, "sh", "-c", "head -c $(( $(stat -c %s /tmp/m1dumps/snapshot.dump) / 2 )) "
               "/tmp/m1dumps/snapshot.dump > /tmp/m1dumps/corrupt.dump")
        cap["source_at_end"] = self.content(SOURCE_DB)
        self.token = self.app_py("token", u["user_id"], str(u["token_version"]))
        return cap

    def restore_into(self, dump_name):
        self.n += 1
        name = f"m1_l4r_t{self.n}_{secrets.token_hex(2)}_test"
        self.q(MAINT_DB, f"CREATE DATABASE {name}")
        oid = int(self.q(MAINT_DB, f"SELECT oid FROM pg_database WHERE datname = '{name}'"))
        self.q(name, "DROP SCHEMA public")
        p = sh(["docker", "exec", self.pg, "pg_restore", "-U", "postgres", "--no-owner", "--no-acl",
                "--exit-on-error", "--single-transaction", "-d", name, f"/tmp/m1dumps/{dump_name}.dump"],
               check=False)
        return {"name": name, "oid": oid}, p.returncode

    def stop_roles(self):
        for c in self.roles.values():
            docker("stop", "-t", "30", c, check=False)
        self.roles = {}

    def start_roles(self, db):
        url = f"postgresql://postgres@db:5432/{db}"
        for role in ("web", "mindmap-worker"):
            env = role_env(role, "thread", self.a.app_commit)
            env.update({"DATABASE_URL": url, "JOBS_DATABASE_URL": url, "AUTH_SECRET": AUTH_SECRET})
            name = f"{self.run}_{role}_{self.n}_{secrets.token_hex(2)}"
            args = ["run", "-d", "--name", name, "--network", self.net, *self.vols, *env_args(env)]
            if role == "web":
                c = docker(*args, "--network-alias", "backend", self.a.candidate_ref)   # image CMD
            else:
                c = docker(*args, self.a.candidate_ref, "python", "-m", "app.jobs.guided_worker")
            self.roles[role] = c
            self.all_role_containers.append(c)

    def observe(self, target, cand_id):
        chk, obs = {}, {}
        for role, c in self.roles.items():
            info = inspect(c)
            env = dict(kv.split("=", 1) for kv in info["Config"]["Env"] if "=" in kv)
            obs[role] = {"image": info["Image"], "running": info["State"]["Running"],
                         "ip": info["NetworkSettings"]["Networks"][self.net]["IPAddress"],
                         "db_env": {k: env.get(k, "").rsplit("/", 1)[-1] for k in ("DATABASE_URL", "JOBS_DATABASE_URL")},
                         "cmd": info["Config"]["Cmd"], "entrypoint": info["Config"]["Entrypoint"]}
        chk["roles_running"] = all(o["running"] for o in obs.values())
        chk["role_images_are_candidate"] = all(o["image"] == cand_id for o in obs.values())
        chk["env_names_target"] = all(set(o["db_env"].values()) == {target["name"]} for o in obs.values())
        b0 = self.beats(target["name"])
        rd = upx_pyin(self.a.candidate_ref, self.net, READ, {"timeout": 240, "allowed": [FAKE_PROVIDER_REASON],
                                                             "token": self.token, "a": DOC_A, "b": DOC_B})
        time.sleep(4)
        b1 = self.beats(target["name"])
        obs["read"], obs["heartbeats"] = rd, {"before": len(b0), "after": len(b1)}
        chk["heartbeat_in_target"] = any(k not in b0 or b1[k] > b0[k] for k in b1)
        rows = self.q(MAINT_DB, "SELECT host(client_addr) || '|' || datname FROM pg_stat_activity "
                                "WHERE client_addr IS NOT NULL")
        sess = [r.split("|", 1) for r in rows.splitlines() if "|" in r]
        per = {role: sorted({d for ip, d in sess if ip == o["ip"]}) for role, o in obs.items()
               if role in self.roles}
        obs["sessions"] = per
        chk["sessions_on_target"] = all(v == [target["name"]] for v in per.values())
        chk["health_revision_is_candidate"] = (rd.get("health") or {}).get("revision") == self.a.app_commit
        reasons = (rd.get("ready") or {}).get("reasons")
        # /ready joins its reasons in "reason"; a 503 must name only the fake-provider reason
        chk["ready_only_fake_provider_reason"] = (rd.get("ready") or {}).get("status") == 200 or \
            (bool(reasons) and set(reasons) <= {FAKE_PROVIDER_REASON})
        chk["authenticated_read_ok"] = (rd.get("read") or {}).get("status") == 200
        chk["a_present"] = bool((rd.get("read") or {}).get("a"))
        chk["b_absent"] = chk["authenticated_read_ok"] and not (rd.get("read") or {}).get("b")
        chk["anonymous_read_denied"] = rd.get("anon") == 401
        return chk, obs


def upx_pyin(image, net, code, cfg):
    p = sh(["docker", "run", "--rm", "-i", "--network", net, "--entrypoint", "python", image, "-I", "-c", code],
           input=json.dumps(cfg), check=False)
    if p.returncode != 0:
        raise RuntimeError("helper failed: " + p.stderr.strip()[-400:])
    return json.loads(p.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--candidate-ref", "--postgres-ref", "--app-commit", "--workdir", "--out"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    work = Path(a.workdir).resolve(); work.mkdir(parents=False)
    run = "m1l4r" + secrets.token_hex(4); net = f"{run}_app"
    cand_id = docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    label = docker("image", "inspect", a.candidate_ref, "--format",
                   '{{index .Config.Labels "org.opencontainers.image.revision"}}')
    rep = {"record": "M1 L-M1-4r restore lane on the exact candidate image (test evidence only, fake data)",
           "not_a_claim_about": ["release", "rollback", "RTO/RPO", "production topology"],
           "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "app_commit": a.app_commit, "candidate_image_id": cand_id, "candidate_revision_label": label,
           "image_cmd": json.loads(docker("image", "inspect", a.candidate_ref, "--format", "{{json .Config.Cmd}}")),
           "image_entrypoint": json.loads(docker("image", "inspect", a.candidate_ref, "--format",
                                                 "{{json .Config.Entrypoint}}"))}
    fails, scen, ledger = [], {}, []
    data = work / "data"
    for d in ("index", "memory", "input_docs"):
        (data / d).mkdir(parents=True)
    lane = Lane(a, net, run, data)
    pg = None
    try:
        if label != a.app_commit:
            fails.append("revision_label_mismatch")
        docker("network", "create", "--internal", net)
        pg = docker("run", "-d", "--name", f"{run}_db", "--network", net, "--network-alias", "db",
                    "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_HOST_AUTH_METHOD=trust", a.postgres_ref)
        lane.pg = pg
        for _ in range(120):
            if sh(["docker", "exec", pg, "pg_isready", "-U", "postgres"], check=False).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        lane.q(MAINT_DB, f"CREATE DATABASE {SOURCE_DB}")
        mig = sh(["docker", "run", "--rm", "--network", net, "-e", "SKIP_DOTENV=1",
                  "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{SOURCE_DB}", "--entrypoint", "python",
                  a.candidate_ref, "-m", "alembic", "upgrade", "head"], check=False)
        rep["source_migrated_by_candidate"] = mig.returncode == 0
        if mig.returncode:
            raise RuntimeError("migration failed: " + mig.stderr.strip()[-300:])
        cap = lane.capture()
        rep["capture"] = cap
        rep["capture_checks"] = {
            "snapshot_has_a_not_b": cap["snapshot"]["a_at_snapshot"] == 1 and cap["snapshot"]["b_at_snapshot"] == 0,
            "b_committed_after_snapshot": cap["snapshot"]["b_committed_after_snapshot"],
            "source_has_both_at_end": cap["source_at_end"] == {"a": 1, "b": 1},
            "dumps_ok": all(cap[k]["dump_exit"] == 0 for k in ("pre_a", "snapshot", "after_b"))}
        fails += [k for k, v in rep["capture_checks"].items() if not v]
        previous = None
        for name, s in SCENARIOS.items():
            ev = {"dump": s["dump"]}
            lane.stop_roles()
            target, rc = lane.restore_into(s["dump"])
            ev["target"], ev["restore_exit"] = target, rc
            ev["restore_ok"] = rc == 0
            if ev["restore_ok"]:
                ev["content"] = lane.content(target["name"]) if not s.get("break_read") else None
            if s.get("break_read"):
                lane.q(target["name"], "ALTER TABLE documents RENAME TO documents_hidden_m1")
            bind = {"target": target, "previous": previous, None: None}.get(s["bind"]) \
                if s["bind"] != "decoy" else None
            if s["bind"] == "decoy":
                decoy, drc = lane.restore_into(s["dump"])
                ev["decoy"] = decoy
                lane.start_roles(decoy["name"])
                check_against = target
            elif bind:
                lane.start_roles(bind["name"])
                check_against = bind
            else:
                check_against = None
            ev["bound_to"] = (ev.get("decoy") or bind or {}).get("name")
            if check_against:
                chk, obs = lane.observe(check_against, cand_id)
                ev["checks"], ev["observed"] = chk, obs
                admitted = all(chk.values())
            else:
                admitted = False
            ev["admitted"] = admitted
            if admitted and s["success"] and ev["restore_ok"]:
                ledger.append({"scenario": name, "target": target["name"],
                               "dump_sha256": cap[s["dump"]]["sha256"]})
            if name == "restore_db_activation" and admitted:
                previous = target
            failed = {k for k, v in (ev.get("checks") or {}).items() if not v}
            ok = ev["restore_ok"] == s["restore_ok"] and admitted == s["admit"]
            if name in EXPECTED_FAILS:
                ok = ok and EXPECTED_FAILS[name] <= failed
            if name == "restore_db_recovery":
                ok = ok and previous is not None and ev["bound_to"] == previous["name"]
            ev["as_expected"] = ok
            scen[name] = ev
            if not ok:
                fails.append(f"scenario_{name}")
        lane.stop_roles()
        rep["ledger"] = ledger
        if ledger != [l for l in ledger if l["scenario"] == "restore_db_activation"] or len(ledger) != 1:
            fails.append("ledger_not_exactly_activation")
        imgs = {inspect(c)["Image"] for c in lane.all_role_containers}
        rep["role_image_ids"] = sorted(imgs)
        if imgs != {cand_id}:
            fails.append("role_image_not_candidate")
        targets = [e["target"]["name"] for e in scen.values()] + [e["decoy"]["name"] for e in scen.values() if "decoy" in e]
        if len(set(targets)) != len(targets):
            fails.append("targets_not_fresh")
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        fails.append("stopped")
    finally:
        rep["scenarios"] = scen
        for c in lane.all_role_containers + ([pg] if pg else []):
            sh(["docker", "rm", "-f", c], check=False)
        sh(["docker", "network", "rm", net], check=False)
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails}, indent=1))


if __name__ == "__main__":
    main()
