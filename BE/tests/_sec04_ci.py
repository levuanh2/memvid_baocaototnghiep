"""Skip guard for the SEC-04 evidence lanes (test-only).

Locally a lane whose real dependency is missing (PostgreSQL server binaries, Gunicorn) is
skipped. On GitHub Actions the same condition is a collection failure, so a green CI run
means every case in these lanes ran: none can be silently skipped. Aggregate counts are
then enough to establish the per-lane result.
"""
from __future__ import annotations

import os

import pytest


def require(ok: bool, reason: str) -> None:
    if ok:
        return
    if os.environ.get("GITHUB_ACTIONS") == "true":
        pytest.fail(f"SEC-04 evidence lane cannot run in CI: {reason}", pytrace=False)
    pytest.skip(reason, allow_module_level=True)
