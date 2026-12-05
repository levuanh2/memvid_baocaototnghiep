"""scripts/backup_gate.py: the pre-migration backup gate refuses fake, stale, missing,
wrong-project and wrong-release evidence."""
import hashlib
import importlib.util
import json
import os
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("backup_gate", ROOT / "scripts" / "backup_gate.py")
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

REF, OTHER = "abcdefghijklmnopqrst", "zyxwvutsrqponmlkjihg"
SHA = "a" * 40


@pytest.fixture
def world(tmp_path):
    env = tmp_path / "deploy.env"
    env.write_text(f"DATABASE_URL=x\nSUPABASE_URL=https://{REF}.supabase.co\n", encoding="utf-8")
    dump = tmp_path / "studymap-production-20261205-120000-ab12cd34.dump"
    dump.write_bytes(b"PGDMP fake dump bytes")
    digest = hashlib.sha256(dump.read_bytes()).hexdigest()
    report = dump.with_suffix(".json")
    report.write_text(json.dumps({"mode": "dump", "source_label": "production", "result": "PASS",
                                  "dump_file": dump.name, "dump_sha256": digest}), encoding="utf-8")
    run = tmp_path / f"storage-{REF}-20261205T120000Z-1a2b3c4d"
    (run / "objects").mkdir(parents=True)
    (run / "manifest.jsonl").write_text("", encoding="utf-8")
    (run / "summary.json").write_text(json.dumps({"status": "complete", "project_ref": REF}), encoding="utf-8")
    archive = tmp_path / "memvid-data-20261205-120000-AbC123.tar.gz"
    archive.write_bytes(b"tar bytes")
    archive.with_name(archive.name + ".sha256").write_text(
        f"{hashlib.sha256(b'tar bytes').hexdigest()}  {archive.name}\n", encoding="utf-8")
    manifest = tmp_path / "release-backup.json"
    rc = g.main(["record", "--project-ref", REF, "--release-sha", SHA, "--pg-report", str(report),
                 "--pg-dump", str(dump), "--storage-run", str(run), "--ec2-archive", str(archive),
                 "--out", str(manifest)])
    assert rc == 0
    return {"env": env, "dump": dump, "report": report, "run": run, "archive": archive,
            "manifest": manifest, "tmp": tmp_path}


def check(w, sha=SHA, manifest=None, extra=()):
    return g.main(["check", "--manifest", str(manifest or w["manifest"]), "--env-file", str(w["env"]),
                   "--release-sha", sha, *extra])


def edit_manifest(w, **changes):
    m = json.loads(w["manifest"].read_text(encoding="utf-8"))
    for k, v in changes.items():
        m[k] = v
    w["manifest"].write_text(json.dumps(m), encoding="utf-8")


def test_valid_backup_passes(world):
    assert check(world) == 0


def test_missing_manifest_is_refused(world):
    assert check(world, manifest=world["tmp"] / "nope.json") == 1


def test_another_release_sha_is_refused(world):
    assert check(world, sha="b" * 40) == 1
    assert check(world, sha="aaaa") == 1


def test_another_project_is_refused(world):
    world["env"].write_text(f"SUPABASE_URL=https://{OTHER}.supabase.co\n", encoding="utf-8")
    assert check(world) == 1


def test_env_without_a_project_ref_is_refused(world):
    world["env"].write_text("SUPABASE_URL=dummy\n", encoding="utf-8")
    assert check(world) == 1


def test_stale_manifest_is_refused(world):
    edit_manifest(world, created_utc="2020-01-01T00:00:00Z")
    assert check(world) == 1


def test_future_manifest_is_refused(world):
    edit_manifest(world, created_utc="2999-01-01T00:00:00Z")
    assert check(world) == 1


def test_stale_artifact_under_a_fresh_manifest_is_refused(world):
    old = time.time() - 3 * 86400
    os.utime(world["dump"], (old, old))
    assert check(world) == 1


def test_altered_dump_is_refused(world):
    world["dump"].write_bytes(b"PGDMP something else")
    assert check(world) == 1


def test_failed_or_non_production_report_is_refused(world):
    r = json.loads(world["report"].read_text(encoding="utf-8"))
    for k, v in (("result", "FAIL"), ("source_label", "local-test"), ("mode", "drill")):
        bad = dict(r, **{k: v})
        world["report"].write_text(json.dumps(bad), encoding="utf-8")
        assert check(world) == 1, k
    world["report"].write_text("not json", encoding="utf-8")
    assert check(world) == 1


def test_partial_or_other_project_storage_is_refused(world):
    s = world["run"] / "summary.json"
    s.write_text(json.dumps({"status": "partial", "project_ref": REF}), encoding="utf-8")
    assert check(world) == 1
    s.write_text(json.dumps({"status": "complete", "project_ref": OTHER}), encoding="utf-8")
    assert check(world) == 1


def test_bad_ec2_archive_is_refused(world):
    world["archive"].write_bytes(b"tampered")
    assert check(world) == 1


def test_fake_manifest_pointing_at_nothing_is_refused(world):
    fake = world["tmp"] / "fake.json"
    fake.write_text(json.dumps({"version": 1, "project_ref": REF, "release_sha": SHA,
                                "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                "postgres": {}, "storage": {}, "ec2": {}}), encoding="utf-8")
    assert check(world, manifest=fake) == 1


def test_record_refuses_to_overwrite_or_to_record_bad_evidence(world):
    with pytest.raises(FileExistsError):
        g.record(type("A", (), dict(project_ref=REF, release_sha=SHA, pg_report=str(world["report"]),
                                    pg_dump=str(world["dump"]), storage_run=str(world["run"]),
                                    ec2_archive=str(world["archive"]), out=str(world["manifest"])))())
    world["dump"].write_bytes(b"changed")
    out = world["tmp"] / "second.json"
    assert g.main(["record", "--project-ref", REF, "--release-sha", SHA, "--pg-report", str(world["report"]),
                   "--pg-dump", str(world["dump"]), "--storage-run", str(world["run"]),
                   "--ec2-archive", str(world["archive"]), "--out", str(out)]) == 1
    assert not out.exists()
