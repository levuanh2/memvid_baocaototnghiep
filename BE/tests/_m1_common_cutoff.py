"""M1 common-cutoff restore: store fingerprints and the admission gate (test-only).

One cutoff is declared for every store while no writer runs. Each store's capture carries a
receipt with that cutoff's id, the archive's SHA-256 and the store's fingerprint at the end of
its capture. Admission is decided from raw observations only, in two phases:

1. Receipts, before anything is restored. Every required store has a receipt, every receipt
   names this cutoff, its archive still has the recorded SHA-256, and the store did not move
   between the cutoff and the end of its capture. Any failure here refuses admission and
   nothing is restored.
2. Restored targets. Each fresh target's fingerprint equals the cutoff's, and the app's own
   routes, with a normal bearer token, read marker A and not marker B; without the token they
   answer 401.

Only an admitted re-entry writes a ledger line. Fingerprints are content fingerprints: the
PostgreSQL one hashes every row of every table in ``public``; the data-directory one hashes
the logical dump of each SQLite file (``-wal``/``-shm``/``-journal`` side files are skipped,
their committed rows are in the dump) and the bytes of every other file. Standard library
only; nothing here reads a production path or a credential.
"""
from __future__ import annotations

import hashlib
import sqlite3
import tarfile
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Mapping, Optional

REQUIRED_STORES = ("postgres", "data_dir", "object_standin")
READ_ROUTES = ("documents", "jobs", "conversations")
SQLITE_SIDE_SUFFIXES = ("-wal", "-shm", "-journal")

# Each scenario of the live rehearsal and the exact reasons it must be refused for.
EXPECTED = {
    "common_cutoff_admitted": [],
    "neg_missing_receipt": ["receipt_missing:object_standin"],
    "neg_stale_archive": ["cutoff_mismatch:data_dir"],
    "neg_write_during_capture": ["capture_moved:postgres"],
    "neg_archive_changed": ["archive_changed:object_standin"],
    "neg_write_after_restore": ["b_absent:conversations", "b_absent:documents", "b_absent:jobs",
                                "restored_not_at_cutoff:data_dir",
                                "restored_not_at_cutoff:postgres"],
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def _combine(parts: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(parts)).encode("utf-8")).hexdigest()


# --- fingerprints ---------------------------------------------------------------------

def pg_fingerprint(psql: Callable[[str, str], str], db: str) -> str:
    """Every row of every base table in ``public``, by table. ``psql(db, sql)`` returns text."""
    tables = psql(db, "SELECT table_name FROM information_schema.tables "
                      "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
                      "ORDER BY table_name").splitlines()
    assert tables, f"no tables in {db}"
    parts = []
    for t in tables:
        digest = psql(db, f"SELECT md5(coalesce(string_agg(r::text, E'\\n' ORDER BY r::text), '')) "
                          f'FROM public."{t}" r')
        parts.append(f"{t}:{digest}")
    return _combine(parts)


def _sqlite_dump_digest(path: Path) -> str:
    # A zero-byte placeholder (the checkpoints bind-mount file) and the empty database the
    # backup API writes for it have the same logical dump: no tables, no rows.
    con = sqlite3.connect(path)
    try:
        return hashlib.sha256("\n".join(con.iterdump()).encode("utf-8")).hexdigest()
    finally:
        con.close()


def dir_fingerprint(root: Path) -> str:
    parts = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name.endswith(SQLITE_SIDE_SUFFIXES):
            continue
        rel = p.relative_to(root).as_posix()
        digest = _sqlite_dump_digest(p) if p.suffix == ".sqlite" else sha256_file(p)
        parts.append(f"{rel}:{digest}")
    return _combine(parts)


# --- object store stand-in --------------------------------------------------------------

def capture_dir(root: Path, archive: Path) -> None:
    """tar.gz of a local directory: the labelled stand-in for the Supabase bucket."""
    with tarfile.open(archive, "w:gz") as tf:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                tf.add(p, arcname=p.relative_to(root).as_posix(), recursive=False)


def restore_dir(archive: Path, target: Path) -> None:
    target.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(target, filter="data")


# --- the gate ----------------------------------------------------------------------------

def is_sha256(value: object) -> bool:
    """A full SHA-256 identity: 64 lowercase hex digits. Absent, None, blank or anything else
    is no identity, even when both sides of a comparison are the same non-identity."""
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def _cutoff_id(cutoff: Mapping) -> Optional[str]:
    cid = cutoff.get("cutoff_id") if isinstance(cutoff, Mapping) else None
    return cid if isinstance(cid, str) and cid.strip() else None


def _cutoff_fingerprint(cutoff: Mapping, store: str) -> Optional[str]:
    fps = cutoff.get("fingerprints") if isinstance(cutoff, Mapping) else None
    fp = fps.get(store) if isinstance(fps, Mapping) else None
    return fp if is_sha256(fp) else None


def receipt_failures(cutoff: Mapping, receipts: Mapping[str, Mapping],
                     archive_sha256_now: Mapping[str, Optional[str]]) -> List[str]:
    """Every identity is validated on both sides before it is compared (Personal Dot
    6367338569): a missing, null, blank or malformed value fails closed, never matches."""
    cid = _cutoff_id(cutoff)
    if cid is None:
        return ["cutoff_identity_invalid"]
    receipts = receipts if isinstance(receipts, Mapping) else {}
    now = archive_sha256_now if isinstance(archive_sha256_now, Mapping) else {}
    fails = []
    for store in REQUIRED_STORES:
        r = receipts.get(store)
        if not isinstance(r, Mapping) or r.get("store") != store:
            fails.append(f"receipt_missing:{store}")
            continue
        if r.get("cutoff_id") != cid:
            fails.append(f"cutoff_mismatch:{store}")
            continue
        cut_fp, got_fp = _cutoff_fingerprint(cutoff, store), r.get("fingerprint_after_capture")
        if cut_fp is None or not is_sha256(got_fp):
            fails.append(f"fingerprint_identity_invalid:{store}")
        elif got_fp != cut_fp:
            fails.append(f"capture_moved:{store}")
        recorded, observed = r.get("archive_sha256"), now.get(store)
        if not is_sha256(recorded):
            fails.append(f"archive_identity_invalid:{store}")
        elif not is_sha256(observed):
            fails.append(f"archive_observation_invalid:{store}")
        elif observed != recorded:
            fails.append(f"archive_changed:{store}")
    return fails


def read_failures(read: Optional[Mapping], a: str, b: str) -> List[str]:
    if not isinstance(read, Mapping):
        return ["read_missing"]
    fails = []
    docs = read.get("documents") or {}
    ids = docs.get("ids") if docs.get("status") == 200 else None
    if ids is None:
        fails.append("read_failed:documents")
    else:
        if a not in ids:
            fails.append("a_present:documents")
        if b in ids:
            fails.append("b_absent:documents")
    if read.get(f"job_{a}") != 200:
        fails.append("a_present:jobs")
    if read.get(f"job_{b}") != 404:
        fails.append("b_absent:jobs")
    conv_a, conv_b = read.get(f"conv_{a}") or {}, read.get(f"conv_{b}") or {}
    if conv_a.get("status") != 200 or not conv_a.get("n"):
        fails.append("a_present:conversations")
    if conv_b.get("status") != 200 or conv_b.get("n") != 0:
        fails.append("b_absent:conversations")
    if read.get("documents_anonymous") != 401:
        fails.append("anonymous_denied")
    return fails


def decide(cutoff: Mapping, receipts: Mapping[str, Mapping],
           archive_sha256_now: Mapping[str, Optional[str]],
           restored: Optional[Mapping[str, Optional[str]]],
           read: Optional[Mapping], a: str, b: str) -> Dict:
    """The verdict from raw observations. ``restored`` is None when nothing was restored."""
    fails = receipt_failures(cutoff, receipts, archive_sha256_now)
    if fails:
        return {"admitted": False, "phase": "receipts", "failures": sorted(fails),
                "restore_allowed": False}
    if restored is None:
        return {"admitted": False, "phase": "restore", "failures": ["not_restored"],
                "restore_allowed": True}
    for store in REQUIRED_STORES:
        got = restored.get(store) if isinstance(restored, Mapping) else None
        if not is_sha256(got) or got != _cutoff_fingerprint(cutoff, store):
            fails.append(f"restored_not_at_cutoff:{store}")
    fails += read_failures(read, a, b)
    return {"admitted": not fails, "phase": "restored", "failures": sorted(fails),
            "restore_allowed": True}
