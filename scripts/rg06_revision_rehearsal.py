"""RG-06 rehearsal only: compare a captured health revision with a pinned source SHA.

This is never a deployment gate by itself. The health label is supplied by the
deployment environment, not proof of image contents, digest, readiness, or role.
Do not use this validator to start services, change traffic, or infer rollback.
"""
import re

_SHA = re.compile(r"[0-9a-f]{40}")


def revision_verdict(expected: object, status: object, body: object) -> str:
    """Return a fixed reason code. Do not echo untrusted body fields."""
    if not isinstance(expected, str) or _SHA.fullmatch(expected) is None:
        return "invalid_expected_revision"
    if type(status) is not int or status != 200:
        return "health_probe_failed"
    if type(body) is not dict or body.get("status") != "ok":
        return "unhealthy_body"
    observed = body.get("revision")
    if not isinstance(observed, str) or _SHA.fullmatch(observed) is None:
        return "invalid_observed_revision"
    if observed != expected:
        return "revision_mismatch"
    return "revision_match"
