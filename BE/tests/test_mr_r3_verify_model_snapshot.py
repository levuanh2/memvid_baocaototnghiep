"""Offline checks for the model snapshot verifier (Round 3 baseline track). No network."""
import hashlib
import json
import os
import re
from types import SimpleNamespace

import pytest

from evaluation.scripts import verify_model_snapshot as v

PIN = v.PINNED_MODELS["BAAI/bge-m3"]
REAL_FILE_PINS = {repo: dict(files) for repo, files in v.PINNED_FILE_SHA256.items()}  # before fixtures
FILES = {"pytorch_model.bin": b"\x80\x02weights", "config.json": b'{"a": 1}',
         "1_Pooling/config.json": b"{}"}
OK = {"allow_missing": ["onnx/*"]}


def _blob(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(autouse=True)
def _fake_pins(monkeypatch):
    # The real pins name the real 2.3 GB weight; pin the fixture's fake weight instead.
    monkeypatch.setitem(v.PINNED_FILE_SHA256, "BAAI/bge-m3",
                        {"pytorch_model.bin": _sha(FILES["pytorch_model.bin"])})


def _listing():
    return {"repo": "BAAI/bge-m3", "requested_revision": PIN, "resolved_sha": PIN, "files": [
        {"path": "pytorch_model.bin", "size": len(FILES["pytorch_model.bin"]),
         "lfs_sha256": _sha(FILES["pytorch_model.bin"]), "blob_id": "x"},
        {"path": "config.json", "size": 8, "lfs_sha256": None, "blob_id": _blob(FILES["config.json"])},
        {"path": "1_Pooling/config.json", "size": 2, "lfs_sha256": None, "blob_id": _blob(b"{}")},
        {"path": "onnx/model.onnx", "size": 5, "lfs_sha256": "0" * 64, "blob_id": "y"},
    ]}


def _snapshot(tmp_path, files=FILES):
    """local_dir layout: regular files, no symlinks."""
    root = tmp_path / "snap"
    root.mkdir()
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    return root, _listing()


def _cache(tmp_path, *, snapshot_name=PIN, ref=PIN):
    """HF cache layout: snapshots/<sha>/<file> -> ../../blobs/<hash>."""
    repo_dir = tmp_path / "models--BAAI--bge-m3"
    blobs = repo_dir / "blobs"
    blobs.mkdir(parents=True)
    root = repo_dir / "snapshots" / snapshot_name
    for name, data in FILES.items():
        target = blobs / _sha(data)
        target.write_bytes(data)
        link = root / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(target, link.parent))
    if ref is not None:
        (repo_dir / "refs").mkdir()
        (repo_dir / "refs" / "main").write_text(ref)
    return root, _listing()


def test_matching_snapshot_passes_and_reports_formats(tmp_path):
    root, listing = _snapshot(tmp_path)
    report = v.verify(listing, root, **OK)
    assert report["ok"], report["problems"]
    assert report["pickle_files"] == ["pytorch_model.bin"]
    assert report["safetensors_files"] == []
    assert report["not_downloaded"] == ["onnx/model.onnx"]
    assert report["layout"] == "local_dir" and report["warnings"]  # not tied to refs/main


def test_listed_file_absent_fails_without_allow_missing(tmp_path):
    root, listing = _snapshot(tmp_path)
    report = v.verify(listing, root)
    assert not report["ok"]
    assert "onnx/model.onnx: missing" in report["problems"]


def test_empty_snapshot_fails(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    report = v.verify(_listing(), root, **OK)
    assert not report["ok"]
    assert "pytorch_model.bin: missing" in report["problems"]
    assert "no verified pickle or safetensors weight file in the snapshot" in report["problems"]


def test_partial_snapshot_without_weight_fails(tmp_path):
    files = {k: d for k, d in FILES.items() if k != "pytorch_model.bin"}
    root, listing = _snapshot(tmp_path, files)
    report = v.verify(listing, root, allow_missing=["onnx/*", "*.bin"])  # pinned files never allowed
    assert not report["ok"]
    assert "pytorch_model.bin" in report["missing"]
    assert "no verified pickle or safetensors weight file in the snapshot" in report["problems"]


def test_allow_missing_everything_still_needs_a_weight(tmp_path, monkeypatch):
    monkeypatch.setitem(v.PINNED_FILE_SHA256, "BAAI/bge-m3", {})
    files = {k: d for k, d in FILES.items() if k != "pytorch_model.bin"}
    root, listing = _snapshot(tmp_path, files)
    report = v.verify(listing, root, allow_missing=["*"])
    assert report["problems"] == ["no verified pickle or safetensors weight file in the snapshot"]


def test_symlinked_subdirectory_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "config.json").write_bytes(b'{"x": 9}')  # loaders would follow this link
    (root / "1_Pooling" / "config.json").unlink()
    (root / "1_Pooling").rmdir()
    (root / "1_Pooling").symlink_to(elsewhere, target_is_directory=True)
    report = v.verify(listing, root, **OK)
    assert not report["ok"]
    assert "1_Pooling: symlinked_directory" in report["problems"]
    assert "1_Pooling/config.json: missing" in report["problems"]


def test_file_symlink_fails_outside_cache_layout(tmp_path):
    root, listing = _snapshot(tmp_path)
    target = tmp_path / "blob"
    target.write_bytes(FILES["pytorch_model.bin"])  # even the right bytes
    (root / "pytorch_model.bin").unlink()
    (root / "pytorch_model.bin").symlink_to(target)
    assert "pytorch_model.bin: symlink_not_allowed" in v.verify(listing, root, **OK)["problems"]


def test_fifo_is_rejected_and_never_opened(tmp_path):
    root, listing = _snapshot(tmp_path)
    os.mkfifo(root / "pipe")  # opening it would block
    assert "pipe: not_regular_file" in v.verify(listing, root, **OK)["problems"]


def test_lfs_sha256_mismatch_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    (root / "pytorch_model.bin").write_bytes(b"\x80\x02weightz")  # same size, other bytes
    report = v.verify(listing, root, **OK)
    assert not report["ok"]
    assert "pytorch_model.bin: sha256_mismatch" in report["problems"]


def test_small_file_blob_mismatch_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    (root / "config.json").write_bytes(b'{"a": 2}')
    assert "config.json: blob_mismatch" in v.verify(listing, root, **OK)["problems"]


def test_unlisted_file_fails_and_weights_are_reported(tmp_path):
    root, listing = _snapshot(tmp_path)
    (root / "extra.py").write_text("print('x')")
    (root / "model.safetensors").write_bytes(b"other")
    report = v.verify(listing, root, **OK)
    assert "extra.py: unlisted" in report["problems"]
    assert "model.safetensors: unlisted" in report["problems"]
    assert report["unlisted_weight_files"] == ["model.safetensors"]


def test_only_top_level_hf_bookkeeping_cache_is_skipped(tmp_path):
    root, listing = _snapshot(tmp_path)
    (root / ".cache" / "huggingface" / "download").mkdir(parents=True)
    (root / ".cache" / "huggingface" / "download" / "x.metadata").write_text("m")
    report = v.verify(listing, root, **OK)
    assert report["ok"], report["problems"]
    assert report["skipped"] == [".cache/huggingface"]
    (root / "1_Pooling" / ".cache").mkdir()
    (root / "1_Pooling" / ".cache" / "evil.bin").write_bytes(b"\x80")
    report = v.verify(listing, root, **OK)
    assert "1_Pooling/.cache/evil.bin: unlisted" in report["problems"]
    assert report["unlisted_weight_files"] == ["1_Pooling/.cache/evil.bin"]


@pytest.mark.parametrize("bad", ["../../etc/passwd", "/etc/passwd", "a/./b", "a//b", "a\\b", ""])
def test_unsafe_listing_path_fails_closed(tmp_path, bad):
    root, listing = _snapshot(tmp_path)
    listing["files"].append({"path": bad, "size": 1, "lfs_sha256": None, "blob_id": "z"})
    report = v.verify(listing, root, **OK)
    assert f"listing path rejected: {bad!r}" in report["problems"]
    assert bad not in report["missing"] + report["not_downloaded"]


def test_empty_listing_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    listing["files"] = []
    assert "listing has no files" in v.verify(listing, root)["problems"]


@pytest.mark.parametrize("field", ["requested_revision", "resolved_sha"])
def test_revision_other_than_pin_fails(tmp_path, field):
    root, listing = _snapshot(tmp_path)
    listing[field] = "main"
    assert "listing revision differs from the pin" in v.verify(listing, root, **OK)["problems"]


def test_unpinned_repo_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    listing["repo"] = "someone/bge-m3-safetensors"
    assert not v.verify(listing, root, **OK)["ok"]


def test_edited_listing_is_caught_by_pinned_sha256(tmp_path):
    # Weight swapped AND listing edited to match it: only the pin catches it.
    root, listing = _snapshot(tmp_path)
    evil = b"\x80\x02evil!!!"
    (root / "pytorch_model.bin").write_bytes(evil)
    listing["files"][0]["lfs_sha256"] = _sha(evil)
    listing["files"][0]["size"] = len(evil)
    report = v.verify(listing, root, **OK)
    assert "pytorch_model.bin: listing sha256 differs from pinned sha256" in report["problems"]
    assert "pytorch_model.bin: pinned_sha256_mismatch" in report["problems"]


def test_pinned_file_absent_from_listing_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    listing["files"] = [f for f in listing["files"] if f["path"] != "pytorch_model.bin"]
    report = v.verify(listing, root, **OK)
    assert "pytorch_model.bin: pinned file not in listing" in report["problems"]
    assert "pytorch_model.bin: unlisted" in report["problems"]


def test_repo_without_file_pins_warns(tmp_path, monkeypatch):
    monkeypatch.setitem(v.PINNED_FILE_SHA256, "BAAI/bge-m3", {})
    root, listing = _snapshot(tmp_path)
    report = v.verify(listing, root, **OK)
    assert report["ok"]
    assert any("trusted as given" in w for w in report["warnings"])


def test_hf_cache_layout_is_hashed_through_the_links(tmp_path):
    root, listing = _cache(tmp_path)
    report = v.verify(listing, root, **OK)
    assert report["ok"], report["problems"]
    assert report["layout"] == "hf_cache" and report["warnings"] == []


def test_cache_symlink_outside_blobs_fails(tmp_path):
    root, listing = _cache(tmp_path)
    outside = tmp_path / "outside.bin"
    outside.write_bytes(FILES["pytorch_model.bin"])
    (root / "pytorch_model.bin").unlink()
    (root / "pytorch_model.bin").symlink_to(outside)
    assert "pytorch_model.bin: symlink_outside_blobs" in v.verify(listing, root, **OK)["problems"]


def test_cache_broken_symlink_fails(tmp_path):
    root, listing = _cache(tmp_path)
    (root / "config.json").unlink()
    (root / "config.json").symlink_to("../../blobs/does-not-exist")
    assert "config.json: broken_symlink" in v.verify(listing, root, **OK)["problems"]


def test_cache_snapshot_name_other_than_pin_fails(tmp_path):
    root, listing = _cache(tmp_path, snapshot_name="0" * 40)
    assert "snapshot directory name is not the pinned commit" in v.verify(listing, root, **OK)["problems"]


@pytest.mark.parametrize("ref,message", [
    ("0" * 40, "refs/main is not the pinned commit"),
    (None, "refs/main missing or not a regular file (offline loaders resolve through it)"),
])
def test_cache_refs_main_must_equal_pin(tmp_path, ref, message):
    root, listing = _cache(tmp_path, ref=ref)
    assert message in v.verify(listing, root, **OK)["problems"]


def test_missing_snapshot_dir_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        v.verify(_listing(), tmp_path / "nope")


def test_listing_from_model_info_and_cli(tmp_path, capsys):
    root, _ = _snapshot(tmp_path)
    data = FILES["pytorch_model.bin"]
    info = SimpleNamespace(sha=PIN, siblings=[
        SimpleNamespace(rfilename="pytorch_model.bin", size=len(data), blob_id="b",
                        lfs=SimpleNamespace(sha256=_sha(data))),
        SimpleNamespace(rfilename="config.json", size=8, blob_id=_blob(b'{"a": 1}'), lfs=None),
        SimpleNamespace(rfilename="1_Pooling/config.json", size=2, blob_id=_blob(b"{}"), lfs=None),
        SimpleNamespace(rfilename="onnx/model.onnx", size=5, blob_id="c",
                        lfs=SimpleNamespace(sha256="0" * 64)),
    ])
    listing = v.listing_from_model_info("BAAI/bge-m3", PIN, info)
    assert [f["format"] for f in listing["files"]] == ["other", "other", "onnx", "pickle"]
    path = tmp_path / "listing.json"
    path.write_text(json.dumps(listing))
    base = ["verify", "--listing", str(path), "--snapshot", str(root)]
    assert v.main(base + ["--allow-missing", "onnx/*"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert v.main(base) == 1  # onnx/model.onnx missing and not allowed
    empty = tmp_path / "empty"
    empty.mkdir()
    assert v.main(["verify", "--listing", str(path), "--snapshot", str(empty), "--allow-missing", "onnx/*"]) == 1


def test_real_file_pins():
    assert set(REAL_FILE_PINS) == set(v.PINNED_MODELS)
    bge = REAL_FILE_PINS["BAAI/bge-m3"]
    assert bge["pytorch_model.bin"] == "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"
    assert len(bge) == 10 and "1_Pooling/config.json" in bge
    assert all(re.fullmatch(r"[0-9a-f]{64}", d) for files in REAL_FILE_PINS.values() for d in files.values())


def test_weight_format():
    assert v.weight_format("model.safetensors") == "safetensors"
    assert v.weight_format("colbert_linear.pt") == "pickle"
    assert v.weight_format("onnx/model.onnx_data") == "onnx"
    assert v.weight_format("sentencepiece.bpe.model") == "other"
