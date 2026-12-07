#!/usr/bin/env python3
"""Pre-migration backup gate (V9.5 Phase D). deploy.sh runs `check` before any migration.

    python3 scripts/backup_gate.py record --project-ref <ref> --release-sha <sha> \
        --pg-report <studymap-production-...json> --pg-dump <...dump> \
        --storage-run <storage-<ref>-...> --ec2-archive <memvid-data-...tar.gz> --out <manifest>
    python3 scripts/backup_gate.py check --manifest <manifest> --env-file <deploy env> \
        --release-sha <sha> [--max-age-hours 24]

`check` refuses (exit 1) unless the manifest names THIS project (ref in SUPABASE_URL of the
deploy env), THIS release SHA, was recorded within --max-age-hours, and every artifact it names
is present, newer than the window start and intact:
  * PostgreSQL: a pg_restore_drill dump-only report of the production label with result PASS,
    whose dump file exists and hashes to the recorded sha256;
  * Storage: a complete storage_backup run (not .partial) of the same project ref;
  * EC2: a backup.sh archive whose .sha256 names it and matches.
There is no override flag: a failed gate means fix the backup and rerun the deploy.
Standard library only; prints no secret and no object name.

Content, not just labels (Codex V9.5 #255): the dump must be a PostgreSQL custom-format archive
(PGDMP) of the size the report states, taken from THIS project (report `source_ref`, which
pg_restore_drill derives from the host db.<ref>.supabase.co or the pooler user postgres.<ref>), with at least one table; the Storage run
must pass storage_backup's full verify and hold at least one object; the EC2 archive must read
to the end as tar.gz with safe member names. Every artifact and the report must be younger than
--max-age-hours, measured from now.

Signed provenance (V9.6, D16): `check` first verifies `<manifest>.sig`, an OpenSSH signature
(`ssh-keygen -Y sign -n studymap-backup-manifest`) by a key listed for the principal
`studymap-backup` in scripts/backup_signers. That file is committed, so adding a signer goes through
a reviewed PR, and deploy.sh refuses a working tree with local edits. With no signer configured,
no signature, a signature by another key, or a manifest changed after signing, the gate refuses.
The manifest (version 2) binds the content it names: the dump sha256, the sha256 of the Storage
run's manifest.jsonl and summary.json, and the EC2 archive sha256. A consistent replacement set
built on the host therefore needs the signing key, which never lives on the host.

Limit: the signer attests what they checked. The EC2 archive is produced on the host itself, so
its provenance is only as good as the host at the time of the backup.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import importlib.util
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from urllib.parse import urlsplit

SHA = re.compile(r"[0-9a-f]{40}")
REF = re.compile(r"[a-z]{20}")


class GateFailed(Exception):
    pass


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


REPO_ROOT = Path(__file__).resolve().parents[1]
SIGNERS = REPO_ROOT / "scripts" / "backup_signers"
PRINCIPAL = "studymap-backup"
NAMESPACE = "studymap-backup-manifest"


def verify_signature(data: bytes, sig: Path, signers: Path) -> None:
    """Refuse unless `sig` is a valid signature of exactly `data` by a configured signer."""
    keys = [line for line in signers.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")] if signers.is_file() else []
    if not keys:
        raise GateFailed(f"no backup signer is configured in {signers.name}")
    if not sig.is_file():
        raise GateFailed(f"backup manifest is not signed (no {sig.name})")
    try:
        res = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", PRINCIPAL,
                              "-n", NAMESPACE, "-s", str(sig)],
                             input=data, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise GateFailed("ssh-keygen could not run to verify the backup manifest signature") from None
    if res.returncode != 0:
        raise GateFailed("backup manifest signature is not valid for a configured signer")


def _storage_verify(run: Path) -> list:
    spec = importlib.util.spec_from_file_location(
        "storage_backup", REPO_ROOT / "BE" / "scripts" / "storage_backup.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.verify(run, quiet=True)


def _tar_ok(archive: Path) -> bool:
    try:
        # tarfile stops at the tar end blocks and never reads the gzip trailer, so a truncated
        # file can still list cleanly. Decompress to the end first: CRC and length are checked.
        with gzip.open(archive, "rb") as g:
            while g.read(1 << 20):
                pass
        with tarfile.open(archive, "r:gz") as t:
            names = []
            for m in t:  # reads to the end: gzip CRC and tar headers are checked
                names.append(m.name)
                # Same contract as scripts/restore.sh: plain files and directories only. A link
                # or device member passed here but was refused at restore (Codex V9.6 #255 P2).
                if not (m.isfile() or m.isdir()):
                    return False
                if m.isfile():
                    f = t.extractfile(m)
                    while f and f.read(1 << 20):
                        pass
    except (OSError, tarfile.TarError, EOFError):
        return False
    return bool(names) and not any(n.startswith("/") or ".." in Path(n).parts for n in names)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def env_ref(env_file: Path) -> str:
    url = ""
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("SUPABASE_URL="):
            url = line.split("=", 1)[1].strip().strip('"').strip("'")
    host = urlsplit(url).hostname or ""
    ref = host.split(".")[0] if host.endswith(".supabase.co") else ""
    if not REF.fullmatch(ref):
        raise GateFailed("deploy env has no Supabase project ref (SUPABASE_URL)")
    return ref


def record(a) -> dict:
    for name in ("pg_report", "pg_dump", "storage_run", "ec2_archive"):
        if not Path(getattr(a, name)).exists():
            raise GateFailed(f"--{name.replace('_', '-')} does not exist")
    run = Path(a.storage_run)
    m = {"version": 2, "project_ref": a.project_ref, "release_sha": a.release_sha,
         "created_utc": _now().strftime("%Y-%m-%dT%H:%M:%SZ"),
         "postgres": {"report": str(Path(a.pg_report).resolve()), "dump": str(Path(a.pg_dump).resolve()),
                      "sha256": _sha256(Path(a.pg_dump))},
         "storage": {"run": str(run.resolve()),
                     "manifest_sha256": _sha256_if_file(run / "manifest.jsonl"),
                     "summary_sha256": _sha256_if_file(run / "summary.json")},
         "ec2": {"archive": str(Path(a.ec2_archive).resolve()), "sha256": _sha256(Path(a.ec2_archive))}}
    problems = check_manifest(m, a.project_ref, a.release_sha, 24)
    if problems:
        raise GateFailed("; ".join(problems))
    with open(a.out, "x", encoding="utf-8") as f:
        json.dump(m, f, indent=2)
    return m


def _sha256_if_file(p: Path):
    return _sha256(p) if p.is_file() else None


def _fresh(p: Path, start: dt.datetime, label: str, out: list) -> None:
    mtime = dt.datetime.fromtimestamp(p.stat().st_mtime, dt.timezone.utc)
    if mtime < start:
        out.append(f"{label} is older than the backup window")
    if mtime > _now() + dt.timedelta(minutes=5):
        out.append(f"{label} has a modification time in the future")


def check_manifest(m: dict, ref: str, release_sha: str, max_age_hours: float) -> list[str]:
    out: list[str] = []
    if m.get("version") != 2:
        return ["manifest version is not 2 (re-record it with this gate)"]
    if not SHA.fullmatch(release_sha or ""):
        return ["release SHA must be the full 40-hex commit"]
    if m.get("project_ref") != ref:
        out.append("manifest is for another project")
    if m.get("release_sha") != release_sha:
        out.append("manifest is for another release SHA")
    try:
        created = dt.datetime.strptime(m["created_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except (KeyError, TypeError, ValueError):
        return out + ["manifest has no valid created_utc"]
    now = _now()
    if created > now + dt.timedelta(minutes=5):
        out.append("manifest is dated in the future")
    if now - created > dt.timedelta(hours=max_age_hours):
        out.append(f"manifest is older than {max_age_hours} h")
    start = now - dt.timedelta(hours=max_age_hours)

    pg = m.get("postgres") or {}
    report, dump = Path(pg.get("report") or "/nonexistent"), Path(pg.get("dump") or "/nonexistent")
    if not report.is_file() or not dump.is_file():
        out.append("PostgreSQL report or dump is missing")
    else:
        try:
            r = json.loads(report.read_text(encoding="utf-8"))
        except ValueError:
            r = {}
        if r.get("mode") != "dump" or r.get("source_label") != "production" or r.get("result") != "PASS":
            out.append("PostgreSQL report is not a PASSing production dump")
        if r.get("dump_file") != dump.name:
            out.append("PostgreSQL report names another dump file")
        if r.get("source_ref") != ref:  # written by pg_restore_drill.source_ref()
            out.append("PostgreSQL dump was not taken from this project")
        if not isinstance(r.get("tables"), int) or r["tables"] < 1:
            out.append("PostgreSQL report lists no tables")
        with dump.open("rb") as f:
            if f.read(5) != b"PGDMP":
                out.append("PostgreSQL dump is not a pg_dump custom-format archive")
        if r.get("dump_bytes") != dump.stat().st_size:
            out.append("PostgreSQL dump size differs from its report")
        _fresh(report, start, "PostgreSQL report", out)
        digest = _sha256(dump)
        if digest != pg.get("sha256") or digest != r.get("dump_sha256"):
            out.append("PostgreSQL dump does not match its recorded checksum")
        _fresh(dump, start, "PostgreSQL dump", out)

    run = Path((m.get("storage") or {}).get("run") or "/nonexistent")
    summary = run / "summary.json"
    if run.name.endswith(".partial") or not summary.is_file() or not (run / "manifest.jsonl").is_file():
        out.append("Storage backup is missing or unfinished")
    else:
        try:
            s = json.loads(summary.read_text(encoding="utf-8"))
        except ValueError:
            s = {}
        if s.get("status") != "complete" or s.get("project_ref") != ref:
            out.append("Storage backup is not a complete backup of this project")
        st = m.get("storage") or {}
        if (st.get("manifest_sha256") != _sha256(run / "manifest.jsonl")
                or st.get("summary_sha256") != _sha256(summary)):
            out.append("Storage backup differs from the one recorded in the manifest")
        if not isinstance(s.get("stored"), int) or s["stored"] < 1:
            out.append("Storage backup holds no objects")
        try:
            if _storage_verify(run):
                out.append("Storage backup fails verification")
        except Exception:  # noqa: BLE001 - any failure to verify is a refusal
            out.append("Storage backup could not be verified")
        _fresh(summary, start, "Storage backup", out)

    archive = Path((m.get("ec2") or {}).get("archive") or "/nonexistent")
    side = archive.with_name(archive.name + ".sha256")
    if not archive.is_file() or not side.is_file():
        out.append("EC2 archive or its .sha256 is missing")
    else:
        parts = side.read_text(encoding="utf-8").split()
        digest = _sha256(archive)
        if len(parts) != 2 or parts[1].lstrip("*") != archive.name or parts[0] != digest:
            out.append("EC2 archive does not match its .sha256")
        elif not _tar_ok(archive):
            out.append("EC2 archive is not a readable tar.gz of plain files with safe member names")
        if (m.get("ec2") or {}).get("sha256") != digest:
            out.append("EC2 archive differs from the one recorded in the manifest")
        _fresh(archive, start, "EC2 archive", out)
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    for name in ("--project-ref", "--release-sha", "--pg-report", "--pg-dump", "--storage-run",
                 "--ec2-archive", "--out"):
        r.add_argument(name, required=True)
    c = sub.add_parser("check")
    c.add_argument("--manifest", required=True)
    c.add_argument("--env-file", required=True)
    c.add_argument("--release-sha", required=True)
    c.add_argument("--max-age-hours", type=float, default=24.0)
    a = p.parse_args(argv)
    try:
        if a.cmd == "record":
            record(a)
            print(f"[backup-gate] recorded {a.out}")
            return 0
        ref = env_ref(Path(a.env_file))
        mpath = Path(a.manifest)
        if not mpath.is_file():
            raise GateFailed(f"no backup manifest at {mpath}")
        data = mpath.read_bytes()  # the bytes verified are the bytes parsed
        # No CLI override of the signer file or signature path (Codex V9.6 #264 P3): the
        # committed signers and the adjacent .sig are the only trust anchor.
        verify_signature(data, Path(f"{mpath}.sig"), SIGNERS)
        try:
            m = json.loads(data.decode("utf-8"))
        except ValueError:
            raise GateFailed("backup manifest is not valid JSON") from None
        problems = check_manifest(m, ref, a.release_sha, a.max_age_hours)
        if problems:
            raise GateFailed("; ".join(problems))
        print("[backup-gate] PASS: fresh, intact backup of this project for this release")
        return 0
    except (GateFailed, OSError) as e:
        print(f"[backup-gate] REFUSED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
