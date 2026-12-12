"""Verify a downloaded Hugging Face snapshot against the hashes HF reports for a revision.

Preflight checks that a model is in the cache, not which bytes it holds. Run this before
an evaluation that loads local weights:

    # online, once: record what HF reports for the pinned commit
    python -m evaluation.scripts.verify_model_snapshot fetch --repo BAAI/bge-m3 --out bge-m3.listing.json
    # offline: hash every local file and compare
    python -m evaluation.scripts.verify_model_snapshot verify --listing bge-m3.listing.json \
        --snapshot <cache>/models--BAAI--bge-m3/snapshots/<sha>

LFS files are compared by sha256 (the LFS oid); small files by their git blob sha1.
A file on disk that the revision does not list, or any hash mismatch, fails. Files the
revision lists but that were not downloaded (allow_patterns) are reported, not failed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

# Round 2 pins (LOCAL-BASELINE-RESULTS.md). Do not move them without a reviewed change.
PINNED_MODELS = {
    "BAAI/bge-m3": "5617a9f61b028005a4858fdac845db406aefb181",
    "BAAI/bge-reranker-v2-m3": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
}
PICKLE_SUFFIXES = {".bin", ".pt", ".pth", ".pkl", ".pickle", ".ckpt"}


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
    """sha256 and git blob sha1 of one file, streamed."""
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


def verify(listing: dict, snapshot: Path) -> dict:
    repo = listing.get("repo")
    problems: list[str] = []
    pin = PINNED_MODELS.get(str(repo))
    if pin is None:
        problems.append(f"repo not pinned: {repo}")
    elif listing.get("requested_revision") != pin or listing.get("resolved_sha") != pin:
        problems.append("listing revision differs from the pin")
    expected = {f["path"]: f for f in listing.get("files") or []}
    root = Path(snapshot)
    if not root.is_dir():
        raise FileNotFoundError(f"snapshot directory missing: {root}")
    local = sorted(p for p in root.rglob("*") if p.is_file() and ".cache" not in p.relative_to(root).parts)
    rows = []
    for path in local:
        rel = path.relative_to(root).as_posix()
        sha256, blob_sha1, size = _hashes(path)
        want = expected.get(rel)
        row = {"path": rel, "size": size, "sha256": sha256, "format": weight_format(rel)}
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
        rows.append(row)
    for row in rows:
        if row["status"] != "ok":
            problems.append(f"{row['path']}: {row['status']}")
    present = {r["path"] for r in rows}
    return {"repo": repo, "revision": listing.get("resolved_sha"), "ok": not problems,
            "problems": problems, "files": rows,
            "not_downloaded": sorted(set(expected) - present),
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
    args = parser.parse_args(argv)
    if args.command == "fetch":
        listing = fetch_listing(args.repo, PINNED_MODELS[args.repo])
        args.out.write_text(json.dumps(listing, indent=2) + "\n", encoding="utf-8")
        print(args.out)
        return 0 if listing["resolved_sha"] == PINNED_MODELS[args.repo] else 1
    report = verify(json.loads(args.listing.read_text(encoding="utf-8")), args.snapshot)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
