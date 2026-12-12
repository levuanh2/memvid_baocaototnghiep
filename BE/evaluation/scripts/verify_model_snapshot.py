"""Verify a downloaded Hugging Face snapshot against the hashes HF reports for a revision.

Preflight checks that a model is in the cache, not which bytes it holds. Run this before
an evaluation that loads local weights:

    # online, once: record what HF reports for the pinned commit (one metadata call)
    python -m evaluation.scripts.verify_model_snapshot fetch --repo BAAI/bge-m3 --out bge-m3.listing.json
    # offline: hash every local file and compare
    python -m evaluation.scripts.verify_model_snapshot verify --listing bge-m3.listing.json \
        --snapshot <cache>/models--BAAI--bge-m3/snapshots/<sha> --allow-missing 'onnx/*'

The check fails closed. `ok` is true only when all of these hold:
- the listing names the pinned commit, and its hashes agree with the per-file sha256 pins
  below (where an audit recorded them);
- every file the listing names exists in the snapshot as a regular file, except paths
  matching an explicit `--allow-missing` glob (mirror the download's `allow_patterns`).
  Pinned runtime files may never be missing;
- every local file is listed and matches its LFS sha256 (large files) or git blob sha1
  (small files), and its pinned sha256 where one exists;
- at least one pickle or safetensors weight file is present and verified;
- nothing in the tree is a symlinked directory, a FIFO, socket or device, or a symlink
  that leaves the cache's `blobs/` directory. Symlinked files are accepted only in the HF
  cache layout (`<cache>/models--org--name/snapshots/<sha>/...` -> `<cache>/.../blobs/`);
- in the HF cache layout, the snapshot directory name and `refs/main` equal the pin,
  because offline loaders without a revision resolve through `refs/main`.

`verify` never downloads, imports or executes anything from the snapshot. It only stats,
hashes and compares. Only the top-level `.cache/huggingface` bookkeeping directory that
`local_dir` downloads write is skipped; any other file is checked.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any, Iterable

# Round 2 pins (LOCAL-BASELINE-RESULTS.md). Do not move them without a reviewed change.
PINNED_MODELS = {
    "BAAI/bge-m3": "5617a9f61b028005a4858fdac845db406aefb181",
    "BAAI/bge-reranker-v2-m3": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
}
# sha256 of the dense-runtime files at the bge-m3 pin, from the earlier audit
# (`reports/evaluation/BAAI_BGE_M3_ENVIRONMENT_DECISION.md` in root commit b18c795; the
# weight hash is repeated in round2/LOCAL-BASELINE-RESULTS.md). They authenticate the
# listing JSON, which is otherwise trusted as given. Not re-verified in Round 3 (HF is
# unreachable here). No audit recorded per-file hashes for the reranker.
PINNED_FILE_SHA256: dict[str, dict[str, str]] = {
    "BAAI/bge-m3": {
        "pytorch_model.bin": "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38",
        "config.json": "26159e7ad065073448460117eb24b7a4572f6f4e78eadff65dc0a11c052449fa",
        "config_sentence_transformers.json": "1eef72430e7194a1e59680e635aed81ffa083f05668dbc5bb1c56c04c0999c38",
        "modules.json": "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf",
        "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
        "sentence_bert_config.json": "eb9b44b13c0f52a3b3685c3b1cbdea1ba8b04bea123b98f61610048940776eb1",
        "special_tokens_map.json": "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835",
        "tokenizer.json": "21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08",
        "tokenizer_config.json": "a62b2b6784f990259fddef5f16388693a8043be4f69179e6a5257eeb3f9abac4",
        "1_Pooling/config.json": "e54c164a07274f2eb45bb724f54a79d1efcc90c41573887cd9a29aeee0597352",
    },
    "BAAI/bge-reranker-v2-m3": {},
}
PICKLE_SUFFIXES = {".bin", ".pt", ".pth", ".pkl", ".pickle", ".ckpt"}
WEIGHT_FORMATS = {"pickle", "safetensors"}


def weight_format(path: str) -> str:
    name = path.lower()
    suffix = Path(name).suffix
    if suffix == ".safetensors":
        return "safetensors"
    if suffix in PICKLE_SUFFIXES:
        return "pickle"
    if suffix == ".onnx" or name.endswith(".onnx_data"):
        return "onnx"
    return "other"


def _hashes(path: Path) -> tuple[str, str, int]:
    """sha256 and git blob sha1 of one regular file, streamed."""
    size = path.stat().st_size
    sha256 = hashlib.sha256()
    blob = hashlib.sha1(f"blob {size}\0".encode())  # noqa: S324 - git object id, not security
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            sha256.update(block)
            blob.update(block)
    return sha256.hexdigest(), blob.hexdigest(), size


def listing_from_model_info(repo: str, revision: str, info: Any) -> dict:
    files = []
    for sibling in info.siblings or []:
        lfs = getattr(sibling, "lfs", None)
        files.append({"path": sibling.rfilename, "size": getattr(sibling, "size", None),
                      "lfs_sha256": getattr(lfs, "sha256", None) if lfs else None,
                      "blob_id": getattr(sibling, "blob_id", None),
                      "format": weight_format(sibling.rfilename)})
    return {"repo": repo, "requested_revision": revision, "resolved_sha": info.sha,
            "files": sorted(files, key=lambda f: f["path"])}


def fetch_listing(repo: str, revision: str) -> dict:
    from huggingface_hub import HfApi
    info = HfApi().model_info(repo, revision=revision, files_metadata=True)
    return listing_from_model_info(repo, revision, info)


def _valid_listing_path(path: Any) -> bool:
    """A repo-relative POSIX path with no empty, '.' or '..' component."""
    if not isinstance(path, str) or not path or "\\" in path or "\0" in path or path.startswith("/"):
        return False
    return all(part not in ("", ".", "..") for part in path.split("/"))


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _local_entries(root: Path, blobs: Path | None) -> tuple[list[dict], list[str]]:
    """Stat every entry under root without following directory links.

    Returns one row per file-like entry (with the path to hash, or a failure status) and the
    list of skipped bookkeeping paths. Nothing is opened here.
    """
    rows: list[dict] = []
    skipped: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        here = Path(dirpath)
        rel_dir = here.relative_to(root)
        keep = []
        for name in sorted(dirnames):
            full = here / name
            rel = (rel_dir / name).as_posix()
            if full.is_symlink():
                rows.append({"path": rel, "status": "symlinked_directory"})
            elif rel == ".cache/huggingface":
                skipped.append(rel)
            else:
                keep.append(name)
        dirnames[:] = keep  # os.walk lists dir symlinks under dirnames; never descend into them
        for name in sorted(filenames):
            full = here / name
            rel = (rel_dir / name).as_posix()
            mode = os.lstat(full).st_mode
            if stat.S_ISLNK(mode):
                if blobs is None:
                    rows.append({"path": rel, "status": "symlink_not_allowed"})
                    continue
                target = Path(os.path.realpath(full))
                if not _inside(target, blobs):
                    rows.append({"path": rel, "status": "symlink_outside_blobs"})
                    continue
                try:
                    target_mode = os.stat(target).st_mode
                except OSError:
                    rows.append({"path": rel, "status": "broken_symlink"})
                    continue
                if not stat.S_ISREG(target_mode):
                    rows.append({"path": rel, "status": "not_regular_file"})
                    continue
                rows.append({"path": rel, "read": target})
            elif stat.S_ISREG(mode):
                rows.append({"path": rel, "read": full})
            else:  # FIFO, socket, device: never opened
                rows.append({"path": rel, "status": "not_regular_file"})
    return rows, skipped


def verify(listing: dict, snapshot: Path, *, allow_missing: Iterable[str] = ()) -> dict:
    repo = listing.get("repo")
    problems: list[str] = []
    warnings: list[str] = []
    allow_missing = list(allow_missing)
    pin = PINNED_MODELS.get(str(repo))
    pinned_files = PINNED_FILE_SHA256.get(str(repo), {}) if pin else {}
    if pin is None:
        problems.append(f"repo not pinned: {repo}")
    elif listing.get("requested_revision") != pin or listing.get("resolved_sha") != pin:
        problems.append("listing revision differs from the pin")

    expected: dict[str, dict] = {}
    entries = listing.get("files")
    if not isinstance(entries, list) or not entries:
        problems.append("listing has no files")
        entries = []
    for entry in entries:
        path = entry.get("path") if isinstance(entry, dict) else None
        if not _valid_listing_path(path):
            problems.append(f"listing path rejected: {path!r}")
        elif path in expected:
            problems.append(f"listing path duplicated: {path}")
        else:
            expected[path] = entry

    # The listing is not authenticated by itself: cross-check it against the audit pins.
    for path, digest in sorted(pinned_files.items()):
        want = expected.get(path)
        if want is None:
            problems.append(f"{path}: pinned file not in listing")
        elif want.get("lfs_sha256") and want["lfs_sha256"] != digest:
            problems.append(f"{path}: listing sha256 differs from pinned sha256")
    if pin is not None and not pinned_files:
        warnings.append("no per-file sha256 pins for this repo: the listing's hashes are trusted as given")

    given = Path(snapshot)
    if not given.is_dir():
        raise FileNotFoundError(f"snapshot directory missing: {given}")
    root = given.resolve(strict=True)
    blobs: Path | None = None
    if root.parent.name == "snapshots":
        layout = "hf_cache"
        repo_dir = root.parent.parent
        blobs = (repo_dir / "blobs").resolve()
        if root.name != pin:
            problems.append("snapshot directory name is not the pinned commit")
        ref = repo_dir / "refs" / "main"
        try:
            ref_ok = stat.S_ISREG(os.lstat(ref).st_mode) and ref.stat().st_size <= 128
            ref_value = ref.read_text(encoding="ascii").strip() if ref_ok else None
        except (OSError, UnicodeDecodeError):
            ref_value = None
        if ref_value is None:
            problems.append("refs/main missing or not a regular file (offline loaders resolve through it)")
        elif ref_value != pin:
            problems.append("refs/main is not the pinned commit")
    else:
        layout = "local_dir"
        warnings.append("not in HF cache layout (.../snapshots/<sha>): nothing ties this directory "
                        "to what an offline loader without a revision resolves")

    raw_rows, skipped = _local_entries(root, blobs)
    rows = []
    for raw in raw_rows:
        rel = raw["path"]
        row = {"path": rel, "format": weight_format(rel)}
        if "status" in raw:
            row["status"] = raw["status"]
            rows.append(row)
            continue
        sha256, blob_sha1, size = _hashes(raw["read"])
        row.update(size=size, sha256=sha256)
        want = expected.get(rel)
        if want is None:
            row["status"] = "unlisted"
        elif want.get("lfs_sha256"):
            row["expected_sha256"] = want["lfs_sha256"]
            row["status"] = "ok" if sha256 == want["lfs_sha256"] else "sha256_mismatch"
        elif want.get("blob_id"):
            row["expected_blob_id"] = want["blob_id"]
            row["status"] = "ok" if blob_sha1 == want["blob_id"] else "blob_mismatch"
        else:
            row["status"] = "no_reference_hash"
        if want is not None and want.get("size") is not None and want["size"] != size:
            row["status"] = "size_mismatch"
        if row["status"] == "ok" and rel in pinned_files and sha256 != pinned_files[rel]:
            row["status"] = "pinned_sha256_mismatch"
        rows.append(row)
    for row in rows:
        if row["status"] != "ok":
            problems.append(f"{row['path']}: {row['status']}")

    present = {r["path"] for r in rows}
    missing, not_downloaded = [], []
    for path in sorted(set(expected) - present):
        if path not in pinned_files and any(fnmatch.fnmatchcase(path, g) for g in allow_missing):
            not_downloaded.append(path)
        else:
            missing.append(path)
            problems.append(f"{path}: missing")
    verified_weights = [r["path"] for r in rows if r["format"] in WEIGHT_FORMATS and r["status"] == "ok"]
    if not verified_weights:
        problems.append("no verified pickle or safetensors weight file in the snapshot")
    return {"repo": repo, "revision": listing.get("resolved_sha"), "ok": not problems,
            "layout": layout, "problems": problems, "warnings": warnings, "files": rows,
            "missing": missing, "not_downloaded": not_downloaded, "allow_missing": allow_missing,
            "skipped": skipped,
            "pinned_files_checked": sorted(pinned_files),
            "unlisted_weight_files": sorted(r["path"] for r in rows if r["status"] == "unlisted"
                                            and r["format"] in WEIGHT_FORMATS | {"onnx"}),
            "pickle_files": sorted(r["path"] for r in rows if r["format"] == "pickle"),
            "safetensors_files": sorted(r["path"] for r in rows if r["format"] == "safetensors")}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch")
    fetch.add_argument("--repo", required=True, choices=sorted(PINNED_MODELS))
    fetch.add_argument("--out", required=True, type=Path)
    check = sub.add_parser("verify")
    check.add_argument("--listing", required=True, type=Path)
    check.add_argument("--snapshot", required=True, type=Path)
    check.add_argument("--allow-missing", action="append", default=[], metavar="GLOB",
                       help="listed path allowed to be absent (fnmatch, like allow_patterns); repeatable")
    args = parser.parse_args(argv)
    if args.command == "fetch":
        listing = fetch_listing(args.repo, PINNED_MODELS[args.repo])
        args.out.write_text(json.dumps(listing, indent=2) + "\n", encoding="utf-8")
        print(args.out)
        return 0 if listing["resolved_sha"] == PINNED_MODELS[args.repo] else 1
    report = verify(json.loads(args.listing.read_text(encoding="utf-8")), args.snapshot,
                    allow_missing=args.allow_missing)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
