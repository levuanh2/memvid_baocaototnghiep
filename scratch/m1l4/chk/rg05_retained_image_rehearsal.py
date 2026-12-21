"""Validate a synthetic rollback rehearsal receipt; no Docker or host actions."""

import re

_ID = re.compile(r"sha256:[0-9a-f]{64}")
_ROLES = frozenset({"web", "rq-consumer", "guided-worker"})
_THREAD_ROLES = frozenset({"web", "guided-worker"})


def retained_image_verdict(
    expected: object, observed: object, build_attempts: object, *, topology: str = "rq"
) -> str:
    """Compare exact per-role runtime image IDs with an independently selected set.

    These are image IDs, not registry manifest digests. Observations must come
    from a separately reviewed, complete activation trace. A claimed zero in a
    receipt is not independent proof that a build did not happen.
    """
    if topology not in ("thread", "rq"):
        return "invalid_topology"
    roles = _THREAD_ROLES if topology == "thread" else _ROLES
    if (
        type(expected) is not dict
        or set(expected) != roles
        or any(not isinstance(v, str) or _ID.fullmatch(v) is None for v in expected.values())
    ):
        return "invalid_retained_set"
    if type(build_attempts) is not int or build_attempts < 0:
        return "build_history_unknown"
    if build_attempts != 0:
        return "unexpected_build"
    if (
        type(observed) is not dict
        or set(observed) != roles
        or any(not isinstance(v, str) or _ID.fullmatch(v) is None for v in observed.values())
    ):
        return "invalid_observed_set"
    if any(observed[role] != expected[role] for role in roles):
        return "role_image_mismatch"
    return "retained_images_match"
