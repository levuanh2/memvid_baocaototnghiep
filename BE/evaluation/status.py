"""Run outcomes; only SUCCESS is eligible for official aggregation."""
from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path


class RunStatus(StrEnum):
    SUCCESS = "SUCCESS"   # Every selected question completed without system error.
    PARTIAL = "PARTIAL"   # Interrupted after at least one completed question.
    INVALID = "INVALID"   # Integrity mismatch or any per-question adapter error.
    FAILED = "FAILED"     # Unexpected runner/infrastructure failure, no valid result.
    NOT_RUN = "NOT_RUN"   # Preflight prerequisite unavailable; no question attempted.


def write_status(run_dir: Path, status: RunStatus, *, n_questions: int = 0,
                 n_completed: int = 0, n_errors: int = 0, reason: str | None = None) -> None:
    payload = {"status": status.value, "n_questions": n_questions,
               "n_completed": n_completed, "n_errors": n_errors}
    if reason:
        payload["reason"] = reason[:240]
    (Path(run_dir) / "run_status.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
