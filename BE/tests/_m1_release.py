"""Shared helpers for the M1 release-safety rehearsals (test-only, standard library only).

Every helper works on throwaway paths under a pytest ``tmp_path``: a synthetic EC2 data
directory, a docker shim that only logs its arguments, and a loopback PostgreSQL cluster
made with ``initdb``. Nothing here reads a deploy env file, a production path or a real
credential. ``scripts/backup.sh`` and ``scripts/restore.sh`` run unchanged; only their
``MEMVID_*`` path overrides point them at the throwaway tree.

``require`` mirrors the SEC-04 lane guard: locally a missing dependency skips the module,
on GitHub Actions it fails, so a green CI run means every rehearsal case actually ran.
"""
from __future__ import annotations

import os
import shutil
import socket
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"
PRODUCTION_PREFIX = "/opt/memvid"


def require(ok: bool, reason: str) -> None:
    if ok:
        return
    if os.environ.get("GITHUB_ACTIONS") == "true":
        pytest.fail(f"M1 rehearsal lane cannot run in CI: {reason}", pytrace=False)
    pytest.skip(reason, allow_module_level=True)


# --- EC2 data directory (scripts/backup.sh, scripts/restore.sh) ----------------------

@dataclass
class DataHost:
    """A throwaway stand-in for /opt/memvid: data dir, backup dir, lock, env, docker shim."""

    root: Path

    @property
    def data(self) -> Path:
        return self.root / "opt" / "data"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def docker_log(self) -> Path:
        return self.root / "docker.log"

    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("MEMVID_")}
        env.update({
            "PATH": f"{self.root / 'bin'}{os.pathsep}{env.get('PATH', '')}",
            "MEMVID_ENV_FILE": str(self.root / "deploy.env"),
            "MEMVID_DATA_DIR": str(self.data),
            "MEMVID_BACKUP_DIR": str(self.backups),
            "MEMVID_LOCK_FILE": str(self.root / "deploy.lock"),
        })
        for value in (env["MEMVID_ENV_FILE"], env["MEMVID_DATA_DIR"], env["MEMVID_BACKUP_DIR"],
                      env["MEMVID_LOCK_FILE"]):
            assert not value.startswith(PRODUCTION_PREFIX), value
        return env

    def run(self, script: str, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(SCRIPTS / script), *args], env=self.env(),
                              capture_output=True, text=True, timeout=timeout, check=False)

    def latest_archive(self) -> Path:
        archives = sorted(self.backups.glob("memvid-data-*.tar.gz"), key=lambda p: p.stat().st_mtime)
        assert archives, "backup.sh published no archive"
        return archives[-1]


def make_data_host(tmp_path: Path) -> DataHost:
    require(shutil.which("bash") is not None, "bash is not installed")
    require(shutil.which("flock") is not None, "flock (util-linux) is not installed")
    host = DataHost(tmp_path / "host")
    (host.root / "bin").mkdir(parents=True)
    host.backups.mkdir(parents=True)
    (host.root / "deploy.env").write_text("", encoding="utf-8")
    shim = host.root / "bin" / "docker"
    # Logs every docker call; never starts or stops anything (no real Docker).
    shim.write_text(f'#!/usr/bin/env bash\nprintf "%s\\n" "$*" >>"{host.docker_log}"\n',
                    encoding="utf-8")
    shim.chmod(0o755)
    for d in ("index", "memory", "input_docs"):
        (host.data / d).mkdir(parents=True)
    return host


def sqlite_rows(path: Path, sql: str, params: tuple = ()) -> list:
    con = sqlite3.connect(path)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def sqlite_integrity(path: Path) -> str:
    return sqlite_rows(path, "PRAGMA integrity_check")[0][0]


# --- loopback PostgreSQL cluster ---------------------------------------------------------

def pg_bin_dir() -> Optional[Path]:
    """Directory holding initdb/pg_ctl, or None. Checks PATH, then Debian/Ubuntu layouts."""
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    for base in sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True):
        if (base / "initdb").exists() and (base / "pg_ctl").exists():
            return base
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class PgCluster:
    """A throwaway cluster on 127.0.0.1 (trust auth, loopback only, no real data)."""

    bin: Path
    datadir: Path
    port: int

    def url(self, db: str) -> str:
        return f"postgresql://postgres@127.0.0.1:{self.port}/{db}"

    def tool(self, name: str) -> str:
        return str(self.bin / name)

    def psql(self, db: str, sql: str) -> str:
        res = subprocess.run([self.tool("psql"), "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1",
                              "-h", "127.0.0.1", "-p", str(self.port), "-U", "postgres", "-d", db,
                              "-c", sql], capture_output=True, text=True, timeout=60, check=False)
        if res.returncode != 0:
            raise AssertionError(f"psql failed: {res.stderr.strip()}")
        return res.stdout.strip()

    def stop(self) -> None:
        subprocess.run([self.tool("pg_ctl"), "-D", str(self.datadir), "-m", "immediate", "stop"],
                       capture_output=True, timeout=60, check=False)


def start_pg_cluster(tmp_path: Path) -> PgCluster:
    bin_dir = pg_bin_dir()
    require(bin_dir is not None, "PostgreSQL server binaries (initdb, pg_ctl) are not installed")
    if os.geteuid() == 0:
        pytest.skip("initdb refuses to run as root; run the rehearsal as a normal user")
    datadir = tmp_path / "pg"
    res = subprocess.run([str(bin_dir / "initdb"), "-D", str(datadir), "-U", "postgres",
                          "--auth=trust", "--no-sync", "-E", "UTF8"],
                         capture_output=True, text=True, timeout=120, check=False)
    assert res.returncode == 0, res.stderr
    port = _free_port()
    sock = tmp_path / "pgsock"
    sock.mkdir()
    opts = f"-c listen_addresses=127.0.0.1 -p {port} -k {sock} -c fsync=off"
    res = subprocess.run([str(bin_dir / "pg_ctl"), "-D", str(datadir), "-o", opts, "-w", "-t", "60",
                          "-l", str(tmp_path / "pg.log"), "start"],
                         capture_output=True, text=True, timeout=90, check=False)
    assert res.returncode == 0, res.stderr + (tmp_path / "pg.log").read_text(errors="replace")
    cluster = PgCluster(bin_dir, datadir, port)
    deadline = time.monotonic() + 30
    while True:
        try:
            cluster.psql("postgres", "SELECT 1")
            return cluster
        except AssertionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)
