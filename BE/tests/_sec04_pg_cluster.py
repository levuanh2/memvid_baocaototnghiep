"""Throwaway local PostgreSQL cluster for the SEC-04 cases (test-only, stdlib).

`initdb` in a temporary directory, Unix socket only (no TCP), trust auth for the local
user, removed afterwards. It never touches TEST_DATABASE_URL or any other database.
With `tcp=True` it also listens on 127.0.0.1 (trust auth, the initdb default for local
connections) so the application's own URL guard, which accepts only loopback or CI hosts,
can reach it.
"""
from __future__ import annotations

import glob
import os
import shutil
import socket
import subprocess
import tempfile


def bindir():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True):
        if os.path.exists(os.path.join(d, "initdb")) and os.path.exists(os.path.join(d, "pg_ctl")):
            return d
    return None


def available():
    return bindir() is not None and shutil.which("psql") is not None


def _as_pg(cmd):
    # initdb refuses to run as root; when the suite runs as root, use the postgres user.
    if os.geteuid() == 0:
        return ["runuser", "-u", "postgres", "--"] + cmd
    return cmd


def psql_cmd(conn):
    return ["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-h", conn["host"],
            "-p", conn["port"], "-U", "postgres", "-d", "postgres"]


def psql_once(conn, sql):
    return subprocess.run(psql_cmd(conn), input=sql, text=True, check=True,
                          capture_output=True).stdout.strip()


class Cluster:
    def __init__(self, tcp: bool = False):
        self.bin = bindir()
        self.root = tempfile.mkdtemp(prefix="sec04pg-")
        self.data = os.path.join(self.root, "data")
        os.chmod(self.root, 0o755)
        if os.geteuid() == 0:
            shutil.chown(self.root, "postgres", "postgres")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        subprocess.run(_as_pg([os.path.join(self.bin, "initdb"), "-D", self.data, "-U", "postgres",
                               "--auth=trust", "-E", "UTF8", "--no-instructions"]),
                       check=True, capture_output=True)
        listen = "127.0.0.1" if tcp else ""
        opts = (f"-c listen_addresses='{listen}' -c unix_socket_directories='{self.root}' "
                f"-p {port} -c fsync=off")
        subprocess.run(_as_pg([os.path.join(self.bin, "pg_ctl"), "-D", self.data, "-o", opts, "-w",
                               "-t", "60", "-l", os.path.join(self.root, "log"), "start"]),
                       check=True, capture_output=True)
        self.conn = {"host": self.root, "port": str(port)}
        self.port = port

    def create_database(self, name):
        psql_once(self.conn, f'CREATE DATABASE "{name}";')

    def version(self):
        return psql_once(self.conn, "SHOW server_version;")

    def stop(self):
        subprocess.run(_as_pg([os.path.join(self.bin, "pg_ctl"), "-D", self.data, "-m", "immediate",
                               "stop"]), capture_output=True)
        shutil.rmtree(self.root, ignore_errors=True)
