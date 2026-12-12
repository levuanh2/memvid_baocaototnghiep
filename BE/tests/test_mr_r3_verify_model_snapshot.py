"""Offline checks for the model snapshot verifier (Round 3 baseline track). No network."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from evaluation.scripts import verify_model_snapshot as v

PIN = v.PINNED_MODELS["BAAI/bge-m3"]


def _blob(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def _snapshot(tmp_path):
    root = tmp_path / "snap"
    (root / "1_Pooling").mkdir(parents=True)
    files = {"pytorch_model.bin": b"\x80\x02weights", "config.json": b'{"a": 1}',
             "1_Pooling/config.json": b"{}"}
    for name, data in files.items():
        (root / name).write_bytes(data)
    listing = {"repo": "BAAI/bge-m3", "requested_revision": PIN, "resolved_sha": PIN, "files": [
        {"path": "pytorch_model.bin", "size": len(files["pytorch_model.bin"]),
         "lfs_sha256": hashlib.sha256(files["pytorch_model.bin"]).hexdigest(), "blob_id": "x"},
        {"path": "config.json", "size": 8, "lfs_sha256": None, "blob_id": _blob(files["config.json"])},
        {"path": "1_Pooling/config.json", "size": 2, "lfs_sha256": None, "blob_id": _blob(b"{}")},
        {"path": "onnx/model.onnx", "size": 5, "lfs_sha256": "0" * 64, "blob_id": "y"},
    ]}
    return root, listing


def test_matching_snapshot_passes_and_reports_formats(tmp_path):
    root, listing = _snapshot(tmp_path)
    report = v.verify(listing, root)
    assert report["ok"], report["problems"]
    assert report["pickle_files"] == ["pytorch_model.bin"]
    assert report["safetensors_files"] == []
    assert report["not_downloaded"] == ["onnx/model.onnx"]  # allow_patterns: reported only


def test_lfs_sha256_mismatch_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    (root / "pytorch_model.bin").write_bytes(b"\x80\x02weightz")  # same size, other bytes
    report = v.verify(listing, root)
    assert not report["ok"]
    assert "pytorch_model.bin: sha256_mismatch" in report["problems"]


def test_small_file_blob_mismatch_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    (root / "config.json").write_bytes(b'{"a": 2}')
    assert "config.json: blob_mismatch" in v.verify(listing, root)["problems"]


def test_unlisted_file_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    (root / "extra.py").write_text("print('x')")
    assert "extra.py: unlisted" in v.verify(listing, root)["problems"]


@pytest.mark.parametrize("field", ["requested_revision", "resolved_sha"])
def test_revision_other_than_pin_fails(tmp_path, field):
    root, listing = _snapshot(tmp_path)
    listing[field] = "main"
    assert "listing revision differs from the pin" in v.verify(listing, root)["problems"]


def test_unpinned_repo_fails(tmp_path):
    root, listing = _snapshot(tmp_path)
    listing["repo"] = "someone/bge-m3-safetensors"
    assert not v.verify(listing, root)["ok"]


def test_symlinked_cache_layout_is_hashed_through_the_link(tmp_path):
    root, listing = _snapshot(tmp_path)
    blobs = tmp_path / "blobs"
    blobs.mkdir()
    target = blobs / "abc"
    target.write_bytes((root / "pytorch_model.bin").read_bytes())
    (root / "pytorch_model.bin").unlink()
    (root / "pytorch_model.bin").symlink_to(target)
    assert v.verify(listing, root)["ok"]


def test_listing_from_model_info_and_cli(tmp_path, capsys):
    root, _ = _snapshot(tmp_path)
    data = (root / "pytorch_model.bin").read_bytes()
    info = SimpleNamespace(sha=PIN, siblings=[
        SimpleNamespace(rfilename="pytorch_model.bin", size=len(data), blob_id="b",
                        lfs=SimpleNamespace(sha256=hashlib.sha256(data).hexdigest())),
        SimpleNamespace(rfilename="config.json", size=8, blob_id=_blob(b'{"a": 1}'), lfs=None),
        SimpleNamespace(rfilename="1_Pooling/config.json", size=2, blob_id=_blob(b"{}"), lfs=None),
    ])
    listing = v.listing_from_model_info("BAAI/bge-m3", PIN, info)
    assert [f["format"] for f in listing["files"]] == ["other", "other", "pickle"]
    path = tmp_path / "listing.json"
    path.write_text(json.dumps(listing))
    assert v.main(["verify", "--listing", str(path), "--snapshot", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    (root / "config.json").write_bytes(b"{}")
    assert v.main(["verify", "--listing", str(path), "--snapshot", str(root)]) == 1


def test_weight_format():
    assert v.weight_format("model.safetensors") == "safetensors"
    assert v.weight_format("colbert_linear.pt") == "pickle"
    assert v.weight_format("onnx/model.onnx_data") == "onnx"
    assert v.weight_format("sentencepiece.bpe.model") == "other"
