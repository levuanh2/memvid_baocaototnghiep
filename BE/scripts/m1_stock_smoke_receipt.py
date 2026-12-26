"""Public receipt and verdict for the M1 stock smoke job (rehearsal evidence only).

The upload-executor harness writes a full report that also carries app log lines, HTTP
traces, source ids and diagnostics. None of that is meant for a public job log. This module
reads that report, the build's own metadata and the package lists, and prints only a receipt
whose every key comes from a fixed schema and whose every value is checked against a fixed
pattern or set. A value that fails its check is replaced by a marker, never echoed.

It gives two separate results:
- smoke: the harness passed in thread mode on the built image, with exactly the two roles and
  an observed clean teardown. Retrieval is never proved here.
- stock inputs: whether this build recorded its own base image digest, and whether the Python
  packages match the reviewed stock install list. The recorded base digest is not compared
  with any reviewed base, so base and OS-package equivalence to the historical stock build are
  left unassessed. A smoke pass says nothing about any of this.

Stdlib only, so the workflow can run it with ``python3 -I`` on a bare runner.

Exit code: 0 when the smoke passed, the base digest was recorded and the Python inventory
matched; 2 when the smoke passed but either of those was not shown; 1 when the smoke failed or
the inputs could not be read. Only the receipt goes to stdout; stderr gets at most a fixed error code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from urllib.parse import unquote

RECORD = "M1 stock smoke phase one (rehearsal evidence only)"
NOT_A_CLAIM_ABOUT = [
    "retrieval",
    "production queue mode",
    "production topology",
    "release",
    "rollback",
    "release role configuration",
    "production",
    "base image equivalence to the reviewed stock build (base digest recorded, not compared)",
    "operating system packages (dpkg list is hashed, not compared)",
    "Dockerfile syntax frontend (digest recorded, not compared, not part of the base)",
]
SMOKE_PASS = "stock smoke passed in thread mode, retrieval not proved"
SMOKE_FAIL = "stock smoke failed"
STOCK_PASS = "base recorded by this build; Python inventory matched the reviewed stock list; base and OS equivalence not assessed"
STOCK_FAIL = "base not recorded by this build, or Python inventory not shown to match the reviewed stock list"

# Thread mode runs exactly these roles. A missing or an extra role is a failure.
REQUIRED_ROLES = {"thread": ("backend", "mindmap-worker")}
# The harness's thread-mode check names (harness blob 8787739c). All must be present and true.
THREAD_CHECKS = (
    "anonymous_refused", "anonymous_upload_401", "dispatched_as_chosen", "distinct_auth_contexts",
    "guided_worker_did_not_run_it", "job_terminal_done", "no_rq_dispatch",
    "other_list_200_well_formed_without_doc", "other_refused_per_route", "owner_job_read_200",
    "owner_list_200_well_formed_with_doc", "owner_reads_document", "owner_status_read_200",
    "owner_upload_accepted", "refusal_route_set_exact", "register_201", "source_terminal_ready",
    "worker_still_running",
)
GUIDED_CHECKS = ("heartbeat_advanced", "no_guided_job_created", "one_worker_row", "same_worker",
                 "worker_id_is_mindmap_worker")
KNOWN_FAILURES = frozenset(
    {"candidate_revision_label_mismatch", "web_not_healthy", "upload_not_accepted",
     "upload_not_completed", "stopped"}
    | {f"{r}_{s}" for r in ("backend", "mindmap-worker", "rq-worker") for s in ("image_mismatch", "not_running")}
    | set(THREAD_CHECKS)
    | {"guided_" + k for k in GUIDED_CHECKS}
)
# Base image tooling that pip freeze --all lists but the reviewed install log does not.
TOOLING = frozenset({"pip", "setuptools", "wheel"})

INVALID = "<invalid>"
_SHA256_ID = re.compile(r"^sha256:[0-9a-f]{64}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_IMAGE_REF = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,100}(:[A-Za-z0-9._-]{1,64})?(@sha256:[0-9a-f]{64})?$")
_PKG_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,80}[a-z0-9])?$")
_PKG_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+!_-]{0,40}$")
_LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_DIGITS = re.compile(r"^[0-9]{1,20}$")
_DIRECTIVE = re.compile(r"^#\s*([A-Za-z][A-Za-z0-9_-]*)\s*=\s*(\S*)\s*$")
_FROM = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)(?:\s+AS\s+(\S+))?\s*$", re.I)


def _ok(pattern: re.Pattern, value) -> bool:
    return isinstance(value, str) and bool(pattern.match(value))


def _keep(pattern: re.Pattern, value):
    return value if _ok(pattern, value) else INVALID


# ---------------------------------------------------------------------------- base identity

def dockerfile_base_refs(text: str) -> list[str]:
    """External base images named by FROM lines, in order, without stage aliases."""
    stages: set[str] = set()
    refs: list[str] = []
    for line in text.splitlines():
        m = _FROM.match(line)
        if not m:
            continue
        ref, alias = m.group(1), m.group(2)
        if ref.lower() not in stages and ref not in refs:
            refs.append(ref)
        if alias:
            stages.add(alias.lower())
    return refs


def dockerfile_syntax_frontend(text: str) -> str | None:
    """The `# syntax=` parser directive, if declared where BuildKit reads it (before anything else)."""
    for line in text.splitlines():
        m = _DIRECTIVE.match(line)
        if not m:
            return None  # a blank line, comment or instruction ends the directive block
        if m.group(1).lower() == "syntax":
            return m.group(2) if _ok(_IMAGE_REF, m.group(2)) else None
    return None


def _normalize_ref(ref: str) -> str:
    for prefix in ("docker.io/library/", "index.docker.io/library/", "docker.io/"):
        if ref.startswith(prefix):
            return ref[len(prefix):]
    return ref


def _material_ref(uri: str) -> str | None:
    """'pkg:docker/python@3.11-slim?platform=...' -> 'python:3.11-slim'."""
    if not uri.startswith("pkg:docker/"):
        return None
    body = unquote(uri[len("pkg:docker/"):].split("?", 1)[0])
    if "@" not in body:
        return None
    name, version = body.rsplit("@", 1)
    sep = "@" if version.startswith("sha256:") else ":"
    return _normalize_ref(f"{name}{sep}{version}")


def base_identity(metadata, base_refs: list[str], frontend_ref: str | None = None) -> dict:
    """Base digests as this build recorded them (buildx provenance materials), else unverified.

    A material that is the Dockerfile's declared `# syntax=` frontend is recorded on its own and is
    neither a base nor unexpected. Any other image material still counts as unexpected.
    """
    problems: list[str] = []
    refs_ok = bool(base_refs) and all(_ok(_IMAGE_REF, r) for r in base_refs)
    prov = metadata.get("buildx.build.provenance") if isinstance(metadata, dict) else None
    materials = prov.get("materials") if isinstance(prov, dict) else None
    seen: dict[str, set[str]] = {}
    unexpected = 0
    if not refs_ok:
        problems.append("base_refs_invalid")
    if not isinstance(materials, list):
        problems.append("build_provenance_missing")
        materials = []
    wanted = {_normalize_ref(r) for r in base_refs}
    fe_name, _, fe_pin = (frontend_ref or "").partition("@")
    fe_name = _normalize_ref(fe_name) if frontend_ref else None
    fe_digests: set[str] = set()
    fe_problems: list[str] = []
    for m in materials:
        if not isinstance(m, dict):
            continue
        ref = _material_ref(str(m.get("uri", "")))
        if ref is None:
            continue
        digest = (m.get("digest") or {}).get("sha256") if isinstance(m.get("digest"), dict) else None
        if ref not in wanted and fe_name is not None and ref == fe_name:
            if _ok(_HEX64, digest):
                fe_digests.add("sha256:" + digest)
            else:
                fe_problems.append("frontend_material_without_digest")
            continue
        if ref not in wanted:
            unexpected += 1
            continue
        if not _ok(_HEX64, digest):
            problems.append("base_material_without_digest")
            continue
        seen.setdefault(ref, set()).add("sha256:" + digest)
    digests: dict[str, str] = {}
    for ref in base_refs if refs_ok else []:
        got = seen.get(_normalize_ref(ref), set())
        if len(got) != 1:
            problems.append("base_not_resolved_once")
            continue
        digests[ref] = next(iter(got))
    if unexpected:
        problems.append("unexpected_image_material")
    verified = refs_ok and not problems and len(digests) == len(base_refs)
    if fe_name is None:
        frontend = {"declared": None, "status": "none_declared", "digests": [], "problems": []}
    else:
        if fe_pin and fe_digests and fe_digests != {fe_pin}:
            fe_problems.append("frontend_digest_differs_from_pin")
        if len(fe_digests) > 1:
            fe_problems.append("frontend_not_resolved_once")
        status = ("recorded" if len(fe_digests) == 1 and not fe_problems
                  else "not_recorded" if not fe_digests and not fe_problems else "unverified")
        frontend = {"declared": frontend_ref, "status": status, "digests": sorted(fe_digests),
                    "problems": sorted(set(fe_problems))}
    return {
        "status": "verified" if verified else "unverified",
        "source": "buildx metadata provenance of this build",
        "compared_with_reviewed_base": False,
        "refs": base_refs if refs_ok else INVALID,
        "digests": digests,
        "unexpected_image_materials": unexpected,
        "problems": sorted(set(problems)),
        "syntax_frontend": frontend,
    }


# ---------------------------------------------------------------------------- packages

def _norm_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def parse_inventory(text: str) -> tuple[dict[str, str], int]:
    """name==version lines -> {normalized name: version}; comments skipped; bad lines counted."""
    out: dict[str, str] = {}
    bad = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, version = line.partition("==")
        name = _norm_name(name)
        if not sep or not _PKG_NAME.match(name) or not _PKG_VERSION.match(version.strip()) or name in out:
            bad += 1
            continue
        out[name] = version.strip()
    return out, bad


def python_inventory(reviewed_text: str, built_text: str) -> dict:
    reviewed, reviewed_bad = parse_inventory(reviewed_text)
    built_all, built_bad = parse_inventory(built_text)
    tooling = {k: v for k, v in built_all.items() if k in TOOLING}
    built = {k: v for k, v in built_all.items() if k not in TOOLING}
    added = sorted(f"{k}=={built[k]}" for k in set(built) - set(reviewed))
    removed = sorted(f"{k}=={reviewed[k]}" for k in set(reviewed) - set(built))
    changed = sorted(({"name": k, "reviewed": reviewed[k], "built": built[k]}
                      for k in set(built) & set(reviewed) if built[k] != reviewed[k]),
                     key=lambda d: d["name"])
    if reviewed_bad or built_bad or not reviewed or not built:
        result = "not_compared"
    elif added or removed or changed:
        result = "drift"
    else:
        result = "equivalent"
    return {
        "result": result,
        "compared": "pip freeze --all inside the built image vs the reviewed stock install list",
        "excluded_base_tooling": sorted(f"{k}=={v}" for k, v in tooling.items()),
        "reviewed_count": len(reviewed),
        "built_count": len(built),
        "built_sha256": hashlib.sha256(built_text.encode()).hexdigest(),
        "unparsed_reviewed_lines": reviewed_bad,
        "unparsed_built_lines": built_bad,
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def dpkg_inventory(text: str) -> dict:
    lines = [l for l in text.splitlines() if l.strip()]
    return {"result": "not_compared", "reason": "no reviewed dpkg list exists",
            "sha256": hashlib.sha256(text.encode()).hexdigest(), "lines": len(lines)}


# ---------------------------------------------------------------------------- report fields

def _strict_bools(value, names: tuple[str, ...]) -> tuple[dict, bool]:
    """Known check names only. Complete means every name present, a bool, true, and nothing else."""
    if not isinstance(value, dict):
        return {}, False
    shown = {n: value[n] for n in names if isinstance(value.get(n), bool)}
    complete = (set(value) == set(names) and len(shown) == len(names) and all(shown.values()))
    return shown, complete


def _failure_ids(value) -> tuple[list[str], int]:
    if not isinstance(value, list):
        return [], 0
    ids = sorted({v for v in value if isinstance(v, str) and v in KNOWN_FAILURES})
    return ids, sum(1 for v in value if not (isinstance(v, str) and v in KNOWN_FAILURES))


def _clean_authorization(auth) -> dict:
    auth = auth if isinstance(auth, dict) else {}
    head = auth.get("head_sha")
    return {
        "pr": auth.get("pr") if isinstance(auth.get("pr"), int) else INVALID,
        "repository": auth.get("repository") if auth.get("repository") == "levuanh2/memvid_baocaototnghiep" else INVALID,
        "head_ref": auth.get("head_ref") if auth.get("head_ref") == "claude/m1-release-safety" else INVALID,
        "head_sha": _keep(_HEX40, head),
        "label": auth.get("label") if _ok(_HEX40, head) and auth.get("label") == f"m1smoke-{head}" else INVALID,
        "workflow_blob": _keep(_HEX40, auth.get("workflow_blob")),
        "labeled_by": _keep(_LOGIN, auth.get("labeled_by")),
        "triggered_by": _keep(_LOGIN, auth.get("triggered_by")),
        "meaning": "invocation signal for one reviewed head; approval is recorded outside GitHub",
    }


def _clean_run(run) -> dict:
    run = run if isinstance(run, dict) else {}
    return {"id": _keep(_DIGITS, run.get("id")), "attempt": _keep(_DIGITS, run.get("attempt"))}


def teardown_status(report: dict, observation) -> dict:
    """Clean only when both the harness and an independent post-run observation say so.

    The harness records its own cleanup observation but does not check its commands' exit codes,
    so an empty answer from a failed command would read as clean. The workflow therefore observes
    again after the harness, records each command's exit status and a count, and this function
    reads 'clean' only when every observation succeeded and found nothing. A failed or missing
    observation is 'unknown'; anything found is 'leftover'. Both fail the smoke.
    """
    harness_clean = ("containers_left" in report and report["containers_left"] == []
                     and "network_left" in report and report["network_left"] is False)
    harness_leftover = ((isinstance(report.get("containers_left"), list) and report["containers_left"] != [])
                        or report.get("network_left") is True)
    obs = observation if isinstance(observation, dict) else {}
    fields = {}
    for key in ("containers_rc", "containers_count", "networks_rc", "networks_count"):
        v = obs.get(key)
        fields[key] = v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10**6 else None
    observed = fields["containers_rc"] == 0 and fields["networks_rc"] == 0 \
        and fields["containers_count"] is not None and fields["networks_count"] is not None
    found = observed and (fields["containers_count"] > 0 or fields["networks_count"] > 0)
    if harness_leftover or found:
        status = "leftover"
    elif harness_clean and observed:
        status = "clean"
    else:
        status = "unknown"
    return {"status": status, "harness_reported_clean": harness_clean,
            "independent_observation": fields,
            "source": "harness report plus docker ps -aq and docker network ls --filter type=custom after the harness"}


def public_receipt(report, *, queue_mode: str, candidate_sha: str, candidate_tree: str,
                   image_id: str, postgres_ref: str, harness_blob: str, harness_sha256: str,
                   receipt_blob: str, base_refs: list[str], build_metadata, reviewed_inventory: str,
                   pip_freeze: str, dpkg: str, authorization, run, harness_exit=None,
                   teardown_observation=None, frontend_ref: str | None = None) -> dict:
    report = report if isinstance(report, dict) else {}
    required = REQUIRED_ROLES.get(queue_mode)
    raw_roles = report.get("roles") if isinstance(report.get("roles"), dict) else {}
    roles = {}
    for name in required or ():
        v = raw_roles.get(name)
        if isinstance(v, dict):
            roles[name] = {"image_id": _keep(_SHA256_ID, v.get("image_id")), "running": v.get("running") is True}
    unexpected_roles = sum(1 for n in raw_roles if n not in (required or ()))
    checks, checks_complete = _strict_bools(report.get("checks"), THREAD_CHECKS)
    guided, guided_complete = _strict_bools(report.get("guided_checks"), GUIDED_CHECKS)
    failures, redacted = _failure_ids(report.get("failures"))
    qm = report.get("queue_mode")

    inputs_ok = (_ok(_HEX40, candidate_sha) and _ok(_HEX40, candidate_tree) and _ok(_SHA256_ID, image_id)
                 and _ok(_IMAGE_REF, postgres_ref) and _ok(_HEX40, harness_blob)
                 and _ok(_HEX64, harness_sha256) and _ok(_HEX40, receipt_blob))
    teardown = teardown_status(report, teardown_observation)
    smoke_checks = {
        "queue_mode_known": required is not None,
        "inputs_well_formed": inputs_ok,
        "harness_verdict_pass": report.get("verdict") == "pass",
        "harness_is_the_pinned_script": _ok(_HEX64, harness_sha256) and report.get("harness_sha256") == harness_sha256,
        "harness_app_commit_is_candidate": report.get("app_commit") == candidate_sha,
        "harness_queue_mode_matches": isinstance(qm, dict) and qm.get("chosen") == queue_mode,
        "harness_saw_built_image": _ok(_SHA256_ID, image_id) and report.get("candidate_image_id") == image_id,
        "role_set_exact": required is not None and unexpected_roles == 0 and sorted(raw_roles) == sorted(required),
        "every_required_role_runs_built_image": required is not None and all(
            r in roles and roles[r]["running"] and roles[r]["image_id"] == image_id for r in required),
        "harness_checks_complete_and_true": checks_complete,
        "guided_checks_complete_and_true": guided_complete,
        "teardown_observed_clean": teardown["status"] == "clean",
        "harness_exited_zero": harness_exit == 0,
        "no_harness_failures": isinstance(report.get("failures"), list) and report["failures"] == [],
    }
    smoke_ok = all(smoke_checks.values())

    base = base_identity(build_metadata, base_refs, frontend_ref)
    py = python_inventory(reviewed_inventory, pip_freeze)
    stock_checks = {
        "base_identity_recorded_by_build": base["status"] == "verified",
        "python_packages_equal_reviewed_inventory": py["result"] == "equivalent",
    }
    stock_ok = all(stock_checks.values())

    return {
        "record": RECORD,
        "not_a_claim_about": NOT_A_CLAIM_ABOUT,
        "authorization": _clean_authorization(authorization),
        "run": _clean_run(run),
        "candidate_sha": _keep(_HEX40, candidate_sha),
        "candidate_tree": _keep(_HEX40, candidate_tree),
        "image_id": _keep(_SHA256_ID, image_id),
        "postgres_ref": _keep(_IMAGE_REF, postgres_ref),
        "postgres_image_id": _keep(_SHA256_ID, report.get("postgres_image_id")),
        "harness_blob": _keep(_HEX40, harness_blob),
        "harness_sha256": _keep(_HEX64, harness_sha256),
        "receipt_blob": _keep(_HEX40, receipt_blob),
        "queue_mode": queue_mode if required is not None else INVALID,
        "roles": roles,
        "unexpected_roles": unexpected_roles,
        "harness_checks": checks,
        "harness_guided_checks": guided,
        "harness_failures": failures,
        "harness_failures_redacted": redacted,
        "retrieval_proved": False,
        "harness_exit": harness_exit if isinstance(harness_exit, int) and not isinstance(harness_exit, bool)
        and 0 <= harness_exit < 256 else INVALID,
        "teardown": teardown,
        "smoke_checks": smoke_checks,
        "smoke_verdict": SMOKE_PASS if smoke_ok else SMOKE_FAIL,
        "stock_inputs": {"base_identity": base, "python_packages": py, "os_packages": dpkg_inventory(dpkg)},
        "stock_checks": stock_checks,
        "stock_verdict": STOCK_PASS if stock_ok else STOCK_FAIL,
    }


def exit_code(receipt: dict) -> int:
    if not all(receipt["smoke_checks"].values()):
        return 1
    return 0 if all(receipt["stock_checks"].values()) else 2


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="M1 stock smoke public receipt")
    for flag in ("--report", "--build-metadata", "--dockerfile", "--reviewed-inventory",
                 "--pip-freeze", "--dpkg", "--candidate-sha", "--candidate-tree", "--image-id",
                 "--postgres-ref", "--harness-blob", "--harness-sha256", "--receipt-blob",
                 "--authorization", "--run", "--harness-exit", "--teardown-observation"):
        p.add_argument(flag, required=True)
    p.add_argument("--queue-mode", default="thread")
    try:
        a = p.parse_args(argv)
    except SystemExit:
        sys.stderr.write("m1_stock_smoke_receipt: bad_arguments\n")
        return 1

    def text(path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def load(path):
        try:
            return json.loads(text(path))
        except (OSError, ValueError, UnicodeDecodeError):
            return {}

    def load_arg(raw):
        try:
            return json.loads(raw)
        except ValueError:
            return {}

    try:
        dockerfile = text(a.dockerfile)
        receipt = public_receipt(
            load(a.report), queue_mode=a.queue_mode, candidate_sha=a.candidate_sha,
            candidate_tree=a.candidate_tree, image_id=a.image_id, postgres_ref=a.postgres_ref,
            harness_blob=a.harness_blob, harness_sha256=a.harness_sha256, receipt_blob=a.receipt_blob,
            base_refs=dockerfile_base_refs(dockerfile), frontend_ref=dockerfile_syntax_frontend(dockerfile),
            build_metadata=load(a.build_metadata),
            reviewed_inventory=text(a.reviewed_inventory), pip_freeze=text(a.pip_freeze), dpkg=text(a.dpkg),
            authorization=load_arg(a.authorization), run=load_arg(a.run),
            harness_exit=int(a.harness_exit) if a.harness_exit.isdigit() else None,
            teardown_observation=load(a.teardown_observation),
        )
    except Exception:  # never echo what was read
        sys.stderr.write("m1_stock_smoke_receipt: inputs_unreadable\n")
        return 1
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return exit_code(receipt)


if __name__ == "__main__":
    sys.exit(main())
