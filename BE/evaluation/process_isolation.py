"""Launch one offline evaluation in a worker without the serving environment."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic, sleep
from urllib.parse import urlsplit

from evaluation.metrics import validate_retrieval_metric_version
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


def _peek_worker_exit(pid: int):
    # WNOWAIT pins the PID even after exit. Using Popen.poll(), wait(), or
    # communicate() here would reap the leader before its group can be signaled.
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)


def _wait_posix_group(process: subprocess.Popen, timeout: float) -> int:
    deadline = monotonic() + timeout
    try:
        while True:
            exited = _peek_worker_exit(process.pid)
            if exited is not None and exited.si_pid:
                break
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(process.args, timeout)
            sleep(min(0.02, remaining))
    finally:
        # The unreaped group leader still owns this process group ID; this
        # applies even when the leader exits normally or returns an error.
        # If an external SIGCHLD handler reaped it, do not signal a guessed ID.
        try:
            _peek_worker_exit(process.pid)
        except ChildProcessError:
            raise OSError("lost ownership of the evaluation worker before cleanup") from None
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # The group has no remaining signalable members.
        finally:
            process.wait()
    return process.returncode


def _wait_worker(request: dict, env: dict[str, str], timeout: float) -> int:
    posix = os.name == "posix"
    if posix and (
        not all(hasattr(os, name) for name in ("waitid", "P_PID", "WNOWAIT", "WEXITED", "WNOHANG"))
        or signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN
    ):
        raise OSError("owned process-group cleanup is unavailable on this host")
    # A file-backed stdin lets POSIX observe exit without using communicate(),
    # avoids pipe backpressure, and does not block on descendant-held streams.
    with TemporaryFile(mode="w+", encoding="utf-8", dir=env["TMPDIR"]) as payload:
        json.dump(request, payload)
        payload.seek(0)
        with subprocess.Popen(
            [sys.executable, "-s", "-P", "-m", "evaluation._worker"],
            env=env, stdin=payload, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=posix,
        ) as process:
            if posix:
                return _wait_posix_group(process, timeout)
            try:
                return process.wait(timeout=timeout)
            except BaseException:
                if process.poll() is None:
                    process.kill()
                process.wait()
                raise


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
        if (type(count) is not int or count < 0 or type(completion["n_completed"]) is not int
                or completion["n_completed"] != count
                or not all((staged / name).is_file() for name in _AGGREGATES)):
            raise ValueError("incomplete worker output")
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        version = validate_retrieval_metric_version(manifest["retrieval_metric_version"])
        for name in _AGGREGATES:
            payload = json.loads((staged / name).read_text(encoding="utf-8"))
            if payload["retrieval_metric_version"] != version:
                raise ValueError("aggregate metric version differs from manifest")
            if type(payload["n_queries"]) is not int or payload["n_queries"] != count:
                raise ValueError("aggregate count differs from completion record")
        row_count = 0
        with (run_dir / "retrieval.jsonl").open(encoding="utf-8") as retrieval:
            for row_count, line in enumerate(retrieval, start=1):
                if row_count > count or json.loads(line)["retrieval_metric_version"] != version:
                    raise ValueError("unexpected retrieval row count or metric version")
        if row_count != count:
            raise ValueError("incomplete retrieval rows")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        _fail(run_dir, "evaluation worker did not produce a complete outcome")
        raise EvaluationWorkerError("evaluation worker did not produce a complete outcome") from exc

    for name in _AGGREGATES:
        (staged / name).replace(run_dir / name)
    return count
