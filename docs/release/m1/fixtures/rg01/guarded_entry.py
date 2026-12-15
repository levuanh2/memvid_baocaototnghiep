"""Candidate entrypoint prototype; no application or Compose wiring in this tree."""
from collections.abc import Mapping
import os
import re
import sys

from posture import assess


def _positive(env: Mapping[str, str], name: str, default: str, limit: int) -> str:
    raw = env.get(name, default)
    if not re.fullmatch(r"[0-9]{1,6}", raw) or not 1 <= int(raw) <= limit:
        raise ValueError("INVALID_" + name)
    return str(int(raw))


def plan_entry(env: Mapping[str, str], role: str, python: str) -> tuple[str, ...]:
    issues = assess(env, expected_role=role)
    if issues:
        raise ValueError(",".join(issues))
    if role == "mindmap-worker":
        return (python, "-m", "app.jobs.guided_worker")
    if role == "web":
        port = _positive(env, "PORT", "8080", 65535)
        threads = _positive(env, "GUNICORN_THREADS", "4", 256)
        timeout = _positive(env, "GUNICORN_TIMEOUT", "300", 3600)
        return (python, "-m", "gunicorn", "-w", "1", "-k", "gthread", "--threads",
                threads, "-b", "0.0.0.0:" + port, "--timeout", timeout, "app.main:app")
    raise ValueError("ROLE_UNVERIFIED")


def main(argv=None, env=None, execute=None):
    argv = sys.argv[1:] if argv is None else argv
    env = dict(os.environ if env is None else env)
    if len(argv) != 1:
        print("ROLE_UNVERIFIED", file=sys.stderr)
        return 2
    try:
        command = plan_entry(env, argv[0], sys.executable)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    if execute is None:
        execute = os.execve
    execute(command[0], command, env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
