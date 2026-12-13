"""Run synthetic local services and pytest inside a no-egress Linux network namespace.

Requires pgserver and redislite binaries installed beforehand. This script never
loads a project .env or inherits credentials. It does not alter repository tests.
"""
import argparse
import fcntl
import importlib.util
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def namespace_setup(args):
    # A fresh network namespace has no external interface or route. Enable only lo.
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        fcntl.ioctl(sock.fileno(), 0x8914, struct.pack("16sH14s", b"lo", 0x1 | 0x8, b""))
    finally:
        sock.close()
    if len(Path("/proc/net/route").read_text().splitlines()) != 1:
        raise RuntimeError("network namespace unexpectedly contains an external route")
    # Postgres refuses uid 0. Nested user mapping preserves the no-egress netns.
    return subprocess.call(["unshare", "-U", "--map-user=1000", "--map-group=1000",
                            sys.executable, __file__, "--inner", "--worktree", str(args.worktree),
                            "--output", str(args.output)])


def inner(args):
    if os.geteuid() == 0:
        raise RuntimeError("database must run as a non-root test user")
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    # Prove an external TEST-NET destination is unreachable without sending data.
    with socket.socket() as probe:
        probe.settimeout(.1)
        try:
            probe.connect(("192.0.2.1", 443))
        except OSError as exc:
            egress_error = exc.errno
        else:
            raise RuntimeError("unexpected external connectivity")
    pg = Path(importlib.util.find_spec("pgserver").origin).parent / "pginstall" / "bin"
    redis_bin = Path(importlib.util.find_spec("redislite").origin).parent / "bin" / "redis-server"
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="codex-synthetic-services-") as temporary:
        task_dir = Path(temporary)
        env = {
            "PATH": f"{Path(sys.executable).parent}:{pg}:/usr/bin:/bin",
            "LC_ALL": "C.UTF-8", "SKIP_DOTENV": "1", "SKIP_MODEL_LOAD": "1",
            "MEMVID_DISABLE_LC_DEFAULTS": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
            "PGPASSFILE": str(task_dir / "synthetic.pgpass"),
            "TEST_DATABASE_URL": "postgresql://postgres:synthetic@127.0.0.1:55432/studymap_test",
            "REDIS_URL": "redis://127.0.0.1:56379/0", "OLLAMA_HOST": "http://127.0.0.1:11434",
            "TMPDIR": str(task_dir), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
            "GEMINI_API_KEY": "", "GROQ_API_KEY": "", "FPT_AI_API_KEY": "",
            "FPT_AI_EMBEDDING_MODEL": "", "COHERE_API_KEY": "", "SUPABASE_URL": "",
            "SUPABASE_SECRET_KEY": "", "LLM_GATEWAY_ADDR": "", "QUEUE_ENABLED": "",
        }
        # No DATABASE_URL at all: the E2E harness deliberately uses setdefault.
        # SKIP_DOTENV and the fresh env prevent any production URL from being loaded.
        (task_dir / "synthetic.pgpass").touch(mode=0o600)
        data = task_dir / "pgdata"
        postgres = redis = None
        with (args.output / "services.log").open("w") as log:
            subprocess.run([str(pg / "initdb"), "-D", str(data), "-U", "postgres", "-A", "trust", "--no-locale", "--encoding=UTF8"],
                           env=env, stdout=log, stderr=log, check=True)
            try:
                postgres = subprocess.Popen([str(pg / "postgres"), "-D", str(data), "-h", "127.0.0.1",
                                             "-p", "55432", "-k", ""], env=env, stdout=log, stderr=log)
                redis = subprocess.Popen([str(redis_bin), "--bind", "127.0.0.1", "--port", "56379",
                                          "--save", "", "--appendonly", "no", "--dir", str(task_dir)],
                                         env=env, stdout=log, stderr=log)
                for _ in range(100):
                    result = subprocess.run([str(pg / "pg_isready"), "-h", "127.0.0.1", "-p", "55432"],
                                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if result.returncode == 0:
                        break
                    time.sleep(.05)
                else:
                    raise RuntimeError("synthetic PostgreSQL startup failed")
                subprocess.run([str(pg / "createdb"), "-h", "127.0.0.1", "-p", "55432", "-U", "postgres", "studymap_test"], env=env, check=True)
                proof = {"egress_probe_errno": egress_error, "external_ipv4_routes": 0,
                         "namespace": os.readlink("/proc/self/ns/net"), "uid": os.geteuid(),
                         "ambient_environment_inherited": False, "dotenv": "disabled",
                         "postgres": "16.2, synthetic local studymap_test", "redis": "synthetic local port 56379"}
                (args.output / "isolation-proof.json").write_text(json.dumps(proof, indent=2))
                be = args.worktree / "BE"
                with (args.output / "setup.log").open("w") as setup:
                    for command in ([sys.executable, "scripts/build_proto.py"],
                                    [sys.executable, "-m", "scripts.setup_test_db"]):
                        subprocess.run(command, cwd=be, env=env, stdout=setup, stderr=setup, check=True)
                with (args.output / "pytest.log").open("w") as output:
                    rc = subprocess.call([sys.executable, "-m", "pytest", "-q", "--timeout=60",
                                          "--timeout-method=thread", "--junitxml=" + str(args.output / "junit.xml")],
                                         cwd=be, env=env, stdout=output, stderr=output)
                (args.output / "exit-code.json").write_text(json.dumps({"pytest_exit_code": rc}))
                return rc
            finally:
                for process in (redis, postgres):
                    if process is not None:
                        process.terminate()
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--namespace", action="store_true")
    parser.add_argument("--inner", action="store_true")
    args = parser.parse_args()
    args.worktree = args.worktree.resolve()
    args.output = args.output.resolve()
    if args.inner:
        raise SystemExit(inner(args))
    if args.namespace:
        raise SystemExit(namespace_setup(args))
    raise SystemExit(subprocess.call(["unshare", "-Urn", sys.executable, __file__, "--namespace",
                                     "--worktree", str(args.worktree), "--output", str(args.output)], env={"PATH": "/usr/bin:/bin"}))
