"""Supabase Storage backup / verify / restore-to-test (V9.5 Phase C).

    python -m scripts.storage_backup backup  --expect-ref <ref> --out <dir outside the repo>
    python -m scripts.storage_backup backup  --expect-ref <ref> --out <dir> --resume <run>.partial
    python -m scripts.storage_backup verify  <run dir>
    python -m scripts.storage_backup restore <run dir> --expect-ref <TEST ref> --deny-ref <PROD ref>

Source/target: SUPABASE_URL + SUPABASE_SECRET_KEY (+ SUPABASE_STORAGE_BUCKET, default
"documents"), the same variables the app uses. The project ref in SUPABASE_URL must equal
--expect-ref: a backup never reads, and a restore never writes, a project the operator did not
name.

Backup is read-only on the source. Each run writes a NEW directory `storage-<ref>-<utc>-<rand>`:
  objects/<sha256>     object bytes, content-addressed (no object names on disk)
  manifest.jsonl       PRIVATE (0600): key, size, sha256 per object; keys hold user ids
  summary.json         counts and bytes only: safe to paste into a report
While running the directory ends in `.partial`; it is renamed only after every listed object is
downloaded and re-hashed. A failed or interrupted run stays `.partial` (resume it with --resume)
and never replaces or touches an earlier complete backup. Console output never names an object.

Restore uploads with `x-upsert: false` into the TEST project only. --deny-ref must be the
project the backup came from (read from its summary.json, not trusted from the caller), the
target must be another project, the run must pass `verify` (complete, counts match, every key a
plain path), and the target bucket must be empty. Each key segment is percent-encoded so a key
can never reach another bucket or route. It never deletes anything.

Not a snapshot: Storage has no transaction, so an object written during the listing may be
missed. Pair with the PostgreSQL dump as described in docs/release/v9.5/BACKUP_RUNBOOK.md.
Encrypt the finished directory before it leaves the machine (runbook: tar | gpg --symmetric).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
PAGE = 1000
RETRIES = 3
CHUNK = 1 << 20


class Refused(Exception):
    """A safety rule refused the run before any read or write."""


def _session():
    import requests
    return requests.Session()


def project(env, expect_ref: str) -> tuple[str, str, str]:
    """(storage base URL, key, bucket) after checking the URL names exactly `expect_ref`."""
    url = (env.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = (env.get("SUPABASE_SECRET_KEY") or "").strip()
    if not url or not key:
        raise Refused("SUPABASE_URL and SUPABASE_SECRET_KEY are required")
    parts = urlsplit(url)
    host = parts.hostname or ""
    ref = host.split(".")[0] if host.endswith(".supabase.co") else ""
    if not expect_ref or ref != expect_ref:
        raise Refused("SUPABASE_URL is not the project named by --expect-ref")
    # The secret key travels in every request header: only the plain HTTPS project origin
    # (Codex V9.6 #254 P1: http:// passed the ref check and sent the key in cleartext).
    if (parts.scheme != "https" or parts.port not in (None, 443) or parts.username or parts.password
            or parts.path or parts.query or parts.fragment):
        raise Refused("SUPABASE_URL must be the plain https:// project origin")
    bucket = (env.get("SUPABASE_STORAGE_BUCKET") or "documents").strip() or "documents"
    return url + "/storage/v1", key, bucket


def object_url(base: str, bucket: str, name: str) -> str:
    """URL of one object. Every segment is checked and fully percent-encoded: a stored or
    tampered key such as `../other/x` must never be normalised into another bucket or route
    (Codex V9.5 #254 P1)."""
    parts = name.split("/")
    if not name or any(p in ("", ".", "..") or any(ord(c) < 32 for c in p) or "\\" in p
                       for p in parts):
        raise Refused("object key is not a plain path (empty, dot or control segment)")
    return f"{base}/object/{quote(bucket, safe='')}/" + "/".join(quote(p, safe="") for p in parts)


def _headers(key: str, extra=None) -> dict:
    h = {"Authorization": f"Bearer {key}", "apikey": key}
    h.update(extra or {})
    return h


def list_objects(s, base: str, key: str, bucket: str, prefix: str = "") -> list[dict]:
    """Every object under prefix: [{"key", "size"}], paginated, folders walked."""
    out, offset = [], 0
    while True:
        r = s.post(f"{base}/object/list/{bucket}", headers=_headers(key),
                   json={"prefix": prefix, "limit": PAGE, "offset": offset,
                         "sortBy": {"column": "name", "order": "asc"}}, timeout=60)
        if r.status_code != 200:
            raise RuntimeError(f"list failed: HTTP {r.status_code}")
        items = r.json() or []
        for it in items:
            name = f"{prefix}{it['name']}"
            if it.get("id") is None:
                out.extend(list_objects(s, base, key, bucket, f"{name}/"))
            else:
                out.append({"key": name, "size": (it.get("metadata") or {}).get("size"),
                            "updated": it.get("updated_at")})
        if len(items) < PAGE:
            return out
        offset += PAGE


def _download(s, base, key, bucket, obj, objects: Path) -> dict:
    """Stream one object to objects/<sha256>; verify size; retry; return its manifest row."""
    last = None
    for attempt in range(RETRIES):
        tmp = objects / f".tmp-{secrets.token_hex(8)}"
        try:
            h, n = hashlib.sha256(), 0
            with s.get(object_url(base, bucket, obj["key"]), headers=_headers(key),
                       stream=True, timeout=120) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"download failed: HTTP {r.status_code}")
                # 0600: the bytes are users' documents (Codex V9.6 #254 P1).
                with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    for block in r.iter_content(CHUNK):
                        h.update(block)
                        n += len(block)
                        f.write(block)
            if obj.get("size") is not None and n != obj["size"]:
                raise RuntimeError(f"size mismatch: got {n}, listing said {obj['size']}")
            digest = h.hexdigest()
            dest = objects / digest
            if dest.exists():
                tmp.unlink()  # same content already stored (dedup); never overwritten
            else:
                tmp.replace(dest)
            return {"key": obj["key"], "size": n, "sha256": digest, "updated": obj.get("updated")}
        except Exception as e:  # noqa: BLE001 - retried, then reported without the key
            last = e
            tmp.unlink(missing_ok=True)
            time.sleep(min(2 ** attempt, 8) * _SLEEP)
    raise RuntimeError(f"gave up after {RETRIES} attempts: {last}")


_SLEEP = 1.0  # tests set 0


def _outside_repo(out: Path) -> Path:
    out = out.resolve()
    if out == REPO_ROOT or REPO_ROOT in out.parents:
        raise Refused("--out is inside the repository; backups hold personal data")
    return out


def _private_dir(p: Path) -> None:
    """Backups hold users' documents unencrypted: no access for group or others."""
    if os.name == "posix" and p.stat().st_mode & 0o077:
        raise Refused(f"{p.name} is readable by other users; chmod 700 it first")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def read_manifest(run: Path) -> list[dict]:
    m = run / "manifest.jsonl"
    return [json.loads(line) for line in m.read_text(encoding="utf-8").splitlines() if line.strip()]


def backup(env, expect_ref: str, out: Path, resume: Path | None = None, s=None) -> Path:
    base, key, bucket = project(env, expect_ref)
    out = _outside_repo(out)
    s = s or _session()
    t0 = time.monotonic()
    if resume:
        run = resume.resolve()
        if run.parent != out or not run.name.endswith(".partial"):
            raise Refused("--resume must be an unfinished .partial run inside --out")
        # A resumed run must be of the same project and bucket (Codex V9.6 #254 P2, round 2):
        # run.json is written before the first object, so an interrupted run has it too. A run
        # without it is refused, never trusted on its name alone.
        ident = run / "run.json"
        try:
            old = json.loads(ident.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Refused("--resume run has no readable run.json; start a new run") from None
        if (old.get("project_ref"), old.get("bucket")) != (expect_ref, bucket):
            raise Refused("--resume run belongs to another project or bucket")
        _private_dir(out)
        _private_dir(run)
    else:
        out.mkdir(mode=0o700, parents=True, exist_ok=True)
        _private_dir(out)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        run = out / f"storage-{expect_ref}-{stamp}-{secrets.token_hex(4)}.partial"
        run.mkdir(mode=0o700)  # exclusive: never reuses a directory
        (run / "objects").mkdir(mode=0o700)
        fd = os.open(run / "run.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"project_ref": expect_ref, "bucket": bucket}, f)
    manifest = run / "manifest.jsonl"
    done = {}
    if manifest.exists():
        for row in read_manifest(run):
            if (run / "objects" / row["sha256"]).is_file():
                done[row["key"]] = row
    listed = list_objects(s, base, key, bucket)
    # A key listed twice means the listing changed under us: never call that run complete.
    failed = len(listed) - len({o["key"] for o in listed})
    for o in listed:
        try:
            object_url(base, bucket, o["key"])
        except Refused:
            failed += 1  # an unsafe key is counted, never fetched
    fd = os.open(manifest, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as mf:
        for obj in listed:
            prev = done.get(obj["key"])
            # Skip only an object proven unchanged: same size and same updated_at. An object
            # rewritten at the same size since the first run is fetched again.
            if (prev and obj.get("updated") is not None and prev.get("updated") == obj["updated"]
                    and obj.get("size") in (None, prev["size"])):
                continue
            try:
                object_url(base, bucket, obj["key"])
            except Refused:
                continue  # already counted as failed above
            try:
                row = _download(s, base, key, bucket, obj, run / "objects")
            except Exception:  # noqa: BLE001
                failed += 1
                continue
            mf.write(json.dumps(row, ensure_ascii=False) + "\n")
            mf.flush()
            done[obj["key"]] = row
    summary = {"project_ref": expect_ref, "bucket": bucket, "listed": len(listed),
               "stored": sum(1 for o in listed if o["key"] in done), "failed": failed,
               "bytes": sum(done[o["key"]]["size"] for o in listed if o["key"] in done),
               "seconds": round(time.monotonic() - t0, 2),
               "consistency": "not a snapshot: objects written during listing may be missed"}
    complete = failed == 0 and summary["stored"] == summary["listed"]
    summary["status"] = "complete" if complete else "partial"
    (run / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"[storage-backup] {summary['status']}: {summary['stored']}/{summary['listed']} objects, "
          f"{summary['bytes']} bytes, {failed} failed")
    if not complete:
        return run
    # Final manifest = exactly the listed keys, one row each (a resumed run may have appended a
    # newer row for an object that changed between runs).
    tmp = run / ".manifest.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        for o in listed:
            f.write(json.dumps(done[o["key"]], ensure_ascii=False) + "\n")
    tmp.replace(manifest)
    problems = verify(run, quiet=True, final=False)
    if problems:
        raise RuntimeError(f"verification failed on {len(problems)} objects; run left as .partial")
    final = run.with_name(run.name[: -len(".partial")])
    run.rename(final)  # unique name: cannot land on an earlier backup
    return final


def verify(run: Path, quiet: bool = False, final: bool = True) -> list[str]:
    """Problems (no object names): unfinished run, manifest/summary mismatch, unsafe keys,
    missing or altered objects. `final=False` only inside backup(), before the rename."""
    problems = []
    if final and run.name.endswith(".partial"):
        problems.append("run is unfinished (.partial)")
    try:
        summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        summary = {}
    rows = read_manifest(run) if (run / "manifest.jsonl").is_file() else []
    if summary.get("status") != "complete" or summary.get("failed") != 0:
        problems.append("summary does not say complete with 0 failed")
    if not (summary.get("listed") == summary.get("stored") == len(rows)):
        problems.append("manifest row count does not match the summary counts")
    if summary.get("bytes") != sum(r.get("size", 0) for r in rows):
        problems.append("manifest bytes do not match the summary")
    for i, row in enumerate(rows):
        try:
            object_url("x", "b", row["key"])
        except (Refused, KeyError):
            problems.append(f"manifest row {i}: unsafe key")
    for i, row in enumerate(rows):
        p = run / "objects" / row["sha256"]
        if not p.is_file():
            problems.append(f"manifest row {i}: object file missing")
        elif p.stat().st_size != row["size"] or _sha256(p) != row["sha256"]:
            problems.append(f"manifest row {i}: content does not match its checksum")
    if len({r["key"] for r in rows}) != len(rows):
        problems.append("manifest lists a key twice")
    if not quiet:
        print(f"[storage-backup] verify: {len(rows)} objects, {len(problems)} problems")
        for line in problems:
            print(f"[storage-backup] problem: {line}")
    return problems


#: Projects a restore may write to. Reviewed in Git, independent of the backup's own files and of
#: the caller's arguments (Codex V9.5 #254 round 2 P1: a backup of test project A restored "into a
#: test project" whose ref is really production B). Empty = every restore is refused. Add a ref
#: only for a free test project the owner created for drills, through a reviewed PR.
APPROVED_TEST_REFS: frozenset = frozenset()


def restore(run: Path, env, expect_ref: str, deny_ref: str, s=None) -> int:
    if expect_ref not in APPROVED_TEST_REFS:
        raise Refused("the target is not an approved test project (APPROVED_TEST_REFS in "
                      "storage_backup.py, changed only by a reviewed PR)")
    if not deny_ref or deny_ref == expect_ref:
        raise Refused("restore needs --deny-ref (the production ref), different from --expect-ref")
    base, key, bucket = project(env, expect_ref)
    if run.name.endswith(".partial") or not (run / "summary.json").is_file():
        raise Refused("only a complete backup can be restored")
    source = json.loads((run / "summary.json").read_text(encoding="utf-8")).get("project_ref")
    # The denied project is the one the backup came from, read from the backup itself, so a
    # mistyped --deny-ref cannot clear production as a target (Codex V9.5 #254 P1).
    if deny_ref != source or expect_ref == source:
        raise Refused("--deny-ref must be the project this backup came from, and the target "
                      "must be a different project")
    if verify(run, quiet=True):
        raise Refused("backup failed verification; nothing was uploaded")
    s = s or _session()
    if list_objects(s, base, key, bucket):
        raise Refused("target bucket is not empty; restore only into an empty test bucket")
    n = 0
    for row in read_manifest(run):
        with (run / "objects" / row["sha256"]).open("rb") as f:
            r = s.post(object_url(base, bucket, row["key"]), data=f,
                       headers=_headers(key, {"x-upsert": "false",
                                              "Content-Type": "application/octet-stream"}),
                       timeout=120)
        if r.status_code not in (200, 201):
            raise RuntimeError(f"upload failed after {n} objects: HTTP {r.status_code}")
        n += 1
    print(f"[storage-backup] restored {n} objects into the test project")
    return n


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--expect-ref", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--resume")
    v = sub.add_parser("verify")
    v.add_argument("run")
    r = sub.add_parser("restore")
    r.add_argument("run")
    r.add_argument("--expect-ref", required=True)
    r.add_argument("--deny-ref", required=True)
    a = p.parse_args(argv)
    try:
        if a.cmd == "backup":
            run = backup(os.environ, a.expect_ref, Path(a.out), Path(a.resume) if a.resume else None)
            return 0 if not run.name.endswith(".partial") else 1
        if a.cmd == "verify":
            return 1 if verify(Path(a.run)) else 0
        restore(Path(a.run), os.environ, a.expect_ref, a.deny_ref)
        return 0
    except Refused as e:
        print(f"[storage-backup] REFUSED: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 - message carries no key or object name
        print(f"[storage-backup] FAILED: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
