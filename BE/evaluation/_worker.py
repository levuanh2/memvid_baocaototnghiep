"""Private worker entry point; invoke the public evaluation.runner CLI instead."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from evaluation.preflight import PreflightError
from evaluation.runner import InvalidRunError, _run_worker


def main() -> int:
    request = json.load(sys.stdin)
    try:
        _run_worker(
            Path(request["config_path"]), Path(request["dataset_dir"]),
            Path(request["reports_root"]), run_id=request["run_id"],
            index_dir_override=Path(request["index_dir_override"]) if request["index_dir_override"] else None,
            experiment_id_override=request["experiment_id_override"],
            representation_id_override=request["representation_id_override"],
            pipeline=request["pipeline"], _supervised=True,
        )
    except PreflightError:
        return 2
    except InvalidRunError:
        return 4  # supervisor reports the same public CLI exit status as preflight failure
    except Exception:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
