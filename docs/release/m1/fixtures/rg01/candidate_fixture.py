"""Disposable process-boundary fixture; never called by deployment."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from posture import assess, before_success

ROLES = ("web", "mindmap-worker")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", choices=("activate", "rollback", "restore"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--not-live", action="store_true")
    args = parser.parse_args()
    # Freeze and preflight both role environments before launching either one.
    envs = {
        role: {key: os.environ.get(f"{role.upper().replace('-', '_')}_{key}", "")
               for key in ("PROCESS_ROLE", "AUTH_PROTECT_APP_APIS", "HITL_ENABLED")}
        for role in ROLES
    }
    for role, env in envs.items():
        issues = assess(env, expected_role=role)
        if issues:
            print(role, *issues, file=sys.stderr)
            return 2
    for role, env in envs.items():
        subprocess.run(
            [sys.executable, "-I", "-c",
             "from pathlib import Path; import os,sys; "
             "Path(sys.argv[1]).write_text(os.environ['PROCESS_ROLE'])",
             str(args.directory / role)],
            env=env, check=True, timeout=5,
        )
    for role, env in envs.items():
        issues = before_success(
            env, expected_role=role, liveness=not args.not_live, record=lambda: None
        )
        if issues:
            print(role, *issues, file=sys.stderr)
            return 3
    (args.directory / "successful").write_text(args.path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
