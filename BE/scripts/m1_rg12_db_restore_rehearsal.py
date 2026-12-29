#!/usr/bin/env python3
"""M1 RG-12: a freshly restored database read through the authorized application reader.

Asked on #330 (7729295438) after the lifecycle receipt (``m1_rg12_lifecycle_rehearsal.py``),
which showed Compose start, ingress and mount visibility but read its restored marker through
the process root and shared one throwaway database across re-entries. Test-only lane on a
LOCALLY ADJUSTED candidate build of f82f3c6c (docs/release/m1/packaging): not the release
artifact, not release approval, not a rollback qualification and no RTO/RPO claim. It does not
run or change ``deploy.sh``, ``rollback.sh``, ``restore.sh``, ``docker-compose.prod.yml`` or any
production configuration, and it reads no production data.

Capture (the A-before/B-after cutoff of ``tests/test_m1_restore_rehearsal.py``, on the app's
own schema and code): the candidate migrates a disposable source database; the app's own
``users_store.create_user`` and ``documents.repository.create`` seed one synthetic user and
document A; a holder session exports a REPEATABLE READ snapshot; document B is created after
it; ``pg_dump --snapshot`` captures A without B. Three more archives serve the controls: one
taken before A (``pre_a``), one taken after B with no snapshot (``after_b``) and a truncated
copy of the snapshot archive (``corrupt``).

Each re-entry closes ingress, stops both roles, creates a FRESH target database, restores one
archive into it with ``pg_restore --single-transaction --exit-on-error`` and records the
target's identity (name and ``pg_database`` oid). Then, before any admission, it binds that
identity to the running roles and reads through the application:

1. both roles' ``DATABASE_URL`` and ``JOBS_DATABASE_URL`` (host ``/proc`` environ) name the
   target, and every PostgreSQL session from each role's address is on the target's oid;
2. the worker heartbeat advances in the target database;
3. a normal authenticated ``GET /api/documents`` (Bearer token for the synthetic user, minted
   with the app's own ``make_token``) on the internal network returns 200, lists A and does not
   list B; the same read without a token is 401.

Only a re-entry that passes all of that is admitted (ingress started), and only a successful
restore writes a line to the success ledger. Outcomes: ``restore_db_activation`` (admitted,
ledger line), ``restore_db_recovery`` (the corrupt archive fails to restore; the roles go back
to the previous target, which is checked the same way and admitted; labelled a failed restore,
no ledger line), ``data_only_db_restore`` (restored, nothing started, never admitted, no ledger
line). Non-admission controls, each blocked for its own reason with no ledger line:
``neg_wrong_target`` (roles bound to a decoy restored from the same archive),
``neg_missing_a`` (``pre_a``), ``neg_unexpected_b`` (``after_b``) and ``neg_failed_read``
(the documents table is renamed after restore, so the read fails).

    python m1_rg12_db_restore_rehearsal.py --identity-only ... --out IDENTITY.json   # no start
    python m1_rg12_db_restore_rehearsal.py --repo CLONE --wrapper-ref REF --workdir NEW_DIR \
        --candidate-ref REF --postgres-ref REF --expected EXPECTED.json --out REPORT.json
    python m1_rg12_db_restore_rehearsal.py --verify REPORT.json --expected EXPECTED.json
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m1_rg01_activation_check as act  # noqa: E402
import m1_rg01_container_rehearsal as crs  # noqa: E402
import m1_rg12_lifecycle_rehearsal as lc  # noqa: E402  (compose, ingress, probes, order)

ROLES = act.ROLES
SERVICE = lc.SERVICE
MAINT_DB = crs.DB
SOURCE_DB = "m1_rg12db_source_test"
DOC_A = "00000000-0000-4000-8000-00000000000a"
DOC_B = "00000000-0000-4000-8000-00000000000b"
TITLE_A = "m1-marker-A-before-capture.txt"
TITLE_B = "m1-marker-B-after-capture.txt"
USER_EMAIL = "m1-rg12db-synthetic@example.invalid"
DUMPS = ("pre_a", "snapshot", "after_b", "corrupt")
DUMP_CONTENT = {"pre_a": {"a": 0, "b": 0}, "snapshot": {"a": 1, "b": 0},
                "after_b": {"a": 1, "b": 1}}
APP_DB_URL = "postgresql://postgres@db:5432/${APP_DB}"
READINESS_CHECKS = lc.READINESS_CHECKS
BIND_CHECKS = ("env_names_target", "sessions_on_target")
ENDPOINT_CHECKS = ("endpoint_bound",)
READ_CHECKS = ("authenticated_read_ok", "a_present", "b_absent", "anonymous_read_denied")

SEED = """\
# Test-only: seeds the disposable source database through the app's own code.
import json, secrets, sys
op = sys.argv[1]
if op == "user":
    from app.domains.auth import users_store
    u = users_store.create_user(sys.argv[2], secrets.token_hex(16), display_name="M1 synthetic")
    print(json.dumps({"user_id": u["user_id"], "token_version": u["token_version"]}))
elif op == "doc":
    from app.domains.documents import repository
    repository.create(document_id=sys.argv[2], filename=sys.argv[3], file_type="txt",
                      file_path="synthetic/m1-rg12db/" + sys.argv[3], user_id=sys.argv[4])
    print(json.dumps({"document_id": sys.argv[2]}))
elif op == "token":
    from app.domains.auth.tokens import make_token
    print(make_token({"user_id": sys.argv[2], "token_version": int(sys.argv[3])}))
"""

SCENARIOS = {
    # name: archive restored into a fresh target, which database the roles are started on
    #       (target, the previous admitted target, a decoy, or none), admit, label, success
    "restore_db_activation": dict(dump="snapshot", bind="target", restore_ok=True, admit=True,
                                  label="restored_db_active", success=True),
    "restore_db_recovery": dict(dump="corrupt", bind="previous", restore_ok=False, admit=True,
                                label="restore_failed_previous_db_restored", success=False),
    "data_only_db_restore": dict(dump="snapshot", bind=None, restore_ok=True, admit=False,
                                 label="data_only_not_activated", success=False),
    "neg_wrong_target": dict(dump="snapshot", bind="decoy", restore_ok=True, admit=False,
                             label="blocked", success=False),
    "neg_missing_a": dict(dump="pre_a", bind="target", restore_ok=True, admit=False,
                          label="blocked", success=False),
    "neg_unexpected_b": dict(dump="after_b", bind="target", restore_ok=True, admit=False,
                             label="blocked", success=False),
    "neg_failed_read": dict(dump="snapshot", bind="target", restore_ok=True, admit=False,
                            label="blocked", success=False, break_read=True),
}
EXPECTED_BLOCKED = {
    "neg_wrong_target": {"web": set(BIND_CHECKS),
                         "mindmap-worker": set(BIND_CHECKS) | {"live"}},
    "neg_missing_a": {"read": {"a_present"}},
    "neg_unexpected_b": {"read": {"b_absent"}},
    "neg_failed_read": {"read": {"authenticated_read_ok", "a_present", "b_absent"}},
}
IDENTITY_KEYS = crs.IDENTITY_KEYS + ("compose_sha256", "proxy_sha256", "seed_sha256",
                                     "lifecycle_script_sha256", "db_restore_script_sha256")


def compose_doc() -> dict:
    doc = copy.deepcopy(lc.compose_doc())
    for svc, role in (("backend", "web"), ("mindmap-worker", "mindmap-worker")):
        env = dict(doc["services"][svc]["environment"])
        env["DATABASE_URL"] = env["JOBS_DATABASE_URL"] = APP_DB_URL
        doc["services"][svc]["environment"] = dict(sorted(env.items()))
    return doc


def compose_text() -> str:
    return json.dumps(compose_doc(), indent=2, sort_keys=True) + "\n"


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ------------------------------------------------------------------ pure verdict


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def target_ok(t) -> bool:
    return isinstance(t, dict) and set(t) == {"name", "oid"} and isinstance(t["name"], str) \
        and t["name"].startswith("m1_rg12db_t") and t["name"].endswith("_test") \
        and _int(t["oid"]) and t["oid"] > 0


def _dbname(url):
    if not isinstance(url, str):
        return None
    u = urlsplit(url)
    return (u.scheme, u.hostname, u.port, u.path.lstrip("/")) \
        if u.scheme in ("postgresql", "postgresql+psycopg") else None


def env_names_target(rec, target) -> bool:
    env = rec.get("db_env") if isinstance(rec, dict) else None
    if not (isinstance(env, dict) and set(env) == {"DATABASE_URL", "JOBS_DATABASE_URL"}
            and target_ok(target)):
        return False
    return all(_dbname(env[k]) is not None and _dbname(env[k])[1:] == ("db", 5432, target["name"])
               for k in env)


def _ipv4(v) -> bool:
    parts = v.split(".") if isinstance(v, str) else []
    return len(parts) == 4 and all(x.isdigit() and 0 <= int(x) <= 255 for x in parts)


def endpoint_bound(rec, app_network, network) -> bool:
    """M1-PD-011: the address that attributes database sessions to this role is the role's own
    endpoint on the project's app network. The role's inspect record names its container, the
    network (by name and id) and the endpoint; an independent inspect of that network, taken
    with the sessions, lists exactly one endpoint with that address, and it is the same
    container and endpoint. Missing or partial observations fail."""
    rec = rec if isinstance(rec, dict) else {}
    e = rec.get("endpoint") if isinstance(rec.get("endpoint"), dict) else {}
    c = rec.get("container") if isinstance(rec.get("container"), dict) else {}
    n = app_network if isinstance(app_network, dict) else {}
    net = network if isinstance(network, dict) else {}
    cid, ip = c.get("id"), e.get("ip")
    if not (crs._hex(cid, 64) and _ipv4(ip) and crs._hex(e.get("endpoint_id"), 64)
            and crs._hex(net.get("id"), 64) and isinstance(net.get("name"), str)
            and e.get("container_id") == cid
            and e.get("network") == net["name"] and e.get("network_id") == net["id"]
            and n.get("name") == net["name"] and n.get("id") == net["id"]
            and isinstance(n.get("containers"), list)
            and all(isinstance(x, dict) for x in n["containers"])):
        return False
    holders = [x for x in n["containers"] if x.get("ip") == ip]
    return len(holders) == 1 and holders[0].get("container_id") == cid \
        and holders[0].get("endpoint_id") == e["endpoint_id"]


def distinct_endpoints(roles) -> bool:
    """M1-PD-011: the two roles have different containers, endpoints and addresses."""
    es = [(r.get("endpoint") if isinstance(r, dict) else None) for r in
          (roles.get(x) for x in ROLES)] if isinstance(roles, dict) else []
    if len(es) != len(ROLES) or not all(isinstance(e, dict) for e in es):
        return False
    return all(len({e.get(k) for e in es}) == len(ROLES) and all(e.get(k) for e in es)
               for k in ("ip", "endpoint_id", "container_id"))


def _role_ip(rec):
    e = rec.get("endpoint") if isinstance(rec, dict) and isinstance(rec.get("endpoint"), dict) \
        else {}
    return e.get("ip")


def sessions_on_target(rec, sessions, target) -> bool:
    """Every PostgreSQL session from this role's address is on the target database (by oid),
    and there is at least one. The address is only trusted once endpoint_bound holds."""
    ip = _role_ip(rec)
    if not (isinstance(ip, str) and ip and isinstance(sessions, list) and target_ok(target)):
        return False
    mine = [s for s in sessions if isinstance(s, dict) and s.get("client_addr") == ip]
    return len(mine) >= 1 and all(s.get("datid") == target["oid"]
                                  and s.get("datname") == target["name"] for s in mine)


def read_checks(obs) -> dict:
    r = obs.get("read") if isinstance(obs.get("read"), dict) else {}
    ids = r.get("document_ids")
    ok = r.get("http_code") == 200 and r.get("curl_exit") == 0 and isinstance(ids, list) \
        and all(isinstance(i, str) for i in ids)
    anon = obs.get("anon_read") if isinstance(obs.get("anon_read"), dict) else {}
    return {"authenticated_read_ok": ok, "a_present": ok and DOC_A in ids,
            "b_absent": ok and DOC_B not in ids,
            "anonymous_read_denied": anon.get("http_code") == 401 and anon.get("curl_exit") == 0}


def readiness(obs, target, image, network) -> dict:
    """Application readiness bound to one restored target, from raw observations."""
    obs = obs if isinstance(obs, dict) else {}
    roles = obs.get("roles") if isinstance(obs.get("roles"), dict) else {}
    sessions = obs.get("sessions")
    out = {}
    for role in ROLES:
        rec = roles.get(role)
        rc = crs.role_checks(role, rec, image, network)
        c = {k: rc[k] for k in READINESS_CHECKS + (lc.WEB_EXTRA if role == "web" else ())}
        c["env_names_target"] = env_names_target(rec, target)
        c["endpoint_bound"] = endpoint_bound(rec, obs.get("app_network"), network)
        c["sessions_on_target"] = c["endpoint_bound"] and sessions_on_target(rec, sessions,
                                                                             target)
        out[role] = c
    out["pair"] = {"distinct_roles": crs.distinct_roles(roles),
                   "distinct_endpoints": distinct_endpoints(roles)}
    out["read"] = read_checks(obs)
    return out


def _failed(checks) -> dict:
    return {r: {k for k, v in c.items() if not v} for r, c in checks.items() if not all(c.values())}


def _restore_event(ev):
    rs = [e for e in ev if e.get("kind") == "db_restore"]
    return rs[0] if len(rs) == 1 else {}


def bound_target(name, scen) -> dict | None:
    """Which database a re-entry's roles must be bound to, from the recorded restores."""
    spec = SCENARIOS[name]
    if spec["bind"] == "target":
        return _restore_event(_events(scen.get(name))).get("target")
    if spec["bind"] == "previous":
        return _restore_event(_events(scen.get("restore_db_activation"))).get("target")
    return None


def _events(s):
    ev = s.get("events") if isinstance(s, dict) else None
    return ev if isinstance(ev, list) and all(isinstance(e, dict) for e in ev) else []


def scenario_checks(name, scen, capture, image, network, edge=None) -> dict:
    spec = SCENARIOS[name]
    ev = _events(scen.get(name) if isinstance(scen, dict) else None)
    scen = scen if isinstance(scen, dict) else {}
    capture = capture if isinstance(capture, dict) else {}
    kinds = [e.get("kind") for e in ev]
    seqs = [e.get("seq") for e in ev]
    c = {"events_present": len(ev) >= 6,
         "seq_strictly_increasing": all(_int(s) for s in seqs)
         and all(a < b for a, b in zip(seqs, seqs[1:]))}
    first = ev[1] if len(ev) > 1 else {}
    c["ingress_closed_first"] = kinds[:2] == ["ingress_close", "ingress_probe"] \
        and first.get("phase") == "before_action" \
        and lc._probe_closed(first, edge)
    c["roles_stopped_before_restore"] = kinds[2:4] == ["action_start", "roles_stopped"] \
        and ev[2].get("action") == "db_restore" and lc.quiescent(ev[3])
    r = _restore_event(ev)
    ri = kinds.index("db_restore") if "db_restore" in kinds else -1
    dump = capture.get(r.get("dump")) if isinstance(capture.get(r.get("dump")), dict) else {}
    c["restore_recorded"] = ri == 4 and r.get("dump") == spec["dump"] \
        and target_ok(r.get("target")) and crs._hex(r.get("dump_sha256"), 64) \
        and r.get("dump_sha256") == dump.get("sha256") and r.get("fresh_target") is True
    if spec["restore_ok"]:
        c["restore_outcome"] = r.get("restore_exit") == 0 \
            and r.get("content") == DUMP_CONTENT.get(spec["dump"]) \
            and r.get("read_broken") is bool(spec.get("break_read"))
    else:
        c["restore_outcome"] = _int(r.get("restore_exit")) and r.get("restore_exit") != 0 \
            and r.get("public_tables") == 0 and r.get("content") is None
    if spec["bind"] == "decoy":
        d = r.get("decoy")
        c["decoy_distinct"] = target_ok(d) and target_ok(r.get("target")) \
            and d["name"] != r["target"]["name"] and d["oid"] != r["target"]["oid"] \
            and r.get("decoy_content") == DUMP_CONTENT["snapshot"]
    done = [i for i, k in enumerate(kinds) if k == "action_done"]
    obs_i = [i for i, k in enumerate(kinds) if k == "observe"]
    c["observed_after_action"] = len(done) == 1 and len(obs_i) == 1 and ri < done[0] < obs_i[0]
    d = ev[done[0]] if len(done) == 1 else {}
    obs = ev[obs_i[0]] if len(obs_i) == 1 else {}
    want = bound_target(name, scen) if spec["bind"] in ("target", "previous") else \
        (r.get("target") if spec["bind"] == "decoy" else None)
    if spec["bind"] is None:
        c["action_outcome"] = d.get("started") is False and d.get("app_db") is None
        c["data_only_nothing_running"] = obs.get("running_app_containers") == [] \
            and obs.get("inventory_exit") == 0 and obs.get("roles") == {}
    else:
        started_on = r.get("decoy") if spec["bind"] == "decoy" else want
        c["action_outcome"] = d.get("started") is True and d.get("ok") is True \
            and target_ok(started_on) and d.get("app_db") == started_on["name"]
        ready = readiness(obs, want, image, network)
        if spec["admit"]:
            c["ready_recomputed"] = all(all(v.values()) for v in ready.values())
        else:
            c["blocked_for_expected_reason"] = _failed(ready) == EXPECTED_BLOCKED[name]
        c["composed_start_order"] = lc.composed_order(obs)
    adm = [i for i, k in enumerate(kinds) if k == "admit_request"]
    st = [i for i, k in enumerate(kinds) if k == "ingress_start"]
    pr = [i for i, k in enumerate(kinds) if k == "ingress_probe"]
    if spec["admit"]:
        after = [i for i in pr if st and i > st[0]]
        p = ev[after[0]] if len(after) == 1 else {}
        c["admitted_only_after_ready"] = len(obs_i) == 1 and len(adm) == 1 and len(st) == 1 \
            and obs_i[0] < adm[0] < st[0] and len(after) == 1 \
            and p.get("phase") == "after_admit" \
            and lc._code(p.get("health"), "200", edge, lc.INGRESS_URLS["health"]) \
            and lc._code(p.get("anon"), "401", edge, lc.INGRESS_URLS["anon"])
    else:
        last = ev[pr[-1]] if len(pr) >= 2 else {}
        c["never_admitted"] = adm == [] and st == [] and len(pr) == 2 and obs_i != [] \
            and pr[-1] > obs_i[0] and last.get("phase") == "final" \
            and lc._probe_closed(last, edge)
    end = ev[-1] if ev else {}
    c["completion_label"] = end.get("kind") == "complete" and end.get("label") == spec["label"] \
        and end.get("success") is spec["success"] \
        and end.get("ledger_written") is spec["success"] and kinds.count("complete") == 1
    return c


def capture_checks(capture, seed) -> dict:
    capture = capture if isinstance(capture, dict) else {}
    seed = seed if isinstance(seed, dict) else {}
    shas = [capture.get(k, {}).get("sha256") if isinstance(capture.get(k), dict) else None
            for k in DUMPS]
    snap = capture.get("snapshot") if isinstance(capture.get("snapshot"), dict) else {}
    src = capture.get("source_at_end") if isinstance(capture.get("source_at_end"), dict) else {}
    uid = seed.get("user_id")
    return {
        "archives_distinct": all(crs._hex(s, 64) for s in shas) and len(set(shas)) == len(DUMPS),
        "snapshot_cutoff": isinstance(snap.get("snapshot_id"), str) and bool(snap["snapshot_id"])
        and snap.get("a_at_snapshot") == 1 and snap.get("b_at_snapshot") == 0
        and snap.get("b_committed_after_snapshot") is True and snap.get("dump_exit") == 0,
        "after_b_has_no_snapshot": isinstance(capture.get("after_b"), dict)
        and capture["after_b"].get("snapshot_id") is None
        and capture["after_b"].get("dump_exit") == 0,
        "pre_a_before_a": isinstance(capture.get("pre_a"), dict)
        and capture["pre_a"].get("dump_exit") == 0 and capture["pre_a"].get("a_at_dump") == 0,
        "corrupt_is_truncated_snapshot": isinstance(capture.get("corrupt"), dict)
        and capture["corrupt"].get("derived_from") == "snapshot"
        and _int(capture["corrupt"].get("bytes")) and _int(snap.get("bytes"))
        and 0 < capture["corrupt"]["bytes"] < snap["bytes"],
        "source_keeps_a_and_b": src == {"a": 1, "b": 1},
        "seeded_by_app_code": isinstance(uid, str) and len(uid) == 36
        and seed.get("documents") == [DOC_A, DOC_B] and seed.get("by_candidate_image") is True
        and seed.get("token_minted") is True and "token" not in seed,
    }


def expected_ok(expected) -> bool:
    if not isinstance(expected, dict) or set(expected) != set(IDENTITY_KEYS):
        return False
    base = {k: expected[k] for k in crs.IDENTITY_KEYS}
    return crs.expected_ok(base) and all(
        crs._hex(expected[k], 64) for k in ("compose_sha256", "proxy_sha256", "seed_sha256",
                                            "lifecycle_script_sha256", "db_restore_script_sha256"))


def identity_mismatches(identity, expected) -> list[str]:
    if not expected_ok(expected):
        return ["expected identity input missing or malformed"]
    identity = identity if isinstance(identity, dict) else {}
    return [k for k in IDENTITY_KEYS if identity.get(k) != expected[k]]


def evaluate(report, expected) -> tuple[str, dict]:
    report = report if isinstance(report, dict) else {}
    expected = expected if isinstance(expected, dict) else {}
    nets = report.get("networks") if isinstance(report.get("networks"), dict) else {}
    app, edge = nets.get("app"), nets.get("edge")
    image = expected.get("wrapper_image_id") if expected_ok(expected) else None
    scen = report.get("scenarios") if isinstance(report.get("scenarios"), dict) else {}
    db = report.get("database") if isinstance(report.get("database"), dict) else {}
    proj = report.get("project")
    capture = report.get("capture")
    names = []
    for n in SCENARIOS:
        r = _restore_event(_events(scen.get(n)))
        names += [t.get("name") for t in (r.get("target"), r.get("decoy")) if isinstance(t, dict)]
    first = _restore_event(_events(scen.get("restore_db_activation")))
    ledger = report.get("ledger")
    checks = {
        "identity_matches_expected": identity_mismatches(report.get("identity"), expected) == [],
        "networks_internal": all(isinstance(n, dict) and n.get("internal") is True
                                 and n.get("driver") == "bridge" for n in (app, edge))
        and isinstance(proj, str) and proj.startswith("rg12db-")
        and (app or {}).get("name") == f"{proj}_app" and (edge or {}).get("name") == f"{proj}_edge"
        and crs._hex((app or {}).get("id"), 64),
        "edge_cannot_reach_backend": lc.closed(report.get("edge_direct_backend_probe"),
                                               (edge or {}).get("name"), lc.EDGE_BACKEND_URL),
        "database_disposable": db.get("data_on_tmpfs") is True and db.get("published_ports") == []
        and db.get("networks") == [f"{proj}_app"] and db.get("image_id") == expected.get("postgres_image_id")
        and db.get("source_database") == SOURCE_DB and db.get("source_migrated_by_candidate") is True,
        "scenario_order": list(scen) == list(SCENARIOS),
        "targets_fresh_and_distinct": len(names) == len(SCENARIOS) + 1
        and len(set(names)) == len(names) and SOURCE_DB not in names and MAINT_DB not in names,
        "success_ledger_only_for_admitted_restore": isinstance(ledger, list) and ledger == [
            {"scenario": "restore_db_activation", "label": "restored_db_active",
             "target": first.get("target"), "dump_sha256": first.get("dump_sha256")}]
        and target_ok(first.get("target")),
        "cleaned_up": report.get("containers_left") == [] and report.get("networks_left") == [],
    }
    cap = capture_checks(capture, report.get("seed"))
    checks.update({f"capture_{k}": v for k, v in cap.items()})
    per = {}
    for name in SCENARIOS:
        per[name] = scenario_checks(name, scen, capture, image, app,
                                    edge.get("name") if isinstance(edge, dict) else None)
        checks[f"scenario_{name}"] = all(per[name].values())
    return ("pass" if all(checks.values()) else "fail"), {"report": checks, "scenarios": per}


# ------------------------------------------------------------------ live run (Docker)


class Run(lc.Run):
    def __init__(self, a, ident, workdir: Path, run_id: str):  # noqa: D401 (own setup)
        self.a, self.ident, self.dir, self.proj = a, ident, workdir, run_id
        self.compose_file = workdir / "compose.json"
        self.compose_file.write_text(compose_text())
        (workdir / "ingress").mkdir()
        (workdir / "ingress" / "proxy.py").write_text(lc.PROXY)
        self.data_root = workdir / "root"
        self.data_root.mkdir()
        self.ledger = workdir / "success-ledger.jsonl"
        self.env = {**os.environ, "DATA_ROOT": str(self.data_root),
                    "INGRESS_DIR": str(workdir / "ingress"), "PG_IMAGE": a.postgres_ref,
                    "PROXY_IMAGE": a.candidate_ref, "WEB_IMAGE": ident["wrapper_tag"],
                    "WORKER_IMAGE": ident["wrapper_tag"], "APP_DB": SOURCE_DB}
        self.seq, self.events, self.net_app, self.first_healthy = 0, [], None, None
        self.image = ident["wrapper_image_id"]
        self.pg = None
        self.token = None
        self.capture = {}
        self.n = 0

    # -- database helpers (in the disposable db container only)
    def q(self, db, sql, check=True):
        return crs.sh(["docker", "exec", self.pg, "psql", "-U", "postgres", "-d", db, "-At",
                       "-v", "ON_ERROR_STOP=1", "-c", sql], check=check).stdout.strip()

    def content(self, db):
        row = self.q(db, f"SELECT count(*) FILTER (WHERE id = '{DOC_A}') || '|' || "
                         f"count(*) FILTER (WHERE id = '{DOC_B}') FROM documents")
        a, b = row.split("|")
        return {"a": int(a), "b": int(b)}

    def beats(self, db):
        rows = self.q(db, "SELECT worker_id || '|' || extract(epoch FROM heartbeat_at) "
                          "FROM guided_mindmap_worker_heartbeats", check=False)
        return {k: float(v) for k, v in (r.split("|", 1) for r in rows.splitlines() if "|" in r)}

    def app_py(self, *args, db=SOURCE_DB):
        p = crs.sh(["docker", "run", "--rm", "--network", f"{self.proj}_app",
                    "-e", "SKIP_DOTENV=1", "-e", f"DATABASE_URL=postgresql://postgres@db:5432/{db}",
                    "-e", f"AUTH_SECRET={crs.base_env()['AUTH_SECRET']}",
                    "-v", f"{self.dir / 'seed'}:/m1seed:ro", "--entrypoint", "python",
                    self.a.candidate_ref, "-c", "exec(open('/m1seed/seed.py').read())", *args],
                   check=True)
        return p.stdout.strip().splitlines()[-1]

    def dump(self, name, snapshot=None):
        cmd = ["docker", "exec", self.pg, "pg_dump", "-U", "postgres", "--format=custom",
               "--schema=public", "-f", f"/tmp/m1dumps/{name}.dump"]
        if snapshot:
            cmd.append(f"--snapshot={snapshot}")
        p = crs.sh(cmd + [SOURCE_DB], check=False)
        return {"dump_exit": p.returncode, **self.dump_meta(name)}

    def dump_meta(self, name):
        f = f"/tmp/m1dumps/{name}.dump"
        out = crs.docker("exec", self.pg, "sh", "-c", f"sha256sum {f} | cut -d' ' -f1; stat -c %s {f}")
        sha, size = out.split()
        return {"sha256": sha, "bytes": int(size)}

    def make_capture(self, report):
        (self.dir / "seed").mkdir()
        (self.dir / "seed" / "seed.py").write_text(SEED)
        crs.docker("exec", self.pg, "mkdir", "-p", "/tmp/m1dumps")
        u = json.loads(self.app_py("user", USER_EMAIL))
        seed = {"user_id": u["user_id"], "by_candidate_image": True, "documents": []}
        pre_a = self.dump("pre_a")
        pre_a["snapshot_id"] = None
        pre_a["a_at_dump"] = self.content(SOURCE_DB)["a"]
        self.app_py("doc", DOC_A, TITLE_A, u["user_id"])
        seed["documents"].append(DOC_A)
        holder = subprocess.Popen(["docker", "exec", "-i", self.pg, "psql", "-X", "-q", "-A", "-t",
                                   "-U", "postgres", "-d", SOURCE_DB],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True)
        try:
            holder.stdin.write("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
                               "SELECT pg_export_snapshot();\n"
                               f"SELECT count(*) FILTER (WHERE id = '{DOC_A}') || '|' || "
                               f"count(*) FILTER (WHERE id = '{DOC_B}') FROM documents;\n")
            holder.stdin.flush()
            snap_id = holder.stdout.readline().strip()
            a0, b0 = holder.stdout.readline().strip().split("|")
            self.app_py("doc", DOC_B, TITLE_B, u["user_id"])  # B commits after the snapshot
            seed["documents"].append(DOC_B)
            b_after = self.content(SOURCE_DB)["b"] == 1
            snap = self.dump("snapshot", snapshot=snap_id)
        finally:
            holder.stdin.write("COMMIT;\n")
            holder.stdin.close()
            holder.wait(timeout=30)
        snap.update({"snapshot_id": snap_id, "a_at_snapshot": int(a0), "b_at_snapshot": int(b0),
                     "b_committed_after_snapshot": b_after})
        after_b = self.dump("after_b")
        after_b["snapshot_id"] = None
        crs.docker("exec", self.pg, "sh", "-c",
                   "head -c $(( $(stat -c %s /tmp/m1dumps/snapshot.dump) / 2 )) "
                   "/tmp/m1dumps/snapshot.dump > /tmp/m1dumps/corrupt.dump")
        corrupt = {"derived_from": "snapshot", **self.dump_meta("corrupt")}
        self.capture = {"pre_a": pre_a, "snapshot": snap, "after_b": after_b, "corrupt": corrupt,
                        "source_at_end": self.content(SOURCE_DB)}
        # The token is a throwaway for this run; only the fact that it was minted is kept.
        self.token = self.app_py("token", u["user_id"], str(u["token_version"]))
        seed["token_minted"] = bool(self.token)
        report["seed"], report["capture"] = seed, self.capture

    def restore_into(self, dump_name):
        self.n += 1
        name = f"m1_rg12db_t{self.n}_{secrets.token_hex(2)}_test"
        self.q(MAINT_DB, f"CREATE DATABASE {name}")
        oid = int(self.q(MAINT_DB, f"SELECT oid FROM pg_database WHERE datname = '{name}'"))
        self.q(name, "DROP SCHEMA public")  # the archive recreates it
        p = crs.sh(["docker", "exec", self.pg, "pg_restore", "-U", "postgres", "--no-owner",
                    "--no-acl", "--exit-on-error", "--single-transaction", "-d", name,
                    f"/tmp/m1dumps/{dump_name}.dump"], check=False)
        tables = int(self.q(name, "SELECT count(*) FROM information_schema.tables "
                                  "WHERE table_schema = 'public'"))
        return {"name": name, "oid": oid}, p.returncode, tables, (p.stderr or "")[-200:]

    # -- observation
    def observe_role(self, role, db, before):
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
            env = dict(kv.split("=", 1) for kv in Path(f"/proc/{pid}/environ").read_bytes()
                       .decode().split("\0") if "=" in kv)
        except OSError:
            env = {}
        rec["db_env"] = {k: env.get(k) for k in ("DATABASE_URL", "JOBS_DATABASE_URL")}
        nets = info.get("NetworkSettings", {}).get("Networks") or {}
        mine = nets.get(f"{self.proj}_app") or {}
        rec["endpoint"] = {"network": f"{self.proj}_app", "network_id": mine.get("NetworkID"),
                           "endpoint_id": mine.get("EndpointID"), "ip": mine.get("IPAddress"),
                           "container_id": info.get("Id")}
        if role == "web":
            net = f"{self.proj}_app"
            rec["health_status"] = crs.wait_http(net, self.a.candidate_ref, "http://backend:8080/health")
            rec["unauthenticated_list_indexed"] = crs.http_probe(net, self.a.candidate_ref,
                                                                 "http://backend:8080/list-indexed")
        else:
            deadline, first = time.time() + 60, {}
            while time.time() < deadline and not first:
                first = {k: v for k, v in self.beats(db).items() if k not in before}
                if not first:
                    time.sleep(0.5)
            time.sleep(3.5)
            rec["heartbeat_first"] = first
            rec["heartbeat_second"] = {k: v for k, v in self.beats(db).items() if k not in before}
            rec["heartbeat_read_from"] = db
        return rec

    def read(self, token):
        args = ["docker", "run", "--rm", "--network", f"{self.proj}_app", "--entrypoint", "curl",
                self.a.candidate_ref, "-s", "-m", "15", "-w", "\n%{http_code}"]
        if token:
            args += ["-H", f"Authorization: Bearer {token}"]
        p = crs.sh(args + ["http://backend:8080/api/documents"], check=False)
        body, _, code = p.stdout.rpartition("\n")
        out = {"http_code": int(code) if code.isdigit() else code, "curl_exit": p.returncode}
        if token:
            try:
                docs = json.loads(body).get("documents")
                out["document_ids"] = [d.get("document_id") for d in docs]
                out["titles"] = [d.get("title") for d in docs]
            except (ValueError, AttributeError, TypeError):
                out["document_ids"] = None
        return out

    def app_network(self):
        """An inspect of the app network, taken with the sessions (M1-PD-011)."""
        p = crs.sh(["docker", "network", "inspect", f"{self.proj}_app"], check=False)
        if p.returncode != 0:
            return {"inspect_exit": p.returncode}
        n = json.loads(p.stdout)[0]
        return {"inspect_exit": 0, "name": n["Name"], "id": n["Id"],
                "containers": sorted(({"container_id": cid, "name": v.get("Name"),
                                       "endpoint_id": v.get("EndpointID"),
                                       "ip": (v.get("IPv4Address") or "").split("/")[0]}
                                      for cid, v in (n.get("Containers") or {}).items()),
                                     key=lambda x: x["ip"])}

    def sessions(self):
        rows = self.q(MAINT_DB, "SELECT datid || '|' || coalesce(datname, '') || '|' || "
                                "host(client_addr) FROM pg_stat_activity "
                                "WHERE client_addr IS NOT NULL ORDER BY 1")
        out = []
        for r in rows.splitlines():
            d, n, ip = r.split("|")
            out.append({"datid": int(d), "datname": n, "client_addr": ip})
        return out

    # -- one re-entry
    def scenario(self, name, previous):
        spec = SCENARIOS[name]
        self.events = []
        self.compose("rm", "-sf", "ingress", check=False)
        self.ev("ingress_close")
        self.ingress_probe("before_action")
        self.ev("action_start", action="db_restore")
        stop = self.compose("stop", "-t", "20", "backend", "mindmap-worker", check=False)
        inv = self.inventory()
        pre = self.ev("roles_stopped", stop_exit=stop.returncode, inventory_exit=inv["exit"],
                      running_app_containers=inv["running"])
        if not lc.quiescent(pre):  # M1-PD-009: no restore while a role may still be running
            self.ev("action_done", ok=False, started=False, app_db=None,
                    aborted="roles_not_quiescent")
            self.ingress_probe("final")
            self.ev("complete", label="blocked", success=False, ledger_written=False)
            return {"events": self.events}, None
        target, code, tables, err = self.restore_into(spec["dump"])
        rest = {"dump": spec["dump"], "dump_sha256": self.capture[spec["dump"]]["sha256"],
                "target": target, "fresh_target": True, "restore_exit": code,
                "public_tables": tables, "content": None, "read_broken": False}
        if code == 0:
            rest["content"] = self.content(target["name"])
        else:
            rest["stderr_tail"] = err
        if spec.get("break_read") and code == 0:
            self.q(target["name"], "ALTER TABLE documents RENAME TO documents_hidden_m1")
            rest["read_broken"] = True
        bind = None
        if spec["bind"] == "target" and code == 0:
            bind = target
        elif spec["bind"] == "previous":
            bind = previous
        elif spec["bind"] == "decoy":
            decoy, dcode, _, _ = self.restore_into(spec["dump"])
            rest["decoy"] = decoy
            rest["decoy_content"] = self.content(decoy["name"]) if dcode == 0 else None
            bind = decoy
        self.ev("db_restore", **rest)
        roles = {}
        if bind is not None:
            self.env["APP_DB"] = bind["name"]
            before = self.beats(bind["name"])
            p = self.compose("up", "-d", "--force-recreate", "backend", "mindmap-worker",
                             check=False)
            self.note_first_healthy()
            self.ev("action_done", ok=p.returncode == 0, started=True, app_db=bind["name"])
            self.wait_web()
            # the database these roles must be bound to (for the decoy control: the target)
            want = previous if spec["bind"] == "previous" else target
            for role in ROLES:
                rec = self.observe_role(role, want["name"] if want else bind["name"], before)
                if rec is not None:
                    roles[role] = rec
            if "web" in roles:
                roles["web"]["first_healthy_at"] = self.first_healthy
            obs = {"roles": roles, "read": self.read(self.token), "anon_read": self.read(None)}
            obs["sessions"] = self.sessions()
            obs["app_network"] = self.app_network()
        else:
            self.ev("action_done", ok=code == 0, started=False, app_db=None)
            obs = {"roles": {}}
            want = None
        inv = self.inventory()
        self.ev("observe", **obs, running_app_containers=inv["running"], inventory_exit=inv["exit"])
        ready = readiness(obs, want, self.image, self.net_app) if want else None
        is_ready = ready is not None and all(all(v.values()) for v in ready.values())
        ledger = False
        if is_ready and spec["admit"]:
            self.ev("admit_request")
            self.compose("up", "-d", "--no-deps", "ingress")
            self.ev("ingress_start")
            deadline = time.time() + 60
            while time.time() < deadline:
                if self.curl(f"{self.proj}_edge", "http://ingress:8080/health")["http_code"] == "200":
                    break
                time.sleep(1)
            self.ingress_probe("after_admit")
            # the label follows what happened: a failed restore is never a success
            restored = code == 0 and spec["bind"] == "target"
            label = "restored_db_active" if restored else "restore_failed_previous_db_restored"
            success = restored
        else:
            self.ingress_probe("final")
            label = "data_only_not_activated" if bind is None and code == 0 else "blocked"
            success = False
        if success:
            with self.ledger.open("a") as f:
                f.write(json.dumps({"scenario": name, "label": label, "target": target,
                                    "dump_sha256": rest["dump_sha256"]}) + "\n")
            ledger = True
        self.ev("complete", label=label, success=success, ledger_written=ledger)
        return {"events": self.events}, (bind if success or label.startswith("restore_failed")
                                         else None)


def identity(a, workdir: Path, expected_app_commit) -> dict:
    cand_id = crs.docker("image", "inspect", a.candidate_ref, "--format", "{{.Id}}")
    ident = {"app_commit": expected_app_commit,
             "app_tree": crs.git(a.repo, "rev-parse", f"{expected_app_commit}^{{tree}}"),
             "candidate_image_id": cand_id,
             "postgres_image_id": crs.docker("image", "inspect", a.postgres_ref, "--format", "{{.Id}}"),
             "rehearsal_script_sha256": crs.sha256_file(crs.__file__),
             "check_script_sha256": crs.sha256_file(act.__file__),
             "lifecycle_script_sha256": crs.sha256_file(lc.__file__),
             "db_restore_script_sha256": crs.sha256_file(__file__),
             "compose_sha256": _sha(compose_text()), "proxy_sha256": _sha(lc.PROXY),
             "seed_sha256": _sha(SEED)}
    ident.update(crs.build_wrapper(a.repo, a.wrapper_ref, workdir / "wrapctx",
                                   {"ref": a.candidate_ref, "id": cand_id}))
    return ident


def live(a, expected) -> dict:
    if os.geteuid() != 0:
        raise SystemExit("needs the Docker daemon: run as root")
    workdir = Path(a.workdir)
    workdir.mkdir(parents=False)
    report = {"record": "M1 RG-12 restored database read through the app (test evidence only)",
              "label": "LOCALLY ADJUSTED CANDIDATE BUILD on a disposable Compose project with "
                       "synthetic data - not the release artifact, not release approval, not a "
                       "rollback qualification",
              "not_claimed": ["deploy.sh/rollback.sh/restore.sh behaviour", "production compose",
                              "release artifact", "rollback compatibility", "production data",
                              "public ingress", "RTO/RPO", "hosted database behaviour"]}
    ident = identity(a, workdir, expected["app_commit"])
    report["identity"] = ident
    bad = identity_mismatches(ident, expected)
    if bad:
        report["result"], report["checks"] = "fail", {"identity_matches_expected": False,
                                                       "mismatched": bad}
        return report
    run_id = "rg12db-" + secrets.token_hex(4)
    r = Run(a, ident, workdir, run_id)
    report["project"] = run_id
    r.make_data(r.data_root, "m1-rg12db-unused")
    try:
        up = r.compose("up", "-d", "--wait", "db", check=False)
        r.compose("create", "--no-recreate", "ingress", check=False)  # creates the edge network
        r.compose("rm", "-sf", "ingress", check=False)
        nets = {}
        for k in ("app", "edge"):
            n = json.loads(crs.docker("network", "inspect", f"{run_id}_{k}"))[0]
            nets[k] = {"name": n["Name"], "id": n["Id"], "internal": n["Internal"],
                       "driver": n["Driver"]}
        report["networks"] = nets
        r.net_app = nets["app"]
        r.pg = r.cid("db")
        pinfo = crs.inspect(r.pg)
        r.q(MAINT_DB, f"CREATE DATABASE {SOURCE_DB}")
        mig = crs.sh(["docker", "run", "--rm", "--network", f"{run_id}_app", "-e", "SKIP_DOTENV=1",
                      "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{SOURCE_DB}",
                      "--entrypoint", "python", a.candidate_ref, "-m", "alembic", "upgrade", "head"],
                     check=False)
        pv = crs.container_view(pinfo)
        report["database"] = {"image_id": pinfo["Image"], "networks": pv["networks"],
                              "published_ports": pv["published_ports"],
                              "data_on_tmpfs": "/var/lib/postgresql/data" in
                              (pinfo.get("HostConfig", {}).get("Tmpfs") or {}),
                              "source_database": SOURCE_DB,
                              "source_migrated_by_candidate": mig.returncode == 0,
                              "db_up_ok": up.returncode == 0,
                              "migration_log_tail": (mig.stdout + mig.stderr)[-300:]}
        if mig.returncode != 0:
            raise RuntimeError("migration failed")
        r.make_capture(report)
        report["scenarios"] = {}
        previous = None
        for name in SCENARIOS:
            report["scenarios"][name], admitted = r.scenario(name, previous)
            if admitted is not None:
                previous = admitted
            if name == "restore_db_activation":
                report["edge_direct_backend_probe"] = r.curl(f"{run_id}_edge",
                                                             lc.EDGE_BACKEND_URL)
    finally:
        r.token = None
        r.compose("down", "-v", "--remove-orphans", "-t", "20", check=False)
        report["containers_left"] = [c for c in crs.docker(
            "ps", "-aq", "--filter", f"label=com.docker.compose.project={run_id}",
            check=False).split() if c]
        report["networks_left"] = [n for n in crs.docker(
            "network", "ls", "-q", "--filter", f"name={run_id}_", check=False).split() if n]
        report["ledger"] = [json.loads(x) for x in r.ledger.read_text().splitlines() if x] \
            if r.ledger.exists() else []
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
