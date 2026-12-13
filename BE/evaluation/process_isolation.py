"""Launch one offline evaluation in a worker without the serving environment."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from evaluation.preflight import PreflightError
from evaluation.status import RunStatus, write_status

DEFAULT_TIMEOUT = 7200.0
WORKER_COMPLETION = ".worker-completion.json"
_AGGREGATES = ("aggregate.json", "aggregate_metrics.json")
# No application settings, Python search path, credentials, or service endpoints.
_OS_KEYS = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT", "WINDIR")


class InvalidRunError(RuntimeError):
    """An adapter error makes the whole run ineligible for official metrics."""


class EvaluationWorkerError(RuntimeError):
    """The worker failed before producing a complete run."""


def _local_ollama(host: str) -> str:
    if not host:
        return "http://127.0.0.1:11434"
    try:
        parsed = urlsplit(host)
        port = parsed.port
        if (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "::1", "localhost")
                and parsed.username is None and parsed.password is None
                and parsed.path in ("", "/") and not parsed.query and not parsed.fragment
                and port != 0):
            # Use a literal address. Do not depend on the host's DNS or resolver config.
            address = "[::1]" if parsed.hostname == "::1" else "127.0.0.1"
            return f"http://{address}:{port or 11434}"
    except ValueError:
        pass
    raise PreflightError("NOT_RUN", "evaluation requires a loopback HTTP Ollama endpoint")


def worker_environment(workdir: Path, seed: int) -> dict[str, str]:
    """Build an allowlisted env from scratch. Never amend a copy of os.environ."""
    env = {name: os.environ[name] for name in _OS_KEYS if name in os.environ}
    cache_base = Path(os.getenv("HF_HOME") or (
        Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache") / "huggingface"))
    model_cache = Path(os.getenv("HF_HUB_CACHE") or cache_base / "hub").resolve()
    for child in ("home", "data", "tmp", "output"):
        (workdir / child).mkdir()
    env.update({
        # -P stops the caller's current directory from being prepended to sys.path.
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        "PYTHONHASHSEED": str(seed),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
        "HOME": str(workdir / "home"),
        "USERPROFILE": str(workdir / "home"),
        "XDG_CACHE_HOME": str(workdir / "home" / ".cache"),
        "TMPDIR": str(workdir / "tmp"),
        "TEMP": str(workdir / "tmp"),
        "TMP": str(workdir / "tmp"),
        "DATA_DIR": str(workdir / "data"),
        "EVAL_WORKER_OUTPUT": str(workdir / "output"),
        "SKIP_DOTENV": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "HF_HUB_CACHE": str(model_cache),
        "HF_HUB_OFFLINE": "1",
        "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "OLLAMA_HOST": _local_ollama(os.getenv("OLLAMA_HOST", "").strip()),
    })
    return env


def _terminate_worker(process: subprocess.Popen) -> None:
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif process.poll() is None:
        process.kill()
    process.wait()


def _wait_worker(request: dict, env: dict[str, str], timeout: float) -> int:
    with subprocess.Popen(
        [sys.executable, "-s", "-P", "-m", "evaluation._worker"],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", start_new_session=os.name == "posix",
    ) as process:
        try:
            process.communicate(json.dumps(request), timeout=timeout)
        except BaseException:
            _terminate_worker(process)
            raise
        return process.returncode


def _status(run_dir: Path) -> dict:
    try:
        outcome = json.loads((run_dir / "run_status.json").read_text(encoding="utf-8"))
        return outcome if isinstance(outcome, dict) else {}
    except (OSError, ValueError):
        return {}


def _fail(run_dir: Path, reason: str) -> None:
    # A failure between aggregate renames and the commit marker is not official.
    for name in _AGGREGATES:
        (run_dir / name).unlink(missing_ok=True)
    write_status(run_dir, RunStatus.FAILED, reason=reason)


def run_isolated(run_dir: Path, request: dict, *, seed: int, timeout: float) -> None:
    """Only the supervisor may publish SUCCESS, after a clean exit and completion record."""
    try:
        with TemporaryDirectory(prefix=".runtime-", dir=run_dir) as tmp:
            env = worker_environment(Path(tmp), seed)
            rc = _wait_worker(request, env, timeout)
            if rc == 0:
                count = _promote_outputs(run_dir, Path(env["EVAL_WORKER_OUTPUT"]))
        if rc == 0:
            write_status(run_dir, RunStatus.SUCCESS, n_questions=count, n_completed=count)
            return
    except PreflightError as exc:
        write_status(run_dir, RunStatus(exc.status), reason=str(exc))
        raise
    except subprocess.TimeoutExpired as exc:
        _fail(run_dir, "evaluation worker timed out")
        raise EvaluationWorkerError("evaluation worker timed out") from exc
    except KeyboardInterrupt:
        _fail(run_dir, "evaluation cancelled")
        raise
    except OSError as exc:
        _fail(run_dir, "evaluation worker could not be started or cleaned up")
        raise EvaluationWorkerError("evaluation worker infrastructure failed") from exc

    outcome = _status(run_dir)
    status = outcome.get("status")
    if (rc == 2 and status in (RunStatus.NOT_RUN, RunStatus.INVALID)
            or rc == 4 and status == RunStatus.INVALID):
        reason = outcome.get("reason", "evaluation invalid")
        if rc == 4:
            raise InvalidRunError(reason)
        raise PreflightError(status, reason)
    if not (rc == 3 and status in (RunStatus.PARTIAL, RunStatus.FAILED)):
        _fail(run_dir, f"evaluation worker exited without completion (code {rc})")
    raise EvaluationWorkerError("evaluation worker failed; see run_status.json")


def _promote_outputs(run_dir: Path, staged: Path) -> int:
    """Promote complete files. An atomic SUCCESS status commits the group to readers."""
    try:
        completion = json.loads((staged / WORKER_COMPLETION).read_text(encoding="utf-8"))
        count = completion["n_questions"]
        if (type(count) is not int or count < 0 or completion["n_completed"] != count
                or not all((staged / name).is_file() for name in _AGGREGATES)):
            raise ValueError("incomplete worker output")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        _fail(run_dir, "evaluation worker did not produce a complete outcome")
        raise EvaluationWorkerError("evaluation worker did not produce a complete outcome") from exc

    for name in _AGGREGATES:
        (staged / name).replace(run_dir / name)
    return count
