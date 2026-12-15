#!/usr/bin/env python3
"""M1 RG-01: bounded worker heartbeat smoke through the guarded entrypoint prototype.

Asked by Dot Business on #330 (comment 7719578253). Test evidence only: a heartbeat here is
liveness of one supervised worker loop against a throwaway database. It is not activation,
rollback or restore readiness, and nothing here is wired to Docker, Compose or deployment.

What it does, in a fresh work directory, as a non-root user:
1. Checks out the exact app commit (git worktree, detached) and copies the wrapper files
   byte for byte from the exact wrapper commit; records commit, tree and blob ids.
2. Starts a throwaway PostgreSQL cluster (initdb, trust auth, listening on 127.0.0.1 only, a
   fresh database whose name ends in ``_test``) and applies the app's own migrations.
3. Invalid posture first: the wrapper must exit 2 before the worker starts, and the
   heartbeat table must stay empty.
4. Positive: the wrapper execs ``python -m app.jobs.guided_worker`` (same PID), the worker
   writes heartbeats that advance, SIGTERM stops it with exit 0, and no heartbeat or
   connection follows the exit.

The child environment is built from scratch (no inherited secrets, no DATABASE_URL); only
JOBS_DATABASE_URL points at the throwaway database. Run it inside a network namespace with
only loopback up to show no egress; the report records an outbound connect attempt.

    python m1_rg01_worker_smoke.py --repo CLONE --app-ref REF --wrapper-ref REF \
        --expect-app-commit SHA --expect-app-tree SHA --workdir NEW_DIR --out REPORT.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

DB = "m1_rg01_worker_test"
WRAPPER_DIR = "docs/release/m1/fixtures/rg01"
WRAPPER_FILES = ("guarded_entry.py", "posture.py")
GOOD = {"PROCESS_ROLE": "mindmap-worker", "AUTH_PROTECT_APP_APIS": "true", "HITL_ENABLED": "off"}
INVALID = [  # (label, role argument, posture changes) - each must refuse before the worker
    ("auth unset", "mindmap-worker", {"AUTH_PROTECT_APP_APIS": None}),
    ("auth false", "mindmap-worker", {"AUTH_PROTECT_APP_APIS": "false"}),
    ("hitl unset", "mindmap-worker", {"HITL_ENABLED": None}),
    ("hitl on", "mindmap-worker", {"HITL_ENABLED": "on"}),
    ("role unset", "mindmap-worker", {"PROCESS_ROLE": None}),
    ("role web", "mindmap-worker", {"PROCESS_ROLE": "web"}),
    ("argv web for worker env", "web", {}),
]


def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if p.returncode:
        raise SystemExit(f"failed: {cmd[:3]} rc={p.returncode}\n{p.stderr[-2000:]}")
    return p


def git(repo, *args):
    return run(["git", "-C", str(repo), *args]).stdout.strip()


def pg_bin() -> Path:
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    return sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))[-1].parent


def egress_probe() -> dict:
    out = {}
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        s = socket.socket()
        s.settimeout(3)
        try:
            s.connect((host, port))
            out[f"{host}:{port}"] = "connected"
        except OSError as exc:
            out[f"{host}:{port}"] = f"refused ({type(exc).__name__}: {exc.strerror or exc})"
        finally:
            s.close()
    return out


class Pg:
    def __init__(self, work: Path):
        self.b, self.data, self.sock = pg_bin(), work / "pg", work / "pgsock"
        self.sock.mkdir()
        run([str(self.b / "initdb"), "-D", str(self.data), "-U", "postgres", "--auth=trust", "--no-sync"])
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]; s.close()
        run([str(self.b / "pg_ctl"), "-D", str(self.data), "-l", str(work / "pg.log"), "-w", "start",
             "-o", f"-h 127.0.0.1 -p {self.port} -k {self.sock} -c fsync=off"])
        self.sql("postgres", f"CREATE DATABASE {DB}")
        self.url = f"postgresql://postgres@127.0.0.1:{self.port}/{DB}"

    def sql(self, db: str, q: str) -> str:
        return run([str(self.b / "psql"), "-h", "127.0.0.1", "-p", str(self.port), "-U", "postgres",
                    "-d", db, "-At", "-v", "ON_ERROR_STOP=1", "-c", q]).stdout.strip()

    def beats(self) -> list[tuple[str, str]]:
        rows = self.sql(DB, "SELECT worker_id || '|' || heartbeat_at FROM guided_mindmap_worker_heartbeats "
                            "ORDER BY worker_id")
        return [tuple(r.split("|", 1)) for r in rows.splitlines() if r]

    def other_backends(self) -> int:
        return int(self.sql("postgres", "SELECT count(*) FROM pg_stat_activity WHERE backend_type = "
                                        "'client backend' AND pid <> pg_backend_pid()"))

    def stop(self):
        subprocess.run([str(self.b / "pg_ctl"), "-D", str(self.data), "-m", "fast", "stop"],
                       capture_output=True)


def child_env(base: dict, changes: dict) -> dict:
    env = dict(base)
    for k, v in changes.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    return env


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for a in ("--repo", "--app-ref", "--wrapper-ref", "--expect-app-commit", "--expect-app-tree",
              "--workdir", "--out"):
        ap.add_argument(a, required=True)
    a = ap.parse_args()
    if os.geteuid() == 0:
        raise SystemExit("run as a non-root user")
    work = Path(a.workdir)
    work.mkdir(parents=False)  # must be new
    report: dict = {"record": "M1 RG-01 guarded worker heartbeat smoke (test evidence only)",
                    "not_claimed": ["activation readiness", "rollback readiness", "restore readiness",
                                    "web role", "production or hosted database", "deployment wiring"]}

    app_commit = git(a.repo, "rev-parse", f"{a.app_ref}^{{commit}}")
    app_tree = git(a.repo, "rev-parse", f"{app_commit}^{{tree}}")
    wrap_commit = git(a.repo, "rev-parse", f"{a.wrapper_ref}^{{commit}}")
    if (app_commit, app_tree) != (a.expect_app_commit, a.expect_app_tree):
        raise SystemExit(f"app identity mismatch: {app_commit} {app_tree}")
    app = work / "app"
    git(a.repo, "worktree", "add", "--detach", str(app), app_commit)
    be = app / "BE"
    if (be / "scripts" / "build_proto.py").exists():
        run([sys.executable, "scripts/build_proto.py"], cwd=be)
    wrap = work / "wrapper"
    wrap.mkdir()
    files = {}
    for name in WRAPPER_FILES:
        blob = git(a.repo, "rev-parse", f"{wrap_commit}:{WRAPPER_DIR}/{name}")
        data = run(["git", "-C", a.repo, "cat-file", "blob", blob]).stdout
        (wrap / name).write_text(data)
        got = git(a.repo, "hash-object", str(wrap / name))
        assert got == blob, name
        files[name] = {"git_blob": blob, "sha256": hashlib.sha256((wrap / name).read_bytes()).hexdigest()}
    report["identity"] = {"app_commit": app_commit, "app_tree": app_tree,
                          "app_worktree_clean": git(app, "status", "--porcelain", "--untracked-files=no") == "",
                          "wrapper_commit": wrap_commit, "wrapper_files": files,
                          "smoke_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          "python": sys.version.split()[0]}
    report["isolation"] = {"egress_probe": egress_probe()}

    pg = Pg(work)
    try:
        report["isolation"].update({
            "postgres_version": pg.sql("postgres", "SHOW server_version"),
            "listen_addresses": pg.sql("postgres", "SHOW listen_addresses"),
            "database": DB, "cluster": "fresh initdb in the work directory, trust auth, stopped at the end",
            "hosted_or_production_db": False})
        mig = {"PATH": os.environ["PATH"], "HOME": str(work), "SKIP_DOTENV": "1",
               "TEST_DATABASE_URL": pg.url, "PYTHONDONTWRITEBYTECODE": "1"}
        run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=be, env=mig)
        report["isolation"]["migrated_heads"] = pg.sql(DB, "SELECT version_num FROM alembic_version")
        assert pg.beats() == [], "heartbeat table not empty after migration"

        data_dir = work / "data"
        data_dir.mkdir()
        base = {"PATH": os.environ["PATH"], "HOME": str(work), "LANG": "C.UTF-8",
                "PYTHONDONTWRITEBYTECODE": "1", "SKIP_DOTENV": "1", "DATA_DIR": str(data_dir),
                "JOBS_DATABASE_URL": pg.url, "GUIDED_WORKER_POLL_SECONDS": "1",
                "GUIDED_WORKER_HEARTBEAT_TTL_SEC": "90", **GOOD}
        report["child_env_keys"] = sorted(base)
        entry = [sys.executable, str(wrap / "guarded_entry.py")]

        invalid = []
        for label, role, changes in INVALID:
            p = subprocess.run(entry + [role], cwd=be, env=child_env(base, changes),
                               capture_output=True, text=True, timeout=30)
            invalid.append({"case": label, "exit": p.returncode, "stderr": p.stderr.strip()[-300:],
                            "heartbeats_after": len(pg.beats()), "jobs_after": int(pg.sql(DB, "SELECT count(*) FROM guided_mindmap_jobs"))})
        report["invalid_posture"] = invalid

        t0 = time.time()
        proc = subprocess.Popen(entry + ["mindmap-worker"], cwd=be, env=base,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        first = None
        while time.time() - t0 < 60 and first is None and proc.poll() is None:
            b = pg.beats()
            first = b[0] if b else None
            time.sleep(0.5)
        cmdline = Path(f"/proc/{proc.pid}/cmdline").read_bytes().split(b"\0") if proc.poll() is None else []
        cmd = [c.decode() for c in cmdline if c]
        time.sleep(3.5)
        second = pg.beats()
        connections_live = pg.other_backends()
        proc.send_signal(signal.SIGTERM)
        try:
            rc = proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill(); rc = "killed after 20 s"
        out, err = proc.communicate()
        after_exit = pg.beats()
        time.sleep(3)
        later = pg.beats()
        report["positive"] = {
            "same_pid_exec": cmd[1:3] == ["-m", "app.jobs.guided_worker"],
            "process_cmdline_after_exec": [Path(cmd[0]).name] + cmd[1:] if cmd else None,
            "first_heartbeat_seconds": None if first is None else round(time.time() - t0, 1),
            "worker_rows": len(second),
            "worker_id_prefix_ok": bool(second) and second[0][0].startswith("mindmap-worker:"),
            "heartbeat_advanced": bool(first and second and second[0][1] > first[1]),
            "db_connections_while_running": connections_live,
            "sigterm_exit": rc,
            "heartbeat_unchanged_after_exit": after_exit == later,
            "db_connections_after_exit": pg.other_backends(),
            "jobs_rows": int(pg.sql(DB, "SELECT count(*) FROM guided_mindmap_jobs")),
            "stderr_tail": err.strip()[-400:], "stdout_tail": out.strip()[-200:]}
    finally:
        pg.stop()
        subprocess.run(["git", "-C", a.repo, "worktree", "remove", "--force", str(app)], capture_output=True)

    pos, inv = report["positive"], report["invalid_posture"]
    checks = {
        "no_egress": all(v != "connected" for v in report["isolation"]["egress_probe"].values()),
        "loopback_only": report["isolation"]["listen_addresses"] == "127.0.0.1",
        "invalid_posture_refused_without_heartbeat": all(
            c["exit"] == 2 and c["heartbeats_after"] == 0 and c["jobs_after"] == 0 for c in inv),
        "exec_into_worker": pos["same_pid_exec"],
        "heartbeat_written_and_advancing": pos["worker_rows"] == 1 and pos["heartbeat_advanced"]
        and pos["worker_id_prefix_ok"],
        "clean_shutdown": pos["sigterm_exit"] == 0 and pos["heartbeat_unchanged_after_exit"]
        and pos["db_connections_after_exit"] == 0,
        "no_jobs_touched": pos["jobs_rows"] == 0,
        "app_identity": report["identity"]["app_worktree_clean"]}
    report["checks"] = checks
    report["result"] = "pass" if all(checks.values()) else "fail"
    Path(a.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"result": report["result"], "checks": checks}, indent=1))


if __name__ == "__main__":
    main()
