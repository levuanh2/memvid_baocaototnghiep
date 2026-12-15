#!/usr/bin/env python3
"""M1 RG-01: candidate-only activation check, both guarded roles, isolated.

Asked by Dot Business on #330 (comment 7721176693). Test evidence only. "Activation" here
means: on the exact candidate tree, the web role and the mindmap-worker role are each started
through the guarded entrypoint prototype, each running process shows the required posture,
each is live, and each stops cleanly. HTTP liveness alone never passes activation: a role
whose posture evidence is missing or wrong fails even when ``/health`` answers 200.

This says nothing about restore-to-cutoff, code-only rollback, production state, deployment
wiring, or any earlier release revision. Those stay separate records.

Reuses the isolated harness of ``m1_rg01_worker_smoke.py``: isolation attested before
anything starts (only ``lo``; every outbound connect ENETUNREACH), exact app commit and tree,
wrapper files copied byte for byte from the exact wrapper commit, a throwaway PostgreSQL on
127.0.0.1 with a ``_test`` database, migrations from the candidate itself, and child
environments built from scratch (no inherited secrets, no DATABASE_URL).

Scenarios, all on the same candidate and database:
- ``candidate``: both roles through the wrapper with the required posture. Must pass.
- ``web_bypass_auth_unset``: web started straight with gunicorn, AUTH_PROTECT_APP_APIS unset.
- ``web_bypass_posture_set``: web started straight with gunicorn, posture variables set.
- ``worker_absent``: web through the wrapper, no worker started.
Each of the last three must fail activation while web ``/health`` still answers 200.

Posture evidence for a role is read from the running process itself (``/proc/PID/environ``
and ``/proc/PID/cmdline`` after exec), not from what the harness meant to pass in.

Identity (M1 RG01-BIZ-001): the verdict compares the report's app commit and tree, wrapper
commit, wrapper file blobs and sha256s, and both script sha256s with an expected-identity file
supplied separately (``--expected``). A missing, extra or different value fails the verdict; a
live run whose inputs differ from that file stops before any database or child starts.

    python m1_rg01_activation_check.py --repo CLONE --app-ref REF --wrapper-ref REF \
        --expected EXPECTED.json --workdir NEW_DIR --out REPORT.json
    python m1_rg01_activation_check.py --verify REPORT.json --expected EXPECTED.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m1_rg01_worker_smoke as smoke  # noqa: E402  (same isolated harness)

DB = smoke.DB
GOOD = {"AUTH_PROTECT_APP_APIS": "true", "HITL_ENABLED": "off"}
POSTURE_KEYS = ("PROCESS_ROLE", "AUTH_PROTECT_APP_APIS", "HITL_ENABLED")
ROLES = ("web", "mindmap-worker")
YES = frozenset({"1", "true", "yes", "on"})  # same sets as the wrapper's posture.py
NO = frozenset({"0", "false", "no", "off"})
# scenario -> (how web starts, whether the worker starts, web posture changes, expected verdict)
SCENARIOS = {
    "candidate": ("wrapper", True, {}, "pass"),
    "web_bypass_auth_unset": ("direct", True, {"AUTH_PROTECT_APP_APIS": None}, "fail"),
    "web_bypass_posture_set": ("direct", True, {}, "fail"),
    "worker_absent": ("wrapper", False, {}, "fail"),
}
# the role checks each failing scenario must fail on (and nothing it should not)
EXPECTED_FAILS = {
    "web_bypass_auth_unset": {"web": {"posture_ok", "launched_via_guard", "anonymous_denied"}},
    "web_bypass_posture_set": {"web": {"launched_via_guard"}},
    "worker_absent": {"mindmap-worker": {"posture_present", "posture_ok", "launched_via_guard",
                                         "live", "clean_stop"}},
}


def posture_issues(values: dict, role: str) -> list[str]:
    """Mirror of the wrapper's posture.assess over values read from the running process."""
    def v(k):
        return (values.get(k) or "").strip().lower()
    issues = []
    if role not in ROLES or v("PROCESS_ROLE") != role:
        issues.append("ROLE_UNVERIFIED")
    if v("AUTH_PROTECT_APP_APIS") not in YES:
        issues.append("AUTH_NOT_EXPLICITLY_ON")
    if v("HITL_ENABLED") not in NO:
        issues.append("HITL_NOT_EXPLICITLY_OFF")
    return issues


LAUNCH_ENV_KEYS = ("PORT", "GUNICORN_THREADS", "GUNICORN_TIMEOUT")


def _pos(raw, default: str, limit: int) -> str | None:
    raw = default if raw is None else raw
    if not (isinstance(raw, str) and raw.isascii() and raw.isdigit() and 1 <= len(raw) <= 6):
        return None
    return str(int(raw)) if 1 <= int(raw) <= limit else None


def planned_exec(role: str, python: str, launch_env: dict) -> list[str] | None:
    """Mirror of the wrapper's plan_entry over values observed in the running process."""
    if role == "mindmap-worker":
        return [python, "-m", "app.jobs.guided_worker"]
    if role == "web":
        port = _pos(launch_env.get("PORT"), "8080", 65535)
        threads = _pos(launch_env.get("GUNICORN_THREADS"), "4", 256)
        timeout = _pos(launch_env.get("GUNICORN_TIMEOUT"), "300", 3600)
        if None in (port, threads, timeout):
            return None
        return [python, "-m", "gunicorn", "-w", "1", "-k", "gthread", "--threads", threads,
                "-b", "0.0.0.0:" + port, "--timeout", timeout, "app.main:app"]
    return None


def _strs(v) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, str) and x for x in v)


def launch_observed(role: str, launch: dict, ev: dict, wrapper_entry) -> dict:
    """M1-PD-006: recompute launch facts from the observed argv, exec image, PIDs and
    environment; the recorded summary booleans must agree, and never stand in for them."""
    argv, cmd = launch.get("argv"), launch.get("exec_cmdline")
    legible = _strs(argv) and _strs(cmd)
    launch_env = ev.get("environ_launch") if isinstance(ev, dict) else None
    via = legible and isinstance(wrapper_entry, str) and Path(wrapper_entry).is_absolute() \
        and Path(wrapper_entry).name == "guarded_entry.py" and argv == [argv[0], wrapper_entry, role]
    values = ev.get("environ_posture") if isinstance(ev, dict) else None
    plan = planned_exec(role, argv[0], launch_env) if legible and isinstance(launch_env, dict) \
        and set(launch_env) == set(LAUNCH_ENV_KEYS) and isinstance(values, dict) \
        and posture_issues(values, role) == [] else None  # the wrapper refuses bad posture
    matches = legible and plan is not None and cmd == plan
    pids = [launch.get(k) for k in ("launched_pid", "observed_pid", "observed_ppid", "supervisor_pid")]
    pid_ok = all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in pids) \
        and pids[0] == pids[1] and pids[2] == pids[3] and pids[1] != pids[3]
    consistent = launch.get("via_guarded_entry") is via and \
        launch.get("exec_matches_wrapper_plan") is matches and launch.get("same_pid") is pid_ok
    return {"legible": legible, "via": via, "matches": matches, "pid_ok": pid_ok,
            "consistent": consistent}


def role_checks(role: str, rec: dict | None, wrapper_entry=None) -> dict:
    """Pure per-role predicates. A missing record or missing posture evidence fails every
    posture check; liveness (web ``/health`` 200, worker heartbeat) is checked on its own and
    never stands in for posture. Web also needs an unauthenticated ``/list-indexed`` 401."""
    rec = rec or {}
    ev = rec.get("posture_evidence")
    values = (ev or {}).get("environ_posture")
    present = isinstance(ev, dict) and isinstance(values, dict) and set(values) == set(POSTURE_KEYS) \
        and ev.get("read_from") == "/proc/PID/environ after exec"
    recorded = (ev or {}).get("wrapper_assess_issues")
    posture_ok = present and recorded == [] and posture_issues(values, role) == []
    launch = rec.get("launch") if isinstance(rec.get("launch"), dict) else {}
    obs = launch_observed(role, launch, ev, wrapper_entry)
    via_guard = present and all(obs.values())
    out = {"posture_present": present, "posture_ok": posture_ok, "launched_via_guard": via_guard}
    if role == "web":
        out["live"] = rec.get("health_status") == 200
        out["anonymous_denied"] = rec.get("unauthenticated_list_indexed") == 401
    else:
        out["live"] = rec.get("new_worker_rows") == 1 and rec.get("heartbeat_advanced") is True
    out["clean_stop"] = rec.get("sigterm_exit") == 0
    return out


def evaluate_activation(record: dict, wrapper_entry=None) -> tuple[str, dict]:
    """Activation passes only when every check holds for both roles. ``wrapper_entry`` is the
    path of the wrapper copied from the expected blobs; launches are tied to it."""
    roles = (record or {}).get("roles") or {}
    checks = {role: role_checks(role, roles.get(role), wrapper_entry) for role in ROLES}
    ok = all(all(c.values()) for c in checks.values())
    return ("pass" if ok else "fail"), checks


def failed_set(checks: dict) -> dict:
    return {role: {k for k, v in c.items() if not v} for role, c in checks.items()
            if not all(c.values())}


IDENTITY_KEYS = ("app_commit", "app_tree", "wrapper_commit", "wrapper_files",
                 "check_script_sha256", "harness_script_sha256")
_HEX40 = frozenset("0123456789abcdef")


def _hex(v, n: int) -> bool:
    return isinstance(v, str) and len(v) == n and set(v) <= _HEX40


def expected_ok(expected) -> bool:
    """The expected-identity input itself must be complete and well formed."""
    if not isinstance(expected, dict) or set(expected) != set(IDENTITY_KEYS):
        return False
    files = expected.get("wrapper_files")
    return (all(_hex(expected[k], 40) for k in ("app_commit", "app_tree", "wrapper_commit"))
            and all(_hex(expected[k], 64) for k in ("check_script_sha256", "harness_script_sha256"))
            and isinstance(files, dict) and set(files) == set(smoke.WRAPPER_FILES)
            and all(isinstance(f, dict) and set(f) == {"git_blob", "sha256"}
                    and _hex(f["git_blob"], 40) and _hex(f["sha256"], 64) for f in files.values()))


def identity_mismatches(identity, expected) -> list[str]:
    """Names of identity fields that are missing or differ from the expected input."""
    if not expected_ok(expected):
        return ["expected identity input missing or malformed"]
    identity = identity if isinstance(identity, dict) else {}
    return [k for k in IDENTITY_KEYS if identity.get(k) != expected[k]]


def evaluate(report: dict, expected: dict | None) -> tuple[str, dict]:
    """Pure verdict over the whole report, against separately supplied expected identities."""
    iso = report.get("isolation") or {}
    probes = iso.get("egress_probe") or {}
    scen = report.get("scenarios") or {}
    entry = (report.get("identity") or {}).get("wrapper_entry")
    results = {}
    for name, (_web, _worker, _chg, want) in SCENARIOS.items():
        s = scen.get(name)
        if not isinstance(s, dict):
            results[name] = False
            continue
        verdict, checks = evaluate_activation(s, entry)
        ok = verdict == want and s.get("verdict") == verdict
        if want == "fail":
            web = (s.get("roles") or {}).get("web") or {}
            ok = ok and web.get("health_status") == 200 \
                and failed_set(checks) == EXPECTED_FAILS[name]
        results[name] = ok
    checks = {
        "isolation_attested_before_start": iso.get("attested_before_start") is True
        and iso.get("interfaces") == ["lo"]
        and sorted(probes) == sorted(f"{h}:{p}" for h, p in smoke.EGRESS_TARGETS)
        and all(v == "ENETUNREACH" for v in probes.values()),
        "loopback_only_db": iso.get("listen_addresses") == "127.0.0.1"
        and iso.get("hosted_or_production_db") is False,
        "app_worktree_clean": (report.get("identity") or {}).get("app_worktree_clean") is True,
        "identity_matches_expected": identity_mismatches(report.get("identity"), expected) == [],
        **{f"scenario_{k}_as_expected": v for k, v in results.items()},
        "no_jobs_touched": report.get("jobs_rows_at_end") == 0,
        "no_connections_left": report.get("db_connections_at_end") == 0,
    }
    return ("pass" if all(checks.values()) else "fail"), checks


def read_proc(pid: int) -> tuple[dict, list[str]] | None:
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return None
    env = dict(e.split("=", 1) for e in raw.decode().split("\0") if "=" in e)
    return env, [c for c in cmd.decode().split("\0") if c]


def read_ppid(pid: int) -> int | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    return int(stat.rsplit(")", 1)[1].split()[1])


def http_status(url: str, timeout: float = 5) -> int | str:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError as e:
        return type(e).__name__


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def wait_exec(proc: subprocess.Popen, want: list[str], seconds: float = 20) -> list[str]:
    """Wait until the process image is the planned command (or it exits)."""
    t0 = time.time()
    cmd: list[str] = []
    while time.time() - t0 < seconds and proc.poll() is None:
        got = read_proc(proc.pid)
        cmd = got[1] if got else []
        if cmd == want:
            break
        time.sleep(0.2)
    return cmd


def evidence(proc: subprocess.Popen, role: str, launched: list[str], plan, assess) -> dict:
    got = read_proc(proc.pid) if proc.poll() is None else None
    if got is None:
        return {"posture_evidence": None, "launch": {"argv": [Path(launched[0]).name] + launched[1:]}}
    env, cmd = got
    ppid = read_ppid(proc.pid)
    values = {k: env.get(k) for k in POSTURE_KEYS}
    launch_env = {k: env.get(k) for k in LAUNCH_ENV_KEYS}
    try:
        planned = list(plan(env, role, launched[0]))
    except ValueError as exc:
        planned = [f"refused: {exc}"]
    via = len(launched) == 3 and Path(launched[1]).name == "guarded_entry.py" and launched[2] == role
    supervisor = os.getpid()
    return {
        "posture_evidence": {"read_from": "/proc/PID/environ after exec", "environ_posture": values,
                             "environ_launch": launch_env,
                             "wrapper_assess_issues": list(assess(env, expected_role=role))},
        "launch": {"argv": [Path(launched[0]).name] + launched[1:],
                   "exec_cmdline": [Path(cmd[0]).name] + cmd[1:] if cmd else None,
                   "launched_pid": proc.pid, "observed_pid": proc.pid, "observed_ppid": ppid,
                   "supervisor_pid": supervisor,
                   "via_guarded_entry": via, "exec_matches_wrapper_plan": cmd == planned,
                   "same_pid": ppid == supervisor and proc.pid != supervisor}}


def stop(proc: subprocess.Popen) -> int | str:
    if proc.poll() is not None:
        return proc.returncode
    proc.send_signal(signal.SIGTERM)
    try:
        return proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill(); proc.wait()
        return "killed after 30 s"


def run_scenario(name, be, wrap, base, pg, plan, assess, logs: Path) -> dict:
    web_mode, with_worker, web_changes, _expected = SCENARIOS[name]
    py = sys.executable
    entry = [py, str(wrap / "guarded_entry.py")]
    before = {w for w, _ in pg.beats()}
    roles: dict = {}
    procs = {}
    if with_worker:
        wenv = smoke.child_env(base, {"PROCESS_ROLE": "mindmap-worker"})
        launched = entry + ["mindmap-worker"]
        p = subprocess.Popen(launched, cwd=be, env=wenv, stdout=subprocess.DEVNULL,
                             stderr=open(logs / f"{name}-worker.log", "w"))
        procs["mindmap-worker"] = (p, launched)
        wait_exec(p, [py, "-m", "app.jobs.guided_worker"])
    port = str(free_port())
    wenv = smoke.child_env(base, {"PROCESS_ROLE": "web", "PORT": port, **web_changes})
    direct = [py, "-m", "gunicorn", "-w", "1", "-k", "gthread", "--threads", "4",
              "-b", "0.0.0.0:" + port, "--timeout", "300", "app.main:app"]
    launched = entry + ["web"] if web_mode == "wrapper" else direct
    p = subprocess.Popen(launched, cwd=be, env=wenv, stdout=subprocess.DEVNULL,
                         stderr=open(logs / f"{name}-web.log", "w"))
    procs["web"] = (p, launched)
    wait_exec(p, direct)
    url = f"http://127.0.0.1:{port}"
    t0 = time.time()
    health = None
    while time.time() - t0 < 120 and p.poll() is None:
        health = http_status(url + "/health", 3)
        if health == 200:
            break
        time.sleep(0.5)
    web = evidence(p, "web", launched, plan, assess)
    web.update({"health_status": health, "health_seconds": round(time.time() - t0, 1),
                "unauthenticated_list_indexed": http_status(url + "/list-indexed"),
                "ready_status_informational": http_status(url + "/ready")})
    roles["web"] = web
    if with_worker:
        wp, wl = procs["mindmap-worker"]
        first = {w: t for w, t in pg.beats() if w not in before}
        time.sleep(3.5)
        later = {w: t for w, t in pg.beats() if w not in before}
        rec = evidence(wp, "mindmap-worker", wl, plan, assess)
        rec.update({"new_worker_rows": len(later),
                    "heartbeat_advanced": len(first) == 1 and set(first) == set(later)
                    and all(later[w] > first[w] for w in first)})
        roles["mindmap-worker"] = rec
    for role, (proc, _l) in procs.items():
        roles[role]["sigterm_exit"] = stop(proc)
        log = logs / f"{name}-{'web' if role == 'web' else 'worker'}.log"
        roles[role]["stderr_tail"] = log.read_text(errors="replace").strip()[-300:]
    out = {"web_start": web_mode, "worker_started": with_worker,
           "web_posture_changes": {k: v for k, v in web_changes.items()}, "roles": roles}
    out["verdict"], out["checks"] = evaluate_activation(out, str(wrap / "guarded_entry.py"))
    return out


def load_wrapper(wrap: Path):
    sys.path.insert(0, str(wrap))
    import guarded_entry  # noqa: E402
    import posture  # noqa: E402
    return guarded_entry.plan_entry, posture.assess


def verify(report_path: str, expected: dict) -> None:
    report = json.loads(Path(report_path).read_text())
    verdict, checks = evaluate(report, expected)
    print(json.dumps({"result": verdict, "checks": checks,
                      "identity_mismatches": identity_mismatches(report.get("identity"), expected)},
                     indent=1))
    if verdict != "pass":
        raise SystemExit(1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--expected", required=True)
    ap.add_argument("--verify")
    for opt in ("--repo", "--app-ref", "--wrapper-ref", "--workdir", "--out"):
        ap.add_argument(opt)
    a = ap.parse_args()
    expected = json.loads(Path(a.expected).read_text())
    if a.verify:
        verify(a.verify, expected)
        return
    if not all((a.repo, a.app_ref, a.wrapper_ref, a.workdir, a.out)):
        ap.error("a live run needs --repo --app-ref --wrapper-ref --workdir --out")
    if not expected_ok(expected):
        raise SystemExit("expected identity input missing or malformed: nothing started")
    if os.geteuid() == 0:
        raise SystemExit("run as a non-root user")
    work = Path(a.workdir)
    work.mkdir(parents=False)
    report: dict = {
        "record": "M1 RG-01 candidate-only activation check, both guarded roles (test evidence only)",
        "not_claimed": ["restore-to-cutoff", "code-only rollback", "cross-version rollback",
                        "eligibility of any earlier release revision", "production state",
                        "deployment or Compose wiring", "hosted or production database"]}
    report["isolation"] = smoke.attest_isolation()
    if not report["isolation"]["isolated"]:
        report["result"], report["checks"] = evaluate(report, expected)
        Path(a.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        raise SystemExit("not isolated: nothing checked out or started")

    git = smoke.git
    app_commit = git(a.repo, "rev-parse", f"{a.app_ref}^{{commit}}")
    app_tree = git(a.repo, "rev-parse", f"{app_commit}^{{tree}}")
    wrap_commit = git(a.repo, "rev-parse", f"{a.wrapper_ref}^{{commit}}")
    if (app_commit, app_tree) != (expected["app_commit"], expected["app_tree"]):
        raise SystemExit(f"app identity mismatch: {app_commit} {app_tree}: nothing started")
    app = work / "app"
    git(a.repo, "worktree", "add", "--detach", str(app), app_commit)
    be = app / "BE"
    try:
        if (be / "scripts" / "build_proto.py").exists():
            smoke.run([sys.executable, "scripts/build_proto.py"], cwd=be)
        wrap = work / "wrapper"
        wrap.mkdir()
        files = {}
        for fname in smoke.WRAPPER_FILES:
            blob = git(a.repo, "rev-parse", f"{wrap_commit}:{smoke.WRAPPER_DIR}/{fname}")
            data = smoke.run(["git", "-C", a.repo, "cat-file", "blob", blob]).stdout
            (wrap / fname).write_text(data)
            assert git(a.repo, "hash-object", str(wrap / fname)) == blob, fname
            files[fname] = {"git_blob": blob,
                            "sha256": hashlib.sha256((wrap / fname).read_bytes()).hexdigest()}
        here = Path(__file__).resolve()
        report["identity"] = {
            "app_commit": app_commit, "app_tree": app_tree,
            "app_worktree_clean": git(app, "status", "--porcelain", "--untracked-files=no") == "",
            "wrapper_commit": wrap_commit, "wrapper_files": files,
            "wrapper_entry": str(wrap / "guarded_entry.py"),
            "check_script_sha256": hashlib.sha256(here.read_bytes()).hexdigest(),
            "harness_script_sha256": hashlib.sha256(
                (here.parent / "m1_rg01_worker_smoke.py").read_bytes()).hexdigest(),
            "python": sys.version.split()[0]}
        wrong = identity_mismatches(report["identity"], expected)
        if wrong:
            report["result"], report["checks"] = evaluate(report, expected)
            Path(a.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
            raise SystemExit(f"identity differs from --expected ({', '.join(wrong)}): nothing started")
        plan, assess = load_wrapper(wrap)

        pg = smoke.Pg(work)
        try:
            report["isolation"].update({
                "postgres_version": pg.sql("postgres", "SHOW server_version"),
                "listen_addresses": pg.sql("postgres", "SHOW listen_addresses"),
                "database": DB, "hosted_or_production_db": False,
                "cluster": "fresh initdb in the work directory, trust auth, stopped at the end"})
            mig = {"PATH": os.environ["PATH"], "HOME": str(work), "SKIP_DOTENV": "1",
                   "TEST_DATABASE_URL": pg.url, "PYTHONDONTWRITEBYTECODE": "1"}
            smoke.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=be, env=mig)
            report["isolation"]["migrated_heads"] = pg.sql(DB, "SELECT version_num FROM alembic_version")
            data_dir = work / "data"
            data_dir.mkdir()
            logs = work / "logs"
            logs.mkdir()
            base = {"PATH": os.environ["PATH"], "HOME": str(work), "LANG": "C.UTF-8",
                    "PYTHONDONTWRITEBYTECODE": "1", "SKIP_DOTENV": "1", "DATA_DIR": str(data_dir),
                    "JOBS_DATABASE_URL": pg.url, "GUIDED_WORKER_POLL_SECONDS": "1",
                    "GUIDED_WORKER_HEARTBEAT_TTL_SEC": "90",
                    "AUTH_SECRET": "m1-activation-check-throwaway-secret-not-used-elsewhere", **GOOD}
            report["child_env_keys"] = sorted(set(base) | {"PROCESS_ROLE", "PORT"})
            report["scenarios"] = {name: run_scenario(name, be, wrap, base, pg, plan, assess, logs)
                                   for name in SCENARIOS}
            report["jobs_rows_at_end"] = int(pg.sql(DB, "SELECT count(*) FROM guided_mindmap_jobs"))
            time.sleep(1)
            report["db_connections_at_end"] = pg.other_backends()
        finally:
            pg.stop()
    finally:
        subprocess.run(["git", "-C", a.repo, "worktree", "remove", "--force", str(app)],
                       capture_output=True)

    report["result"], report["checks"] = evaluate(report, expected)
    Path(a.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"result": report["result"], "checks": report["checks"],
                      "scenarios": {k: v["verdict"] for k, v in report["scenarios"].items()}},
                     indent=1))
    if report["result"] != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
