#!/usr/bin/env python3
"""M1 RG-12/RG-13: re-entry lifecycle rehearsal on a disposable Compose project.

Asked on #330 (7728588876) after Personal Dot's addendum (6347057619). Test-only lane on a
LOCALLY ADJUSTED candidate build of f82f3c6c (docs/release/m1/packaging): not the release
artifact, not release approval, and not a rollback qualification. It does not run or change
``deploy.sh``, ``rollback.sh``, ``restore.sh``, ``docker-compose.prod.yml`` or any production
configuration. It models the three states that the acceptance asks to keep apart and records
ordered events for each re-entry:

1. live: the process answers ``/health`` (what lets Compose start the worker after web);
2. application-ready: this exact guarded web/worker pair, recomputed from raw observations
   (image id per role, posture and exec read from the host's ``/proc``, an advancing worker
   heartbeat, anonymous access denied, the restored data marker where a restore ran);
3. admitted: only then is the separately controlled ingress started.

The project (generated compose text pinned by hash) has a ``db`` (PostgreSQL on tmpfs), a
``backend`` and a ``mindmap-worker`` with the production ordering (worker ``depends_on``
backend ``service_healthy``), both on an internal ``app`` network, and an ``ingress`` (a
stdlib reverse proxy in profile ``ingress``) that is the only service also on an internal
``edge`` network. Probes for ingress come from a throwaway client on ``edge`` only. No port
is published and neither network reaches the outside.

Re-entries, run in this order on one project: ``activation`` (candidate wrapper image),
``code_rollback`` (to a synthetic target image: the same wrapper with one added label, so a
different immutable id; it proves ordering only, not compatibility), ``restore_activation``
(stop, swap the data dir for a synthetic archive, start), ``restore_recovery`` (the swap fails
after the current data is moved aside; the previous data is put back and started; reported
as a failed restore, never as success), ``data_only_restore`` (data swapped, nothing started,
labelled data-only, ingress stays closed). Negative controls: ``neg_missing_worker`` (healthy
web, no worker) and ``neg_unexpected_web_image`` (web runs an image other than the intended
one; it stands in for an incompatible reader by identity only). Both must stay closed and
report ``blocked``.

    python m1_rg12_lifecycle_rehearsal.py --identity-only ... --out IDENTITY.json   # no start
    python m1_rg12_lifecycle_rehearsal.py --repo CLONE --wrapper-ref REF --workdir NEW_DIR \
        --candidate-ref REF --postgres-ref REF --expected EXPECTED.json --out REPORT.json
    python m1_rg12_lifecycle_rehearsal.py --verify REPORT.json --expected EXPECTED.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m1_rg01_activation_check as act  # noqa: E402
import m1_rg01_container_rehearsal as crs  # noqa: E402  (role checks and Docker helpers)

ROLES = act.ROLES
SERVICE = {"web": "backend", "mindmap-worker": "mindmap-worker"}
DB = crs.DB
MARKER_PATH = "app/memory/m1_restore_marker.txt"
READINESS_CHECKS = ("identity_bound", "entrypoint_is_guard", "exec_matches_plan",
                    "launched_via_guard", "posture_present", "posture_ok", "isolated", "live")
WEB_EXTRA = ("anonymous_denied",)

TARGET_DOCKERFILE = """\
# Test-only synthetic rollback target: the RG-01 wrapper image plus one label, so that it has
# a different immutable id. Same code. It proves lifecycle ordering, not compatibility.
ARG BASE
FROM ${BASE}
LABEL org.studymap.m1.test="synthetic-rollback-target"
"""

PROXY = """\
# Test-only ingress for the RG-12 lifecycle rehearsal: forwards to backend:8080.
import http.server, urllib.error, urllib.request
UP = "http://backend:8080"
SKIP = {"host", "connection", "content-length"}
class H(http.server.BaseHTTPRequestHandler):
    def _go(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        req = urllib.request.Request(UP + self.path, data=body, method=self.command,
                                     headers={k: v for k, v in self.headers.items()
                                              if k.lower() not in SKIP})
        try:
            r = urllib.request.urlopen(req, timeout=30)
            code, data, ct = r.status, r.read(), r.headers.get("Content-Type")
        except urllib.error.HTTPError as e:
            code, data, ct = e.code, e.read(), e.headers.get("Content-Type")
        except OSError:
            code, data, ct = 502, b"", None
        self.send_response(code)
        if ct:
            self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    do_GET = do_POST = _go
http.server.ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
"""


def role_env(role: str) -> dict:
    """Production-shaped environment (docker-compose.prod.yml values), test database."""
    env = act.smoke.child_env(crs.base_env(), {"PROCESS_ROLE": role})
    env.update({"DATA_DIR": "/app", "WEB_CONCURRENCY": "1", "GUNICORN_THREADS": "4",
                "GUNICORN_TIMEOUT": "120", "GUIDED_JOB_STORE_BACKEND": "postgres",
                "JOBS_DB_PATH": "/app/memory/jobs.sqlite", "LOG_DB_PATH": "/app/memory/logs.sqlite",
                "CONVERSATIONS_DB_PATH": "/app/memory/conversations.sqlite",
                "USERS_DB_PATH": "/app/memory/users.sqlite"})
    return dict(sorted(env.items()))


def compose_doc() -> dict:
    vols = [f"${{DATA_ROOT}}/data/{d}:/app/{d}" for d in ("index", "memory", "input_docs")]
    return {
        "services": {
            "db": {"image": "${PG_IMAGE}", "networks": ["app"],
                   "environment": {"POSTGRES_HOST_AUTH_METHOD": "trust", "POSTGRES_DB": DB},
                   "tmpfs": ["/var/lib/postgresql/data"],
                   "healthcheck": {"test": ["CMD-SHELL", f"pg_isready -U postgres -d {DB}"],
                                   "interval": "2s", "timeout": "3s", "retries": 30}},
            "backend": {"image": "${WEB_IMAGE}", "command": ["web"], "networks": ["app"],
                        "environment": role_env("web"), "volumes": vols,
                        "depends_on": {"db": {"condition": "service_healthy"}},
                        "healthcheck": {"test": ["CMD-SHELL",
                                                 "curl -fsS http://localhost:8080/health || exit 1"],
                                        "interval": "3s", "timeout": "3s", "retries": 60,
                                        "start_period": "90s"}},
            "mindmap-worker": {"image": "${WORKER_IMAGE}", "command": ["mindmap-worker"],
                               "networks": ["app"], "environment": role_env("mindmap-worker"),
                               "volumes": vols,
                               "depends_on": {"backend": {"condition": "service_healthy"}}},
            "ingress": {"image": "${PROXY_IMAGE}", "profiles": ["ingress"],
                        "entrypoint": ["python", "-I", "/ingress/proxy.py"],
                        "networks": ["app", "edge"],
                        "volumes": ["${INGRESS_DIR}:/ingress:ro"]},
        },
        "networks": {"app": {"internal": True}, "edge": {"internal": True}},
    }


def compose_text() -> str:
    return json.dumps(compose_doc(), indent=2, sort_keys=True) + "\n"


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


SCENARIOS = {
    # name: action, image per role actually started, image per role intended, admit, label,
    #       success, restored marker expected in the running roles (or on disk for data-only)
    "activation": dict(action="activate", run={"web": "candidate", "mindmap-worker": "candidate"},
                       intended={"web": "candidate", "mindmap-worker": "candidate"}, admit=True,
                       label="activated", success=True, marker="m1-marker-A"),
    "code_rollback": dict(action="rollback", run={"web": "target", "mindmap-worker": "target"},
                          intended={"web": "target", "mindmap-worker": "target"}, admit=True,
                          label="rolled_back", success=True, marker="m1-marker-A"),
    "restore_activation": dict(action="restore", run={"web": "target", "mindmap-worker": "target"},
                               intended={"web": "target", "mindmap-worker": "target"}, admit=True,
                               label="restored_active", success=True, marker="m1-marker-B"),
    "restore_recovery": dict(action="restore_recover",
                             run={"web": "target", "mindmap-worker": "target"},
                             intended={"web": "target", "mindmap-worker": "target"}, admit=True,
                             label="restore_failed_previous_data_restored", success=False,
                             marker="m1-marker-B"),
    "data_only_restore": dict(action="data_swap_only", run={}, intended={}, admit=False,
                              label="data_only_not_activated", success=False, marker="m1-marker-C"),
    "neg_missing_worker": dict(action="start_web_only", run={"web": "target"},
                               intended={"web": "target", "mindmap-worker": "target"}, admit=False,
                               label="blocked", success=False, marker=None),
    "neg_unexpected_web_image": dict(action="start_unexpected_web",
                                     run={"web": "candidate", "mindmap-worker": "target"},
                                     intended={"web": "target", "mindmap-worker": "target"},
                                     admit=False, label="blocked", success=False, marker=None),
}
ACTIVATING = ("activate", "rollback", "restore", "restore_recover")
SWAPPING = ("restore", "restore_recover", "data_swap_only")
EXPECTED_BLOCKED = {
    "neg_missing_worker": {"mindmap-worker": set(READINESS_CHECKS)},
    "neg_unexpected_web_image": {"web": {"identity_bound", "launched_via_guard"}},
}
IDENTITY_KEYS = crs.IDENTITY_KEYS + ("target_dockerfile_sha256", "target_image_id",
                                     "compose_sha256", "proxy_sha256", "lifecycle_script_sha256")


# ------------------------------------------------------------------ pure verdict


def _hex(v, n):
    return crs._hex(v, n)


NO_PATH = (6, 7)  # curl: name did not resolve / no connection (M1-PD-010)
INGRESS_URLS = {"health": "http://ingress:8080/health", "anon": "http://ingress:8080/list-indexed"}
EDGE_BACKEND_URL = "http://backend:8080/health"


def _ran(p, net, url) -> bool:
    """The probe client itself ran on the expected network against the expected URL: the
    runner exited 0 and the in-container sentinel reported curl's own exit code. A runner or
    client failure is not a network result (M1-PD-010)."""
    return isinstance(p, dict) and p.get("runner_exit") == 0 and p.get("client_ran") is True \
        and isinstance(net, str) and p.get("network") == net and p.get("url") == url \
        and isinstance(p.get("curl_exit"), int) and not isinstance(p.get("curl_exit"), bool)


def closed(p, net=None, url=None) -> bool:
    """An executed probe that found no path at all: curl ran and could not resolve or reach
    the name. Missing, indeterminate or runner-failed observations are not closed."""
    return _ran(p, net, url) and p.get("http_code") == "000" and p.get("curl_exit") in NO_PATH


def _code(p, want: str, net=None, url=None) -> bool:
    return _ran(p, net, url) and p.get("http_code") == want and p.get("curl_exit") == 0


def quiescent(pre) -> bool:
    """M1-PD-009: before a data swap the retained roles were stopped by a successful stop and
    a successful inventory showed none running. A failed command or indeterminate inventory
    is not an empty set."""
    return isinstance(pre, dict) and pre.get("stop_exit") == 0 \
        and pre.get("inventory_exit") == 0 and pre.get("running_app_containers") == []


def _ts(v):
    if not isinstance(v, str) or not v.endswith("Z") or "T" not in v:
        return None
    head, _, frac = v[:-1].partition(".")
    try:
        base = datetime.strptime(head, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    if frac and not frac.isdigit():
        return None
    return base.timestamp() + (int((frac + "000000")[:6]) / 1e6 if frac else 0.0)


def composed_order(obs) -> bool:
    """RG-13: the worker container started only after backend was first healthy in its
    current run (Compose ``depends_on: service_healthy``), read from Docker's own records."""
    roles = obs.get("roles") if isinstance(obs, dict) else None
    if not isinstance(roles, dict):
        return False
    web, wk = roles.get("web"), roles.get("mindmap-worker")
    if not (isinstance(web, dict) and isinstance(wk, dict)):
        return False
    ws, wh = _ts(web.get("started_at")), _ts(web.get("first_healthy_at"))
    ks = _ts(wk.get("started_at"))
    return None not in (ws, wh, ks) and ws <= wh <= ks


def readiness(obs, spec, images, network) -> dict:
    """Application readiness per intended role, recomputed from raw observations."""
    roles = obs.get("roles") if isinstance(obs, dict) else None
    roles = roles if isinstance(roles, dict) else {}
    out = {}
    for role in spec["intended"]:
        want = images.get(spec["intended"][role]) if isinstance(images, dict) else None
        rc = crs.role_checks(role, roles.get(role), want, network)
        keep = READINESS_CHECKS + (WEB_EXTRA if role == "web" else ())
        c = {k: rc[k] for k in keep}
        if spec["marker"] is not None:
            rec = roles.get(role) if isinstance(roles.get(role), dict) else {}
            c["restored_state"] = rec.get("data_marker") == spec["marker"]
        out[role] = c
    if spec["intended"]:
        out["pair"] = {"distinct_roles": crs.distinct_roles(roles)}
    return out


def _failed(checks) -> dict:
    return {r: {k for k, v in c.items() if not v} for r, c in checks.items() if not all(c.values())}


def _probe_closed(e, edge) -> bool:
    return all(closed(e.get(k), edge, INGRESS_URLS[k]) for k in INGRESS_URLS)


def scenario_checks(name, events, images, network, edge=None) -> dict:
    spec = {**SCENARIOS[name], "name": name}
    ev = events if isinstance(events, list) and all(isinstance(e, dict) for e in events) else []
    kinds = [e.get("kind") for e in ev]
    seqs = [e.get("seq") for e in ev]
    c = {"events_present": len(ev) >= 5,
         "seq_strictly_increasing": all(isinstance(s, int) and not isinstance(s, bool) for s in seqs)
         and all(a < b for a, b in zip(seqs, seqs[1:]))}
    first_probe = ev[1] if len(ev) > 1 else {}
    c["ingress_closed_first"] = kinds[:2] == ["ingress_close", "ingress_probe"] \
        and first_probe.get("phase") == "before_action" \
        and _probe_closed(first_probe, edge)
    c["action_after_close"] = kinds[2:3] == ["action_start"] \
        and ev[2].get("action") == spec["action"] and kinds.count("action_start") == 1
    done = [i for i, k in enumerate(kinds) if k == "action_done"]
    obs_i = [i for i, k in enumerate(kinds) if k == "observe"]
    c["observed_after_action"] = len(done) == 1 and len(obs_i) == 1 and 2 < done[0] < obs_i[0]
    d = ev[done[0]] if len(done) == 1 else {}
    if spec["action"] in SWAPPING:
        c["quiescent_before_swap"] = quiescent(d.get("pre_swap"))
    if spec["action"] == "restore":
        c["action_outcome"] = d.get("swapped") is True and d.get("started") is True \
            and d.get("ok") is True and d.get("host_marker") == spec["marker"]
    elif spec["action"] == "restore_recover":  # swap failed, previous data back and started
        c["action_outcome"] = d.get("swapped") is False and d.get("started") is True \
            and d.get("ok") is True and d.get("host_marker") == spec["marker"]
    elif spec["action"] == "data_swap_only":
        c["action_outcome"] = d.get("swapped") is True and d.get("started") is False \
            and d.get("host_marker") == spec["marker"]
    else:
        c["action_outcome"] = d.get("ok") is True
    obs = ev[obs_i[0]] if len(obs_i) == 1 else {}
    ready = readiness(obs, spec, images, network)
    is_ready = bool(spec["intended"]) and all(all(v.values()) for v in ready.values())
    if spec["admit"]:
        c["ready_recomputed"] = is_ready
    elif spec["intended"]:
        c["blocked_for_expected_reason"] = _failed(ready) == EXPECTED_BLOCKED[name]
    else:
        roles = obs.get("roles")
        c["data_only_nothing_running"] = obs.get("running_app_containers") == [] \
            and obs.get("inventory_exit") == 0 and roles == {} and done != [] and ev[done[0]].get("host_marker") == spec["marker"]
    adm = [i for i, k in enumerate(kinds) if k == "admit_request"]
    st = [i for i, k in enumerate(kinds) if k == "ingress_start"]
    pr = [i for i, k in enumerate(kinds) if k == "ingress_probe"]
    if spec["admit"]:
        after = [i for i in pr if st and i > st[0]]
        p = ev[after[0]] if len(after) == 1 else {}
        c["admitted_only_after_ready"] = len(obs_i) == 1 and len(adm) == 1 and len(st) == 1 \
            and obs_i[0] < adm[0] < st[0] and len(after) == 1 and p.get("phase") == "after_admit" \
            and _code(p.get("health"), "200", edge, INGRESS_URLS["health"]) \
            and _code(p.get("anon"), "401", edge, INGRESS_URLS["anon"])
    else:
        last = ev[pr[-1]] if len(pr) >= 2 else {}
        c["never_admitted"] = adm == [] and st == [] and len(pr) == 2 and obs_i != [] \
            and pr[-1] > obs_i[0] and last.get("phase") == "final" and _probe_closed(last, edge)
    if spec["action"] in ACTIVATING:
        c["composed_start_order"] = composed_order(obs)
    end = ev[-1] if ev else {}
    c["completion_label"] = end.get("kind") == "complete" and end.get("label") == spec["label"] \
        and end.get("success") is spec["success"] and kinds.count("complete") == 1
    return c


def expected_ok(expected) -> bool:
    if not isinstance(expected, dict) or set(expected) != set(IDENTITY_KEYS):
        return False
    base = {k: expected[k] for k in crs.IDENTITY_KEYS}
    return crs.expected_ok(base) and crs._img(expected["target_image_id"]) \
        and all(_hex(expected[k], 64) for k in ("target_dockerfile_sha256", "compose_sha256",
                                                 "proxy_sha256", "lifecycle_script_sha256")) \
        and expected["target_image_id"] != expected["wrapper_image_id"]


def identity_mismatches(identity, expected) -> list[str]:
    if not expected_ok(expected):
        return ["expected identity input missing or malformed"]
    identity = identity if isinstance(identity, dict) else {}
    return [k for k in IDENTITY_KEYS if identity.get(k) != expected[k]]


def evaluate(report, expected) -> tuple[str, dict]:
    report = report if isinstance(report, dict) else {}
    nets = report.get("networks") if isinstance(report.get("networks"), dict) else {}
    app, edge = nets.get("app"), nets.get("edge")
    images = {"candidate": expected.get("wrapper_image_id"),
              "target": expected.get("target_image_id")} if expected_ok(expected) else {}
    scen = report.get("scenarios") if isinstance(report.get("scenarios"), dict) else {}
    db = report.get("database") if isinstance(report.get("database"), dict) else {}
    proj = report.get("project")
    checks = {
        "identity_matches_expected": identity_mismatches(report.get("identity"), expected) == [],
        "networks_internal": all(isinstance(n, dict) and n.get("internal") is True
                                 and n.get("driver") == "bridge" for n in (app, edge))
        and isinstance(proj, str) and proj.startswith("rg12-")
        and (app or {}).get("name") == f"{proj}_app" and (edge or {}).get("name") == f"{proj}_edge",
        "edge_cannot_reach_backend": closed(report.get("edge_direct_backend_probe"),
                                            (edge or {}).get("name"), EDGE_BACKEND_URL),
        "database_disposable": db.get("data_on_tmpfs") is True and db.get("published_ports") == []
        and db.get("networks") == [f"{proj}_app"] and db.get("database") == DB
        and db.get("image_id") == (expected or {}).get("postgres_image_id")
        and db.get("migrated_by_candidate_image") is True,
        "scenario_order": list(scen) == list(SCENARIOS),
        "no_jobs_touched": report.get("jobs_rows_at_end") == 0,
        "cleaned_up": report.get("containers_left") == [] and report.get("networks_left") == [],
    }
    per = {}
    for name in SCENARIOS:
        s = scen.get(name) if isinstance(scen.get(name), dict) else {}
        per[name] = scenario_checks(name, s.get("events"), images, app,
                                    edge.get("name") if isinstance(edge, dict) else None)
        checks[f"scenario_{name}"] = all(per[name].values())
    return ("pass" if all(checks.values()) else "fail"), {"report": checks, "scenarios": per}


# ------------------------------------------------------------------ live run (Docker)


class Run:
    def __init__(self, a, ident, workdir: Path, run_id: str):
        self.a, self.ident, self.dir, self.proj = a, ident, workdir, run_id
        self.compose_file = workdir / "compose.json"
        self.compose_file.write_text(compose_text())
        (workdir / "ingress").mkdir()
        (workdir / "ingress" / "proxy.py").write_text(PROXY)
        self.data_root = workdir / "root"
        self.data_root.mkdir()
        self.images = {"candidate": ident["wrapper_tag"], "target": ident["target_tag"]}
        self.env = {**os.environ, "DATA_ROOT": str(self.data_root),
                    "INGRESS_DIR": str(workdir / "ingress"), "PG_IMAGE": a.postgres_ref,
                    "PROXY_IMAGE": a.candidate_ref,
                    "WEB_IMAGE": self.images["candidate"], "WORKER_IMAGE": self.images["candidate"]}
        self.seq = 0
        self.events: list = []
        self.net_app = None
        self.first_healthy = None
        self.ids = {"candidate": ident["wrapper_image_id"], "target": ident["target_image_id"]}

    # -- helpers
    def compose(self, *args, check=True):
        return crs.sh(["docker", "compose", "-p", self.proj, "-f", str(self.compose_file),
                       "--profile", "ingress", *args], check=check, env=self.env)

    def ev(self, kind, **data):
        self.seq += 1
        e = {"seq": self.seq, "t": round(time.monotonic(), 3), "kind": kind, **data}
        self.events.append(e)
        return e

    def cid(self, service):
        out = self.compose("ps", "-q", service, check=False).stdout.split()
        return out[0] if out else None

    def inventory(self) -> dict:
        """Running app services. ``exit`` is non-zero when the inventory itself failed or was
        indeterminate; then ``running`` is None, never an empty list."""
        p = self.compose("ps", "-aq", check=False)
        if p.returncode != 0:
            return {"exit": p.returncode, "running": None}
        names = []
        for c in p.stdout.split():
            q = crs.sh(["docker", "inspect", c], check=False)
            try:
                info = json.loads(q.stdout)[0]
            except (ValueError, IndexError):
                return {"exit": q.returncode or 1, "running": None}
            svc = info.get("Config", {}).get("Labels", {}).get("com.docker.compose.service")
            st = info.get("State", {})
            if svc in SERVICE.values() and (st.get("Running") or st.get("Restarting")
                                            or st.get("Paused")):
                names.append(svc)
        return {"exit": 0, "running": sorted(names)}

    def running_app(self):
        return self.inventory()["running"]

    PROBE = 'curl -s -o /dev/null -m 5 -w "%{http_code}" "$1"; echo " rc=$?"'

    def curl(self, net, url):
        p = crs.sh(["docker", "run", "--rm", "--network", net, "--entrypoint", "sh",
                    self.a.candidate_ref, "-c", self.PROBE, "probe", url], check=False)
        out = p.stdout.strip()
        code, _, rc = out.rpartition(" rc=")
        ran = p.returncode == 0 and rc.isdigit() and len(code) == 3 and code.isdigit()
        return {"network": net, "url": url, "runner_exit": p.returncode, "client_ran": ran,
                "http_code": code if ran else None, "curl_exit": int(rc) if ran else None}

    def ingress_probe(self, phase):
        net = f"{self.proj}_edge"
        return self.ev("ingress_probe", phase=phase,
                       **{k: self.curl(net, u) for k, u in INGRESS_URLS.items()})

    def wait_web(self, seconds=180):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if crs.http_probe(f"{self.proj}_app", self.a.candidate_ref,
                              "http://backend:8080/health") == 200:
                return True
            time.sleep(2)
        return False

    def make_data(self, where: Path, marker: str):
        for d in ("index", "memory", "input_docs"):
            (where / "data" / d).mkdir(parents=True, exist_ok=True)
        (where / "data" / "memory" / "m1_restore_marker.txt").write_text(marker + "\n")
        for d in ("index", "memory", "input_docs"):
            os.chmod(where / "data" / d, 0o777)

    def host_marker(self):
        try:
            return (self.data_root / "data" / "memory" / "m1_restore_marker.txt").read_text().strip()
        except OSError:
            return None

    # -- observation
    def observe_role(self, role, pg, before):
        cid = self.cid(SERVICE[role])
        if not cid:
            return None
        info = crs.inspect(cid)
        if not info.get("State", {}).get("Running"):
            return None
        rec = {"container": crs.container_view(info), "started_at": info["State"].get("StartedAt")}
        pid = info["State"]["Pid"]
        rec["process"] = crs.proc_view(pid, cid, crs.CONTAINER_PYTHON)
        rec["egress"] = crs.egress_probe(pid)
        try:
            rec["data_marker"] = Path(f"/proc/{pid}/root/{MARKER_PATH}").read_text().strip()
        except OSError:
            rec["data_marker"] = None
        if role == "web":
            net = f"{self.proj}_app"
            rec["health_status"] = crs.wait_http(net, self.a.candidate_ref, "http://backend:8080/health")
            rec["ready_status"] = crs.http_probe(net, self.a.candidate_ref, "http://backend:8080/ready")
            rec["unauthenticated_list_indexed"] = crs.http_probe(net, self.a.candidate_ref,
                                                                 "http://backend:8080/list-indexed")
        else:
            deadline, first = time.time() + 60, {}
            while time.time() < deadline and not first:
                first = {k: v for k, v in crs.beats(pg).items() if k not in before}
                if not first:
                    time.sleep(0.5)
            time.sleep(3.5)
            rec["heartbeat_first"] = first
            rec["heartbeat_second"] = {k: v for k, v in crs.beats(pg).items() if k not in before}
        return rec

    # -- one re-entry
    def scenario(self, name, pg):
        spec = {**SCENARIOS[name], "name": name}
        self.events = []
        self.compose("rm", "-sf", "ingress", check=False)
        self.ev("ingress_close")
        self.ingress_probe("before_action")
        before = crs.beats(pg)
        self.ev("action_start", action=spec["action"])
        detail = self.act(spec)
        self.ev("action_done", **detail)
        roles = {}
        if spec["run"]:
            self.wait_web()
            for role in spec["run"]:
                rec = self.observe_role(role, pg, before)
                if rec is not None:
                    roles[role] = rec
            if "web" in roles:
                roles["web"]["first_healthy_at"] = self.first_healthy
        inv = self.inventory()
        self.ev("observe", roles=roles, running_app_containers=inv["running"],
                inventory_exit=inv["exit"])
        ready = readiness({"roles": roles}, spec, self.ids, self.net_app)
        is_ready = bool(spec["intended"]) and all(all(v.values()) for v in ready.values())
        if is_ready:
            self.ev("admit_request")
            self.compose("up", "-d", "--no-deps", "ingress")
            self.ev("ingress_start")
            deadline = time.time() + 60
            while time.time() < deadline:
                p = self.curl(f"{self.proj}_edge", "http://ingress:8080/health")
                if p["http_code"] == "200":
                    break
                time.sleep(1)
            self.ingress_probe("after_admit")
            # the label follows what happened, not the scenario's name
            label = {"activate": "activated", "rollback": "rolled_back",
                     "restore": "restored_active",
                     "restore_recover": "restore_failed_previous_data_restored"
                     }.get(spec["action"], "admitted")
            success = bool(detail.get("ok")) and spec["action"] in ("activate", "rollback") \
                or (spec["action"] == "restore" and detail.get("swapped") is True
                    and bool(detail.get("ok")))
        else:
            self.ingress_probe("final")
            label = "data_only_not_activated" if spec["action"] == "data_swap_only" \
                and detail.get("swapped") is True else "blocked"
            success = False
        self.ev("complete", label=label, success=success)
        return {"events": self.events}

    def note_first_healthy(self):
        """Read backend's health log straight after ``compose up`` returns, before the
        five-entry log rotates: the first successful check since this container started."""
        self.first_healthy = None
        cid = self.cid("backend")
        if not cid:
            return
        st = crs.inspect(cid).get("State", {})
        started = _ts(st.get("StartedAt"))
        ok = sorted((e["End"] for e in (st.get("Health") or {}).get("Log") or []
                     if e.get("ExitCode") == 0 and started is not None
                     and _ts(e.get("Start")) is not None and _ts(e["Start"]) >= started),
                    key=_ts)
        self.first_healthy = ok[0] if ok else None

    def act(self, spec) -> dict:
        d = self._act(spec)
        self.note_first_healthy()
        return d

    def _act(self, spec) -> dict:
        a = spec["action"]
        if a in ("activate", "rollback", "start_unexpected_web"):
            self.env["WEB_IMAGE"] = self.images[spec["run"]["web"]]
            self.env["WORKER_IMAGE"] = self.images[spec["run"]["mindmap-worker"]]
            p = self.compose("up", "-d", "backend", "mindmap-worker", check=False)
            return {"ok": p.returncode == 0, "compose_tail": (p.stdout + p.stderr)[-300:]}
        if a == "start_web_only":
            self.compose("rm", "-sf", "mindmap-worker", check=False)
            self.env["WEB_IMAGE"] = self.images[spec["run"]["web"]]
            p = self.compose("up", "-d", "--no-deps", "backend", check=False)
            return {"ok": p.returncode == 0}
        stamp = secrets.token_hex(3)
        cur = self.data_root / "data"
        aside = self.data_root / f"data.before-restore-{stamp}"
        stage = self.dir / f"stage-{stamp}"
        if a in ("restore", "data_swap_only"):
            self.make_data(stage, spec["marker"])
        else:
            stage.mkdir()  # the archive extracted nothing: the swap below fails
        stop = self.compose("stop", "backend", "mindmap-worker", check=False)
        inv = self.inventory()
        pre = {"stop_exit": stop.returncode, "inventory_exit": inv["exit"],
               "running_app_containers": inv["running"]}
        if not quiescent(pre):  # M1-PD-009: never swap data under a role that may be running
            return {"pre_swap": pre, "swapped": False, "started": False, "ok": False,
                    "aborted": "roles_not_quiescent", "host_marker": self.host_marker()}
        cur.rename(aside)
        try:
            (stage / "data").rename(cur)
            swapped = True
        except OSError:
            swapped = False
            aside.rename(cur)  # put the previous data back (restore.sh activation_failed)
        detail = {"pre_swap": pre, "swapped": swapped, "host_marker": self.host_marker()}
        if a == "data_swap_only":
            return {**detail, "ok": swapped, "started": False}
        p = self.compose("up", "-d", "backend", "mindmap-worker", check=False)
        return {**detail, "ok": p.returncode == 0 and (swapped or a == "restore_recover"),
                "started": True}


def build_target(wrapper_tag, ctx: Path) -> dict:
    ctx.mkdir()
    (ctx / "Dockerfile.rg12-target").write_text(TARGET_DOCKERFILE)
    tag = "rg12-target:" + wrapper_tag.split(":", 1)[1]
    crs.sh(["docker", "build", "-q", "--provenance=false", "--sbom=false", "--network", "none",
            "--build-arg", "SOURCE_DATE_EPOCH=0", "--build-arg", f"BASE={wrapper_tag}",
            "-f", str(ctx / "Dockerfile.rg12-target"),
            "--output", f"type=image,name={tag},rewrite-timestamp=true", str(ctx)],
           env={**os.environ, "SOURCE_DATE_EPOCH": "0"})
    return {"target_tag": tag, "target_dockerfile_sha256": crs.sha256_file(ctx / "Dockerfile.rg12-target"),
            "target_image_id": crs.docker("image", "inspect", tag, "--format", "{{.Id}}")}


def identity(a, workdir: Path, expected_app_commit) -> dict:
    cand_id = crs.docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    ident = {"app_commit": expected_app_commit,
             "app_tree": crs.git(a.repo, "rev-parse", f"{expected_app_commit}^{{tree}}"),
             "candidate_image_id": cand_id,
             "postgres_image_id": crs.docker("image", "inspect", a.postgres_ref, "--format", "{{.Id}}"),
             "rehearsal_script_sha256": crs.sha256_file(crs.__file__),
             "check_script_sha256": crs.sha256_file(act.__file__),
             "lifecycle_script_sha256": crs.sha256_file(__file__),
             "compose_sha256": _sha(compose_text()), "proxy_sha256": _sha(PROXY)}
    ident.update(crs.build_wrapper(a.repo, a.wrapper_ref, workdir / "wrapctx",
                                   {"ref": a.candidate_ref, "id": cand_id}))
    ident.update(build_target(ident["wrapper_tag"], workdir / "targetctx"))
    return ident


def live(a, expected) -> dict:
    if os.geteuid() != 0:
        raise SystemExit("needs the Docker daemon: run as root")
    workdir = Path(a.workdir)
    workdir.mkdir(parents=False)
    report = {"record": "M1 RG-12/RG-13 lifecycle rehearsal (test evidence only)",
              "label": "LOCALLY ADJUSTED CANDIDATE BUILD on a disposable Compose project - not the "
                       "release artifact, not release approval, not a rollback qualification",
              "not_claimed": ["deploy.sh/rollback.sh/restore.sh behaviour", "production compose",
                              "release artifact", "rollback compatibility", "production state",
                              "public ingress", "RTO/RPO"]}
    ident = identity(a, workdir, expected["app_commit"])
    report["identity"] = ident
    bad = identity_mismatches(ident, expected)
    if bad:
        report["result"], report["checks"] = "fail", {"identity_matches_expected": False,
                                                       "mismatched": bad}
        return report
    run_id = "rg12-" + secrets.token_hex(4)
    r = Run(a, ident, workdir, run_id)
    report["project"] = run_id
    r.make_data(r.data_root, "m1-marker-A")
    try:
        up = r.compose("up", "-d", "--wait", "db", check=False)
        nets = {}
        r.compose("create", "--no-recreate", "ingress", check=False)  # creates the edge network
        r.compose("rm", "-sf", "ingress", check=False)
        for k in ("app", "edge"):
            n = json.loads(crs.docker("network", "inspect", f"{run_id}_{k}"))[0]
            nets[k] = {"name": n["Name"], "internal": n["Internal"], "driver": n["Driver"]}
        report["networks"] = nets
        r.net_app = nets["app"]
        pg = r.cid("db")
        pinfo = crs.inspect(pg)
        mig = crs.sh(["docker", "run", "--rm", "--network", f"{run_id}_app", "-e", "SKIP_DOTENV=1",
                      "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{DB}",
                      "--entrypoint", "python", a.candidate_ref, "-m", "alembic", "upgrade", "head"],
                     check=False)
        pv = crs.container_view(pinfo)
        report["database"] = {"image_id": pinfo["Image"], "networks": pv["networks"],
                              "published_ports": pv["published_ports"],
                              "data_on_tmpfs": "/var/lib/postgresql/data" in
                              (pinfo.get("HostConfig", {}).get("Tmpfs") or {}),
                              "database": DB, "migrated_by_candidate_image": mig.returncode == 0,
                              "db_up_ok": up.returncode == 0,
                              "migration_log_tail": (mig.stdout + mig.stderr)[-300:]}
        if mig.returncode != 0:
            raise RuntimeError("migration failed")
        report["scenarios"] = {}
        for name in SCENARIOS:
            report["scenarios"][name] = r.scenario(name, pg)
            if name == "activation":
                report["edge_direct_backend_probe"] = r.curl(f"{run_id}_edge", EDGE_BACKEND_URL)
        report["jobs_rows_at_end"] = int(crs.psql(pg, "SELECT count(*) FROM guided_mindmap_jobs"))
    finally:
        r.compose("down", "-v", "--remove-orphans", "-t", "20", check=False)
        report["containers_left"] = [c for c in crs.docker(
            "ps", "-aq", "--filter", f"label=com.docker.compose.project={run_id}",
            check=False).split() if c]
        report["networks_left"] = [n for n in crs.docker(
            "network", "ls", "-q", "--filter", f"name={run_id}_", check=False).split() if n]
        shutil.rmtree(r.data_root, ignore_errors=True)
    report["result"], report["checks"] = evaluate(report, expected)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--expected")
    ap.add_argument("--verify")
    ap.add_argument("--identity-only", action="store_true")
    ap.add_argument("--app-commit")
    for k in ("--repo", "--wrapper-ref", "--workdir", "--out", "--candidate-ref", "--postgres-ref"):
        ap.add_argument(k)
    a = ap.parse_args()
    if a.identity_only:
        Path(a.workdir).mkdir(parents=False)
        ident = {k: v for k, v in identity(a, Path(a.workdir), a.app_commit).items()
                 if k in IDENTITY_KEYS}
        Path(a.out).write_text(json.dumps(ident, indent=2, sort_keys=True) + "\n")
        print(json.dumps(ident, indent=1))
        return
    expected = json.loads(Path(a.expected).read_text())
    if a.verify:
        report = json.loads(Path(a.verify).read_text())
    else:
        for k in ("repo", "wrapper_ref", "workdir", "out", "candidate_ref", "postgres_ref"):
            if not getattr(a, k):
                raise SystemExit(f"--{k.replace('_', '-')} is required for a live run")
        report = live(a, expected)
        Path(a.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    result, checks = evaluate(report, expected)
    print(json.dumps({"result": result, "checks": checks}, indent=1, default=sorted))
    if result != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
