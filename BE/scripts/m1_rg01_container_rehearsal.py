#!/usr/bin/env python3
"""M1 RG-01: container rehearsal of both guarded roles on a locally built candidate image.

Asked by Dot Business on #330 (7724473476) with Personal Dot's container requirements
(6345038144). Test evidence only, on a LOCALLY ADJUSTED candidate build of f82f3c6c
(docs/release/m1/packaging): it is not the reproducible release artifact and not release
approval. Says nothing about restore, rollback, production state or deployment wiring.

What runs, all on one private Docker network created with ``--internal`` and removed at the
end, with no published port anywhere:
- a throwaway PostgreSQL container (data on tmpfs, database name ending ``_test``, network
  alias ``db`` so the candidate's own test-database guard accepts it), migrated by the
  candidate image itself;
- a test-only wrapper image built ``FROM`` the candidate image id with the two wrapper files
  copied byte for byte from the wrapper commit. That build is reproducible
  (SOURCE_DATE_EPOCH=0, rewrite-timestamp, no attestations); its inputs and its output id are
  pinned in the expected file, and a different output stops the run before anything starts;
- per scenario, one container per role. HTTP probes come from a throwaway probe container on
  the same internal network; nothing is reachable from outside it.

Per role, the verdict recomputes everything from raw observations (Personal Dot 6345038144):
the container's immutable id, the image id it runs (compared with the independently expected
wrapper image id, never with what the harness meant to start), the inspected entrypoint and
arguments, and the process seen from the host at that container's own ``State.Pid``: its
cmdline and environment after exec, its PID inside its own namespace (``NSpid`` ends in 1)
and its cgroup naming that container id. Both roles are PID 1 in separate containers, so the
process-harness parent-PID predicate is not reused; the binding is container id ->
``State.Pid`` -> namespace and cgroup, and the two rows must name different containers and
processes (M1-PD-007). Worker liveness is recomputed from the two raw heartbeat observations:
exactly one new worker identity, the same in both, with a strictly later time (M1-PD-008).
A missing or mismatched observation fails that role even when ``/health`` or the heartbeat is
green. Only raw observations are recorded, so no
recorded boolean can stand in for a check.

Scenarios: ``candidate`` (both roles through the wrapper image, must pass);
``web_bypass_auth_unset`` and ``web_bypass_posture_set`` (web from the candidate image's own
default command, no guard); ``worker_absent`` (no worker container). Each of the last three
must fail with exactly the expected failed checks while web ``/health`` still answers 200.

    python m1_rg01_container_rehearsal.py --repo CLONE --wrapper-ref REF --wrapctx NEW_DIR \
        --expected EXPECTED.json --out REPORT.json          # needs the Docker daemon (root)
    python m1_rg01_container_rehearsal.py --verify REPORT.json --expected EXPECTED.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m1_rg01_activation_check as act  # noqa: E402  (posture and plan mirrors)

ROLES = act.ROLES
POSTURE_KEYS = act.POSTURE_KEYS
LAUNCH_ENV_KEYS = act.LAUNCH_ENV_KEYS
GOOD = act.GOOD
DB = "m1_rg01_worker_test"
WRAPPER_DIR = "docs/release/m1/fixtures/rg01"
WRAPPER_FILES = ("guarded_entry.py", "posture.py")
WRAPPER_ENTRY = "/opt/rg01/guarded_entry.py"
CONTAINER_PYTHON = "/opt/venv/bin/python"
EGRESS_TARGETS = (("1.1.1.1", 443), ("8.8.8.8", 53))
WRAPPER_DOCKERFILE = """\
# Test-only, intentionally nonprod wrapper layer for the RG-01 container rehearsal.
# Not a release artifact. The base is pinned by the build arg CANDIDATE (an image id).
ARG CANDIDATE
FROM ${CANDIDATE}
COPY guarded_entry.py posture.py /opt/rg01/
ENTRYPOINT ["python", "/opt/rg01/guarded_entry.py"]
CMD []
"""
# scenario -> (image for web: "wrapper" or "candidate", start the worker?, web changes, verdict)
SCENARIOS = {
    "candidate": ("wrapper", True, {}, "pass"),
    "web_bypass_auth_unset": ("candidate", True, {"AUTH_PROTECT_APP_APIS": None}, "fail"),
    "web_bypass_posture_set": ("candidate", True, {}, "fail"),
    "worker_absent": ("wrapper", False, {}, "fail"),
}
ALL_ROLE_CHECKS = ("identity_bound", "entrypoint_is_guard", "exec_matches_plan",
                   "launched_via_guard", "posture_present", "posture_ok", "isolated", "live")
# clean_stop also fails for both bypasses: the candidate image's own default command is
# ``sh -c "gunicorn ..."``, so PID 1 is sh, which does not pass SIGTERM on; Docker kills it
# after the 20 s grace period (exit 137). Recorded as a finding, not hidden.
EXPECTED_FAILS = {
    "web_bypass_auth_unset": {"web": {"identity_bound", "entrypoint_is_guard", "exec_matches_plan",
                                      "launched_via_guard", "posture_ok", "anonymous_denied",
                                      "clean_stop"}},
    "web_bypass_posture_set": {"web": {"identity_bound", "entrypoint_is_guard",
                                       "exec_matches_plan", "launched_via_guard", "clean_stop"}},
    "worker_absent": {"mindmap-worker": {*ALL_ROLE_CHECKS, "clean_stop"}},
}
# Cross-row check (M1-PD-007), reported under "pair": the two role rows must describe two
# different containers and processes whenever both are present.
IDENTITY_KEYS = ("app_commit", "app_tree", "candidate_image_id", "wrapper_commit",
                 "wrapper_files", "wrapper_dockerfile_sha256", "wrapper_image_id",
                 "postgres_image_id", "rehearsal_script_sha256", "check_script_sha256")
_HEX = frozenset("0123456789abcdef")


def _hex(v, n: int) -> bool:
    return isinstance(v, str) and len(v) == n and set(v) <= _HEX


def _img(v) -> bool:
    return isinstance(v, str) and v.startswith("sha256:") and _hex(v[7:], 64)


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# ------------------------------------------------------------------ pure verdict


def role_checks(role: str, rec, expected_image, network) -> dict:
    """Per-role predicates over raw observations only."""
    rec = rec if isinstance(rec, dict) else {}
    c = rec.get("container") if isinstance(rec.get("container"), dict) else {}
    p = rec.get("process") if isinstance(rec.get("process"), dict) else {}
    cid, pid, nspid = c.get("id"), c.get("host_pid"), p.get("nspid")
    identity = (_hex(cid, 64) and _img(expected_image) and c.get("image_id") == expected_image
                and _int(pid) and pid > 1 and isinstance(nspid, list) and len(nspid) >= 2
                and all(_int(x) for x in nspid) and nspid[0] == pid and nspid[-1] == 1
                and p.get("cgroup_names_container") == cid
                and p.get("read_from") == "host /proc/<container State.Pid> after exec")
    entry = c.get("path") == "python" and c.get("args") == [WRAPPER_ENTRY, role]
    values, launch_env = p.get("environ_posture"), p.get("environ_launch")
    present = isinstance(values, dict) and set(values) == set(POSTURE_KEYS) \
        and all(v is None or isinstance(v, str) for v in values.values())
    posture_ok = present and act.posture_issues(values, role) == []
    plan = act.planned_exec(role, CONTAINER_PYTHON, launch_env) \
        if posture_ok and isinstance(launch_env, dict) and set(launch_env) == set(LAUNCH_ENV_KEYS) \
        else None  # the wrapper refuses bad posture, so there is no plan to match
    cmd = p.get("cmdline")
    matches = plan is not None and isinstance(cmd, list) and cmd == plan
    egress = rec.get("egress")
    isolated = (isinstance(network, dict) and c.get("networks") == [network.get("name")]
                and network.get("internal") is True and c.get("published_ports") == []
                and c.get("privileged") is False and isinstance(egress, dict)
                and sorted(egress) == sorted(f"{h}:{q}" for h, q in EGRESS_TARGETS)
                and all(v == "ENETUNREACH" for v in egress.values()))
    out = {"identity_bound": identity, "entrypoint_is_guard": entry, "exec_matches_plan": matches,
           "launched_via_guard": identity and entry and matches,
           "posture_present": present, "posture_ok": posture_ok, "isolated": isolated}
    if role == "web":
        out["live"] = rec.get("health_status") == 200
        out["anonymous_denied"] = rec.get("unauthenticated_list_indexed") == 401
    else:
        out["live"] = heartbeat_advanced(rec.get("heartbeat_first"), rec.get("heartbeat_second"))
    out["clean_stop"] = rec.get("stop_exit") == 0 and rec.get("stop_signal") == "SIGTERM"
    return out


def _beatmap(v) -> bool:
    return isinstance(v, dict) and all(isinstance(k, str) and k.startswith("mindmap-worker:")
                                       and isinstance(t, (int, float)) and not isinstance(t, bool)
                                       for k, t in v.items())


def heartbeat_advanced(first, second) -> bool:
    """M1-PD-008: both raw observations hold only worker rows that appeared after the container
    started. Exactly one worker identity, the same one in both, with a strictly later time."""
    if not (_beatmap(first) and _beatmap(second)) or len(first) != 1 or len(second) != 1:
        return False
    (wid, t1), = first.items()
    return wid in second and second[wid] > t1


def distinct_roles(roles: dict) -> bool:
    """M1-PD-007: when both role rows are present they must describe different containers and
    different processes (full container id, host PID, and the namespace chain's host PID)."""
    recs = [roles.get(r) for r in ROLES]
    if not all(isinstance(r, dict) for r in recs):
        return True  # a missing row already fails its own role checks
    def ident(r):
        c = r.get("container") if isinstance(r.get("container"), dict) else {}
        p = r.get("process") if isinstance(r.get("process"), dict) else {}
        ns = p.get("nspid")
        return c.get("id"), c.get("host_pid"), ns[0] if isinstance(ns, list) and ns else None, \
            p.get("cgroup_names_container")
    a, b = ident(recs[0]), ident(recs[1])
    return all(x is not None and y is not None and x != y for x, y in zip(a, b))


def evaluate_scenario(s, expected_image, network) -> tuple[str, dict]:
    roles = (s or {}).get("roles") if isinstance(s, dict) else None
    roles = roles if isinstance(roles, dict) else {}
    checks = {r: role_checks(r, roles.get(r), expected_image, network) for r in ROLES}
    checks["pair"] = {"distinct_roles": distinct_roles(roles)}
    return ("pass" if all(all(c.values()) for c in checks.values()) else "fail"), checks


def failed_set(checks: dict) -> dict:
    return {r: {k for k, v in c.items() if not v} for r, c in checks.items() if not all(c.values())}


def expected_ok(expected) -> bool:
    if not isinstance(expected, dict) or set(expected) != set(IDENTITY_KEYS):
        return False
    files = expected.get("wrapper_files")
    return (all(_hex(expected[k], 40) for k in ("app_commit", "app_tree", "wrapper_commit"))
            and all(_img(expected[k]) for k in ("candidate_image_id", "wrapper_image_id",
                                                 "postgres_image_id"))
            and all(_hex(expected[k], 64) for k in ("wrapper_dockerfile_sha256",
                                                     "rehearsal_script_sha256",
                                                     "check_script_sha256"))
            and isinstance(files, dict) and set(files) == set(WRAPPER_FILES)
            and all(isinstance(f, dict) and set(f) == {"git_blob", "sha256"}
                    and _hex(f["git_blob"], 40) and _hex(f["sha256"], 64) for f in files.values()))


def identity_mismatches(identity, expected) -> list[str]:
    if not expected_ok(expected):
        return ["expected identity input missing or malformed"]
    identity = identity if isinstance(identity, dict) else {}
    return [k for k in IDENTITY_KEYS if identity.get(k) != expected[k]]


def evaluate(report, expected) -> tuple[str, dict]:
    """Whole-report verdict against a separately supplied expected-identity file."""
    report = report if isinstance(report, dict) else {}
    net = report.get("network")
    db = report.get("database") if isinstance(report.get("database"), dict) else {}
    want_image = expected.get("wrapper_image_id") if expected_ok(expected) else None
    scen = report.get("scenarios") if isinstance(report.get("scenarios"), dict) else {}
    results = {}
    for name, (_web, _worker, _chg, want) in SCENARIOS.items():
        s = scen.get(name)
        verdict, checks = evaluate_scenario(s, want_image, net)
        ok = isinstance(s, dict) and verdict == want
        if want == "fail":
            web = ((s or {}).get("roles") or {}).get("web") if ok else None
            ok = ok and isinstance(web, dict) and web.get("health_status") == 200 \
                and failed_set(checks) == EXPECTED_FAILS[name]
        results[name] = ok
    checks = {
        "identity_matches_expected": identity_mismatches(report.get("identity"), expected) == [],
        "network_internal": isinstance(net, dict) and net.get("internal") is True
        and net.get("driver") == "bridge" and isinstance(net.get("name"), str)
        and net.get("name", "").startswith("rg01-"),
        "database_disposable": isinstance(net, dict) and db.get("networks") == [net.get("name")]
        and db.get("published_ports") == [] and db.get("data_on_tmpfs") is True
        and db.get("database") == DB and db.get("image_id") == (expected or {}).get("postgres_image_id")
        and db.get("migrated_by_candidate_image") is True,
        **{f"scenario_{k}_as_expected": v for k, v in results.items()},
        "no_jobs_touched": report.get("jobs_rows_at_end") == 0,
        "cleaned_up": report.get("containers_left") == [] and report.get("network_removed") is True,
    }
    return ("pass" if all(checks.values()) else "fail"), checks


# ------------------------------------------------------------------ live run (Docker)


def sh(args, check=True, **kw) -> subprocess.CompletedProcess:
    p = subprocess.run(args, capture_output=True, text=True, **kw)
    if check and p.returncode != 0:
        raise RuntimeError(f"{args[:3]} failed: {p.stderr.strip()[-400:]}")
    return p


def docker(*args, check=True, **kw) -> str:
    return sh(["docker", *args], check=check, **kw).stdout.strip()


def inspect(cid: str) -> dict:
    return json.loads(docker("inspect", cid))[0]


def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(repo, *args) -> str:
    return sh(["git", "-c", "safe.directory=*", "-C", repo, *args]).stdout.strip()


def container_view(info: dict) -> dict:
    ports = info.get("NetworkSettings", {}).get("Ports") or {}
    bound = info.get("HostConfig", {}).get("PortBindings") or {}
    return {"id": info["Id"], "name": info["Name"].lstrip("/"), "image_id": info["Image"],
            "path": info["Path"], "args": info["Args"],
            "networks": sorted((info.get("NetworkSettings", {}).get("Networks") or {})),
            "published_ports": sorted({k for k, v in {**ports, **bound}.items() if v}),
            "privileged": info.get("HostConfig", {}).get("Privileged"),
            "host_pid": info.get("State", {}).get("Pid")}


def proc_view(pid: int, cid: str, want_cmd0: str, seconds: float = 25) -> dict:
    """Observe the process at the container's host PID once it has exec'd away from the
    wrapper (or straight away for an unguarded start)."""
    base = Path(f"/proc/{pid}")
    deadline = time.time() + seconds
    cmd: list[str] = []
    while time.time() < deadline:
        try:
            cmd = [c.decode() for c in (base / "cmdline").read_bytes().split(b"\0") if c]
        except OSError:
            cmd = []
        if cmd and WRAPPER_ENTRY not in cmd and (cmd[0] == want_cmd0 or want_cmd0 == "*"):
            break
        time.sleep(0.25)
    try:
        env = dict(kv.split("=", 1) for kv in (base / "environ").read_bytes().decode().split("\0")
                   if "=" in kv)
        status = (base / "status").read_text().splitlines()
        nspid = next((list(map(int, s.split()[1:])) for s in status if s.startswith("NSpid:")), None)
        cg = (base / "cgroup").read_text()
    except OSError:
        return {"read_from": "host /proc/<container State.Pid> after exec", "cmdline": cmd or None}
    return {"read_from": "host /proc/<container State.Pid> after exec", "cmdline": cmd,
            "nspid": nspid, "cgroup_names_container": cid if cid in cg else None,
            "environ_posture": {k: env.get(k) for k in POSTURE_KEYS},
            "environ_launch": {k: env.get(k) for k in LAUNCH_ENV_KEYS}}


def egress_probe(pid: int) -> dict:
    code = ("import socket,errno,sys\nout={}\nfor h,p in %r:\n s=socket.socket(socket.AF_INET,"
            "socket.SOCK_DGRAM if p==53 else socket.SOCK_STREAM);s.settimeout(3)\n try:\n"
            "  s.connect((h,p));out[f'{h}:{p}']='connected'\n except OSError as e:\n"
            "  out[f'{h}:{p}']=errno.errorcode.get(e.errno,str(e))\nprint(__import__('json')"
            ".dumps(out))") % (EGRESS_TARGETS,)
    p = sh(["nsenter", "-t", str(pid), "-n", sys.executable, "-I", "-c", code], check=False)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {}


def http_probe(net: str, candidate: str, url: str) -> int | str:
    p = sh(["docker", "run", "--rm", "--network", net, "--entrypoint", "curl", candidate,
            "-s", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", url], check=False)
    out = p.stdout.strip()
    return int(out) if out.isdigit() and out != "000" else (out or p.stderr.strip()[-120:])


def wait_http(net, candidate, url, seconds=90) -> int | str:
    deadline, got = time.time() + seconds, None
    while time.time() < deadline:
        got = http_probe(net, candidate, url)
        if got == 200:
            return got
        time.sleep(2)
    return got


def psql(pg: str, q: str) -> str:
    return docker("exec", pg, "psql", "-U", "postgres", "-d", DB, "-At", "-v", "ON_ERROR_STOP=1",
                  "-c", q)


def beats(pg: str) -> dict:
    rows = psql(pg, "SELECT worker_id || '|' || extract(epoch FROM heartbeat_at) "
                    "FROM guided_mindmap_worker_heartbeats")
    return {k: float(v) for k, v in (r.split("|", 1) for r in rows.splitlines() if r)}


def stop_container(cid: str) -> dict:
    docker("stop", "-s", "SIGTERM", "-t", "20", cid, check=False)
    st = inspect(cid).get("State", {})
    return {"stop_signal": "SIGTERM", "stop_exit": st.get("ExitCode"), "oom": st.get("OOMKilled")}


def build_wrapper(repo, wrapper_ref, wrapctx: Path, candidate) -> dict:
    wrapctx.mkdir(parents=False)
    commit = git(repo, "rev-parse", f"{wrapper_ref}^{{commit}}")
    files = {}
    for name in WRAPPER_FILES:
        blob = git(repo, "rev-parse", f"{commit}:{WRAPPER_DIR}/{name}")
        data = subprocess.run(["git", "-c", "safe.directory=*", "-C", repo, "cat-file", "blob", blob],
                              capture_output=True, check=True).stdout
        (wrapctx / name).write_bytes(data)
        assert git(repo, "hash-object", str(wrapctx / name)) == blob, name
        files[name] = {"git_blob": blob, "sha256": hashlib.sha256(data).hexdigest()}
    (wrapctx / "Dockerfile.rg01-wrapper").write_text(WRAPPER_DOCKERFILE)
    tag = "rg01-wrapper:" + candidate["id"][7:19]
    sh(["docker", "build", "-q", "--provenance=false", "--sbom=false", "--network", "none",
        "--build-arg", "SOURCE_DATE_EPOCH=0", "--build-arg", f"CANDIDATE={candidate['ref']}",
        "-f", str(wrapctx / "Dockerfile.rg01-wrapper"),
        "--output", f"type=image,name={tag},rewrite-timestamp=true", str(wrapctx)],
       env={**os.environ, "SOURCE_DATE_EPOCH": "0"})
    return {"wrapper_commit": commit, "wrapper_files": files, "wrapper_tag": tag,
            "wrapper_dockerfile_sha256": sha256_file(wrapctx / "Dockerfile.rg01-wrapper"),
            "wrapper_image_id": docker("image", "inspect", tag, "--format", "{{.Id}}")}


def base_env(pg_alias="db") -> dict:
    return {"SKIP_DOTENV": "1", "LANG": "C.UTF-8", "PORT": "8080",
            "JOBS_DATABASE_URL": f"postgresql://postgres@{pg_alias}:5432/{DB}",
            "GUIDED_WORKER_POLL_SECONDS": "1", "GUIDED_WORKER_HEARTBEAT_TTL_SEC": "90",
            "AUTH_SECRET": "m1-container-rehearsal-throwaway-secret-not-used-elsewhere", **GOOD}


def env_args(env: dict) -> list[str]:
    out = []
    for k, v in env.items():
        if v is not None:
            out += ["-e", f"{k}={v}"]
    return out


def start(name, net, image, env, role=None) -> str:
    cmd = ["docker", "run", "-d", "--name", name, "--network", net, *env_args(env), image] + ([role] if role else [])
    return sh(cmd).stdout.strip()


def run_scenario(run_id, name, net, pg, ids) -> dict:
    web_how, worker_on, web_changes, _want = SCENARIOS[name]
    roles, started = {}, []
    try:
        if worker_on:
            before = beats(pg)
            wenv = act.smoke.child_env(base_env(), {"PROCESS_ROLE": "mindmap-worker"})
            cid = start(f"{run_id}-{name}-worker", net, ids["wrapper"], wenv, "mindmap-worker")
            started.append(cid)
            info = inspect(cid)
            rec = {"container": container_view(info)}
            rec["process"] = proc_view(info["State"]["Pid"], cid, CONTAINER_PYTHON)
            rec["egress"] = egress_probe(info["State"]["Pid"])
            deadline, first = time.time() + 60, {}
            while time.time() < deadline and not first:
                first = {k: v for k, v in beats(pg).items() if k not in before}
                if not first:
                    time.sleep(0.5)
            time.sleep(3.5)
            # raw observations only; the verdict recomputes liveness from them (M1-PD-008)
            rec["heartbeat_first"] = first
            rec["heartbeat_second"] = {k: v for k, v in beats(pg).items() if k not in before}
            roles["mindmap-worker"] = rec
        wenv = act.smoke.child_env(base_env(), {"PROCESS_ROLE": "web", **web_changes})
        image = ids["wrapper"] if web_how == "wrapper" else ids["candidate"]
        cid = start(f"{run_id}-{name}-web", net, image, wenv, "web" if web_how == "wrapper" else None)
        started.append(cid)
        info = inspect(cid)
        rec = {"container": container_view(info)}
        rec["process"] = proc_view(info["State"]["Pid"], cid,
                                   CONTAINER_PYTHON if web_how == "wrapper" else "*")
        rec["egress"] = egress_probe(info["State"]["Pid"])
        host = f"{run_id}-{name}-web"
        rec["health_status"] = wait_http(net, ids["candidate"], f"http://{host}:8080/health")
        rec["ready_status"] = http_probe(net, ids["candidate"], f"http://{host}:8080/ready")
        rec["unauthenticated_list_indexed"] = http_probe(net, ids["candidate"],
                                                         f"http://{host}:8080/list-indexed")
        roles["web"] = rec
    finally:
        for cid in started:
            res = stop_container(cid)
            for rec in roles.values():
                if rec["container"]["id"] == cid:
                    rec.update(res)
            log = docker("logs", "--tail", "15", cid, check=False)
            for rec in roles.values():
                if rec["container"]["id"] == cid:
                    rec["log_tail"] = log[-600:]
            docker("rm", "-f", cid, check=False)
    verdict, checks = evaluate_scenario({"roles": roles}, ids["wrapper_id"], ids["network"])
    return {"roles": roles, "verdict": verdict, "checks": checks}


def live(a, expected) -> dict:
    if os.geteuid() != 0:
        raise SystemExit("needs the Docker daemon: run as root")
    report: dict = {"record": "M1 RG-01 container rehearsal (test evidence only)",
                    "label": "LOCALLY ADJUSTED CANDIDATE BUILD - not the release artifact, "
                             "not release approval",
                    "not_claimed": ["release artifact", "restore", "rollback", "production state",
                                    "deployment wiring", "public ingress"]}
    cand_ref = a.candidate_ref
    cand_id = docker("image", "inspect", cand_ref, "--format", "{{.Id}}")
    pg_id = docker("image", "inspect", a.postgres_ref, "--format", "{{.Id}}")
    app_commit = expected["app_commit"]
    ident = {"app_commit": app_commit, "app_tree": git(a.repo, "rev-parse", f"{app_commit}^{{tree}}"),
             "candidate_image_id": cand_id, "postgres_image_id": pg_id,
             "rehearsal_script_sha256": sha256_file(__file__),
             "check_script_sha256": sha256_file(act.__file__)}
    ident.update(build_wrapper(a.repo, a.wrapper_ref, Path(a.wrapctx),
                               {"ref": cand_ref, "id": cand_id}))
    report["identity"] = ident
    bad = identity_mismatches(ident, expected)
    if bad:
        report["result"], report["checks"] = "fail", {"identity_matches_expected": False,
                                                       "mismatched": bad}
        return report  # nothing started

    run_id = "rg01-" + secrets.token_hex(4)
    net = run_id + "-net"
    docker("network", "create", "--internal", "--driver", "bridge", net)
    started_pg = None
    try:
        ninfo = json.loads(docker("network", "inspect", net))[0]
        report["network"] = {"name": ninfo["Name"], "internal": ninfo["Internal"],
                             "driver": ninfo["Driver"]}
        started_pg = sh(["docker", "run", "-d", "--name", f"{run_id}-pg", "--network", net,
                         "--network-alias", "db", "--tmpfs", "/var/lib/postgresql/data",
                         "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={DB}",
                         a.postgres_ref]).stdout.strip()
        pg = started_pg
        for _ in range(60):
            if sh(["docker", "exec", pg, "pg_isready", "-U", "postgres", "-d", DB],
                  check=False).returncode == 0 and \
                    sh(["docker", "exec", pg, "psql", "-U", "postgres", "-d", DB, "-Atc", "SELECT 1"],
                       check=False).returncode == 0:
                break
            time.sleep(1)
        pinfo = inspect(pg)
        mig = sh(["docker", "run", "--rm", "--network", net, "-e", "SKIP_DOTENV=1",
                  "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{DB}",
                  "--entrypoint", "python", cand_ref, "-m", "alembic", "upgrade", "head"],
                 check=False)
        heads = psql(pg, "SELECT version_num FROM alembic_version") if mig.returncode == 0 else None
        pv = container_view(pinfo)
        report["database"] = {"image_id": pinfo["Image"], "networks": pv["networks"],
                              "published_ports": pv["published_ports"],
                              "data_on_tmpfs": "/var/lib/postgresql/data" in
                              (pinfo.get("HostConfig", {}).get("Tmpfs") or {}),
                              "database": DB, "migrated_by_candidate_image": mig.returncode == 0,
                              "migrated_heads": heads, "migration_log_tail": mig.stdout[-300:]
                              + mig.stderr[-300:]}
        if mig.returncode != 0:
            raise RuntimeError("migration failed")
        ids = {"candidate": cand_ref, "wrapper": ident["wrapper_tag"],
               "wrapper_id": expected["wrapper_image_id"], "network": report["network"]}
        report["scenarios"] = {n: run_scenario(run_id, n, net, pg, ids) for n in SCENARIOS}
        report["jobs_rows_at_end"] = int(psql(pg, "SELECT count(*) FROM guided_mindmap_jobs"))
    finally:
        if started_pg:
            docker("rm", "-f", started_pg, check=False)
        report["containers_left"] = [c for c in docker("ps", "-aq", "--filter", f"name={run_id}",
                                                       check=False).split() if c]
        docker("network", "rm", net, check=False)
        report["network_removed"] = sh(["docker", "network", "inspect", net],
                                       check=False).returncode != 0
    report["result"], report["checks"] = evaluate(report, expected)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--expected", required=True)
    ap.add_argument("--verify")
    for k in ("--repo", "--wrapper-ref", "--wrapctx", "--out", "--candidate-ref", "--postgres-ref"):
        ap.add_argument(k)
    a = ap.parse_args()
    expected = json.loads(Path(a.expected).read_text())
    if a.verify:
        report = json.loads(Path(a.verify).read_text())
    else:
        for k in ("repo", "wrapper_ref", "wrapctx", "out", "candidate_ref", "postgres_ref"):
            if not getattr(a, k):
                raise SystemExit(f"--{k.replace('_', '-')} is required for a live run")
        report = live(a, expected)
        Path(a.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    result, checks = evaluate(report, expected)
    print(json.dumps({"result": result, "checks": checks}, indent=1))
    if result != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
