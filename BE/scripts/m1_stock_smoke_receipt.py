"""Public receipt and verdict for the M1 stock smoke job (rehearsal evidence only).

The upload-executor harness writes a full report that also carries app log lines, HTTP
traces, source ids and diagnostics. None of that is meant for a public job log. This module
reads that report and the build's own metadata, and prints only an allowlisted receipt:
identities, digests, boolean checks and failure identifiers.

Stdlib only, so the workflow can run it with ``python3 -I`` on a bare runner.

Exit code: 0 only when every receipt check passes; 1 otherwise.
"""
from __future__ import annotations

import argparse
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
]
# Thread mode runs exactly these roles. A missing or an extra role is a failure.
REQUIRED_ROLES = {"thread": ("backend", "mindmap-worker")}

_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")
_IDENT = re.compile(r"^[a-z0-9_.-]{1,80}$")
_FROM = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)(?:\s+AS\s+(\S+))?\s*$", re.I)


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


def _normalize(ref: str) -> str:
    """'python:3.11-slim' -> 'python:3.11-slim'; 'docker.io/library/x:t' -> 'x:t'."""
    for prefix in ("docker.io/library/", "docker.io/", "index.docker.io/library/"):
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
    return _normalize(f"{name}{sep}{version}")


def base_resolution(metadata: dict, base_refs: list[str]) -> tuple[dict, list[str]]:
    """Base digests as the build itself recorded them (buildx provenance materials).

    Returns ({ref: "sha256:..."}, problems). A base with no recorded digest, two different
    digests, or an image material the Dockerfile does not name is a problem.
    """
    problems: list[str] = []
    prov = metadata.get("buildx.build.provenance") if isinstance(metadata, dict) else None
    materials = prov.get("materials") if isinstance(prov, dict) else None
    if not isinstance(materials, list):
        return {}, ["build_provenance_missing"]
    seen: dict[str, set[str]] = {}
    for m in materials:
        if not isinstance(m, dict):
            continue
        ref = _material_ref(str(m.get("uri", "")))
        if ref is None:
            continue
        digest = (m.get("digest") or {}).get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            problems.append("base_material_without_digest")
            continue
        seen.setdefault(ref, set()).add("sha256:" + digest)
    wanted = {_normalize(r) for r in base_refs}
    out: dict[str, str] = {}
    for ref in base_refs:
        got = seen.get(_normalize(ref), set())
        if len(got) != 1:
            problems.append("base_not_resolved_once:" + _normalize(ref))
            continue
        out[ref] = next(iter(got))
    for ref in sorted(set(seen) - wanted):
        problems.append("unexpected_image_material:" + ref)
    return out, problems


def _bool_map(value) -> dict:
    if not isinstance(value, dict):
        return {}
    return {str(k): v for k, v in sorted(value.items()) if isinstance(v, bool) and _IDENT.match(str(k))}


def _failure_ids(value) -> tuple[list[str], int]:
    """Failure identifiers only; anything that is not a plain identifier is counted, not shown."""
    if not isinstance(value, list):
        return [], 0
    ids = [v for v in value if isinstance(v, str) and _IDENT.match(v)]
    return ids, len(value) - len(ids)


def public_receipt(report: dict, *, queue_mode: str, candidate_sha: str, candidate_tree: str,
                   image_id: str, postgres_ref: str, harness_blob: str, receipt_blob: str,
                   base_refs: list[str], build_metadata: dict, packages: dict,
                   authorization: dict, run: dict) -> dict:
    report = report if isinstance(report, dict) else {}
    required = REQUIRED_ROLES.get(queue_mode)
    raw_roles = report.get("roles") if isinstance(report.get("roles"), dict) else {}
    roles = {
        str(name): {
            "image_id": v.get("image_id") if isinstance(v, dict) else None,
            "running": (v.get("running") is True) if isinstance(v, dict) else False,
        }
        for name, v in sorted(raw_roles.items())
        if _IDENT.match(str(name))
    }
    bases, base_problems = base_resolution(build_metadata, base_refs)
    failures, redacted = _failure_ids(report.get("failures"))

    checks = {
        "queue_mode_known": required is not None,
        "image_id_well_formed": bool(_SHA256.match(image_id or "")),
        "harness_verdict_pass": report.get("verdict") == "pass",
        "harness_app_commit_is_candidate": report.get("app_commit") == candidate_sha,
        "harness_queue_mode_matches": (report.get("queue_mode") or {}).get("chosen") == queue_mode
        if isinstance(report.get("queue_mode"), dict) else False,
        "harness_saw_built_image": report.get("candidate_image_id") == image_id,
        "role_set_exact": required is not None and len(raw_roles) == len(roles)
        and sorted(roles) == sorted(required),
        "every_required_role_runs_built_image": required is not None and all(
            r in roles and roles[r]["running"] and roles[r]["image_id"] == image_id for r in required
        ),
        "nothing_left_running": report.get("containers_left") == [] and report.get("network_left") is False,
        "base_resolved_by_build": bool(base_refs) and not base_problems and len(bases) == len(base_refs),
    }
    ok = all(checks.values())
    return {
        "record": RECORD,
        "not_a_claim_about": NOT_A_CLAIM_ABOUT,
        "authorization": authorization,
        "run": run,
        "candidate_sha": candidate_sha,
        "candidate_tree": candidate_tree,
        "image_id": image_id,
        "base_refs": base_refs,
        "base_digests_recorded_by_build": bases,
        "base_resolution_problems": base_problems,
        "packages": packages,
        "postgres_ref": postgres_ref,
        "postgres_image_id": report.get("postgres_image_id"),
        "harness_blob": harness_blob,
        "harness_sha256": report.get("harness_sha256"),
        "receipt_blob": receipt_blob,
        "queue_mode": queue_mode,
        "roles": roles,
        "harness_checks": _bool_map(report.get("checks")),
        "harness_guided_checks": _bool_map(report.get("guided_checks")),
        "harness_failures": failures,
        "harness_failures_redacted": redacted,
        "retrieval_proved": False,
        "receipt_checks": checks,
        "verdict": ("stock smoke passed in thread mode, retrieval not proved" if ok
                    else "stock smoke failed"),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--report", required=True)
    p.add_argument("--build-metadata", required=True)
    p.add_argument("--dockerfile", required=True)
    p.add_argument("--queue-mode", default="thread")
    p.add_argument("--candidate-sha", required=True)
    p.add_argument("--candidate-tree", required=True)
    p.add_argument("--image-id", required=True)
    p.add_argument("--postgres-ref", required=True)
    p.add_argument("--harness-blob", required=True)
    p.add_argument("--receipt-blob", required=True)
    p.add_argument("--packages", required=True, help="JSON object of package receipt hashes")
    p.add_argument("--authorization", required=True, help="JSON object describing the trigger")
    p.add_argument("--run", required=True, help="JSON object with run id and attempt")
    a = p.parse_args(argv)

    def load(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    with open(a.dockerfile, encoding="utf-8") as fh:
        base_refs = dockerfile_base_refs(fh.read())
    receipt = public_receipt(
        load(a.report), queue_mode=a.queue_mode, candidate_sha=a.candidate_sha,
        candidate_tree=a.candidate_tree, image_id=a.image_id, postgres_ref=a.postgres_ref,
        harness_blob=a.harness_blob, receipt_blob=a.receipt_blob, base_refs=base_refs,
        build_metadata=load(a.build_metadata), packages=json.loads(a.packages),
        authorization=json.loads(a.authorization), run=json.loads(a.run),
    )
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0 if all(receipt["receipt_checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
