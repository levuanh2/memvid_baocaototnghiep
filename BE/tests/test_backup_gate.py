"""scripts/backup_gate.py: the pre-migration backup gate refuses fake, stale, missing,
wrong-project and wrong-release evidence."""
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("backup_gate", ROOT / "scripts" / "backup_gate.py")
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

REF, OTHER = "abcdefghijklmnopqrst", "zyxwvutsrqponmlkjihg"

from scripts.pg_restore_drill import sanitize, source_ref  # noqa: E402  the drill's own format

POOLER = f"postgresql://postgres.{REF}:secret@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres"
DIRECT = f"postgresql://postgres:secret@db.{REF}.supabase.co:5432/postgres"


def drill_fields(url):
    """Exactly what pg_restore_drill writes for its source (Codex #255 round 2: the gate must be
    tested against the real report format, not a hand-written URL)."""
    return {"source": sanitize(url), "source_ref": source_ref(url)}
SHA = "a" * 40

if shutil.which("ssh-keygen") is None:  # the gate needs it; CI must never skip these
    if os.environ.get("CI"):
        raise RuntimeError("ssh-keygen is required for the backup gate tests")
    pytest.skip("ssh-keygen not installed", allow_module_level=True)


def keygen(path):
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(path)], check=True)
    return path


def sign(key, manifest, namespace=g.NAMESPACE):
    sig = Path(f"{manifest}.sig")
    if sig.exists():
        sig.unlink()
    subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(key), "-n", namespace, str(manifest)],
                   check=True, capture_output=True)


@pytest.fixture
def world(tmp_path, monkeypatch):
    env = tmp_path / "deploy.env"
    env.write_text(f"DATABASE_URL=x\nSUPABASE_URL=https://{REF}.supabase.co\n", encoding="utf-8")
    dump = tmp_path / "studymap-production-20261205-120000-ab12cd34.dump"
    dump.write_bytes(b"PGDMP\x01\x0e\x00 custom-format body")
    digest = hashlib.sha256(dump.read_bytes()).hexdigest()
    report = dump.with_suffix(".json")
    report.write_text(json.dumps({
        "mode": "dump", "source_label": "production", "result": "PASS", "dump_file": dump.name,
        "dump_sha256": digest, "dump_bytes": dump.stat().st_size, "tables": 27,
        **drill_fields(POOLER)}),
        encoding="utf-8")
    run = tmp_path / f"storage-{REF}-20261205T120000Z-1a2b3c4d"
    (run / "objects").mkdir(parents=True)
    body = b"stored object"
    obj = hashlib.sha256(body).hexdigest()
    (run / "objects" / obj).write_bytes(body)
    (run / "manifest.jsonl").write_text(
        json.dumps({"key": "user-1/doc.pdf", "size": len(body), "sha256": obj}) + "\n", encoding="utf-8")
    (run / "summary.json").write_text(json.dumps({
        "status": "complete", "project_ref": REF, "listed": 1, "stored": 1, "failed": 0,
        "bytes": len(body)}), encoding="utf-8")
    archive = tmp_path / "memvid-data-20261205-120000-AbC123.tar.gz"
    write_tar(archive, {"data/checkpoints.sqlite": b"SQLite format 3\x00"})
    manifest = tmp_path / "release-backup.json"
    rc = g.main(["record", "--project-ref", REF, "--release-sha", SHA, "--pg-report", str(report),
                 "--pg-dump", str(dump), "--storage-run", str(run), "--ec2-archive", str(archive),
                 "--out", str(manifest)])
    assert rc == 0
    key = keygen(tmp_path / "signer")
    signers = tmp_path / "allowed_signers"
    pub = (tmp_path / "signer.pub").read_text(encoding="utf-8").strip()
    signers.write_text(f'{g.PRINCIPAL} namespaces="{g.NAMESPACE}" {pub}\n', encoding="utf-8")
    sign(key, manifest)
    monkeypatch.setattr(g, "SIGNERS", signers)  # the CLI has no override: tests patch the module
    return {"env": env, "dump": dump, "report": report, "run": run, "archive": archive,
            "manifest": manifest, "tmp": tmp_path, "key": key, "signers": signers}


def write_tar(archive, members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    archive.write_bytes(buf.getvalue())
    archive.with_name(archive.name + ".sha256").write_text(
        f"{hashlib.sha256(buf.getvalue()).hexdigest()}  {archive.name}\n", encoding="utf-8")


def set_report(w, **changes):
    r = json.loads(w["report"].read_text(encoding="utf-8"))
    r.update(changes)
    w["report"].write_text(json.dumps(r), encoding="utf-8")


def check(w, sha=SHA, manifest=None, extra=()):
    return g.main(["check", "--manifest", str(manifest or w["manifest"]), "--env-file", str(w["env"]),
                   "--release-sha", sha, *extra])


def edit_manifest(w, resign=True, **changes):
    """Change the manifest. Re-signed by default, so a refusal comes from the content check and
    not from a broken signature (a signer who signs bad content is the case under test)."""
    m = json.loads(w["manifest"].read_text(encoding="utf-8"))
    for k, v in changes.items():
        m[k] = v
    w["manifest"].write_text(json.dumps(m), encoding="utf-8")
    if resign:
        sign(w["key"], w["manifest"])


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
    fake.write_text(json.dumps({"version": 2, "project_ref": REF, "release_sha": SHA,
                                "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                "postgres": {}, "storage": {}, "ec2": {}}), encoding="utf-8")
    sign(world["key"], fake)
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


# Codex V9.5 #255 review: labels alone must not pass; content and provenance are checked.

def test_bytes_that_are_not_a_pg_dump_are_refused(world, capsys):
    data = b"not a dump at all"
    world["dump"].write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    set_report(world, dump_sha256=digest, dump_bytes=len(data))
    edit_manifest(world, postgres={**json.loads(world["manifest"].read_text())["postgres"], "sha256": digest})
    assert check(world) == 1
    assert "custom-format" in capsys.readouterr().err


@pytest.mark.parametrize("url", [
    f"postgresql://postgres.{OTHER}:s@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres",
    f"postgresql://postgres:s@db.{OTHER}.supabase.co:5432/postgres",
    "postgresql://postgres@127.0.0.1:5432/studymap_test",
    f"postgresql://postgres.{REF}:s@evil.example:5432/postgres",
])
def test_dump_from_another_project_is_refused(world, url, capsys):
    set_report(world, **drill_fields(url))
    assert check(world) == 1
    assert "not taken from this project" in capsys.readouterr().err


def test_report_without_source_ref_is_refused(world, capsys):
    set_report(world, source_ref=None)
    assert check(world) == 1
    assert "not taken from this project" in capsys.readouterr().err


@pytest.mark.parametrize("url", [POOLER, DIRECT])
def test_real_drill_report_of_this_project_passes(world, url):
    set_report(world, **drill_fields(url))
    assert check(world) == 0


def test_report_without_tables_or_with_another_size_is_refused(world):
    set_report(world, tables=0)
    assert check(world) == 1
    set_report(world, tables=27, dump_bytes=1)
    assert check(world) == 1


def test_empty_or_unverifiable_storage_backup_is_refused(world):
    s = world["run"] / "summary.json"
    s.write_text(json.dumps({"status": "complete", "project_ref": REF, "listed": 0, "stored": 0,
                             "failed": 0, "bytes": 0}), encoding="utf-8")
    (world["run"] / "manifest.jsonl").write_text("", encoding="utf-8")
    assert check(world) == 1  # empty
    obj = next((world["run"] / "objects").iterdir())
    s.write_text(json.dumps({"status": "complete", "project_ref": REF, "listed": 1, "stored": 1,
                             "failed": 0, "bytes": 13}), encoding="utf-8")
    (world["run"] / "manifest.jsonl").write_text(
        json.dumps({"key": "user-1/doc.pdf", "size": 13, "sha256": obj.name}) + "\n", encoding="utf-8")
    assert check(world) == 0
    obj.write_bytes(b"tampered body")
    assert check(world) == 1  # storage_backup.verify re-hashes


@pytest.mark.parametrize("members", [{"../escape": b"x"}, {"/abs/path": b"x"}, {}])
def test_archive_with_unsafe_or_no_members_is_refused(world, members):
    write_tar(world["archive"], members)
    assert check(world) == 1


def test_truncated_archive_with_matching_sidecar_is_refused(world):
    data = world["archive"].read_bytes()[:-20]
    world["archive"].write_bytes(data)
    world["archive"].with_name(world["archive"].name + ".sha256").write_text(
        f"{hashlib.sha256(data).hexdigest()}  {world['archive'].name}\n", encoding="utf-8")
    assert check(world) == 1


def test_artifact_older_than_the_window_is_refused_even_under_a_new_manifest(world):
    # Was: freshness measured from created_utc - 24 h, so a 46 h old dump passed under a
    # 23 h old manifest. Now every artifact must be younger than 24 h, measured from now.
    old = time.time() - 30 * 3600
    for p in (world["dump"], world["report"]):
        os.utime(p, (old, old))
        assert check(world) == 1
        os.utime(p, None)
    assert check(world) == 0


# V9.6 D16: signed provenance. Each case must be refused for the signature, not for content.

def refused_for(capsys, text):
    err = capsys.readouterr().err
    assert text in err, err


def test_unsigned_manifest_is_refused(world, capsys):
    Path(f"{world['manifest']}.sig").unlink()
    assert check(world) == 1
    refused_for(capsys, "not signed")


def test_manifest_changed_after_signing_is_refused(world, capsys):
    edit_manifest(world, resign=False, created_utc=json.loads(world["manifest"].read_text())["created_utc"] + " ")
    assert check(world) == 1
    refused_for(capsys, "signature is not valid")


def test_signature_by_a_key_that_is_not_listed_is_refused(world, capsys):
    sign(keygen(world["tmp"] / "intruder"), world["manifest"])
    assert check(world) == 1
    refused_for(capsys, "signature is not valid")


def test_signature_for_another_namespace_is_refused(world, capsys):
    sign(world["key"], world["manifest"], namespace="file")
    assert check(world) == 1
    refused_for(capsys, "signature is not valid")


def test_listed_key_for_another_principal_is_refused(world, capsys):
    line = world["signers"].read_text(encoding="utf-8").replace(g.PRINCIPAL, "someone-else", 1)
    world["signers"].write_text(line, encoding="utf-8")
    assert check(world) == 1
    refused_for(capsys, "signature is not valid")


@pytest.mark.parametrize("content", ["", "# only a comment\n\n"])
def test_no_configured_signer_is_refused(world, capsys, content):
    world["signers"].write_text(content, encoding="utf-8")
    assert check(world) == 1
    refused_for(capsys, "no backup signer is configured")


def test_missing_signers_file_is_refused(world, capsys):
    world["signers"].unlink()
    assert check(world) == 1
    refused_for(capsys, "no backup signer is configured")


def test_committed_signers_file_lists_no_private_key():
    text = g.SIGNERS.read_text(encoding="utf-8")
    assert "PRIVATE KEY" not in text


def test_ssh_keygen_unavailable_is_refused(world, capsys, monkeypatch):
    monkeypatch.setenv("PATH", str(world["tmp"] / "empty-path"))
    assert check(world) == 1
    refused_for(capsys, "ssh-keygen could not run")


def test_a_self_consistent_replacement_storage_run_is_refused(world, capsys):
    body = b"forged object"  # same size as the original, so only the hashes differ
    obj = hashlib.sha256(body).hexdigest()
    for old in (world["run"] / "objects").iterdir():
        old.unlink()
    (world["run"] / "objects" / obj).write_bytes(body)
    (world["run"] / "manifest.jsonl").write_text(
        json.dumps({"key": "user-1/doc.pdf", "size": len(body), "sha256": obj}) + "\n", encoding="utf-8")
    assert g._storage_verify(world["run"]) == []  # internally consistent: only the binding catches it
    assert check(world) == 1
    refused_for(capsys, "Storage backup differs from the one recorded")


def test_a_replacement_ec2_archive_with_its_own_sidecar_is_refused(world, capsys):
    write_tar(world["archive"], {"data/checkpoints.sqlite": b"SQLite format 3\x00 fabricated"})
    assert check(world) == 1
    refused_for(capsys, "EC2 archive differs from the one recorded")


def test_a_version_1_manifest_is_refused(world, capsys):
    edit_manifest(world, version=1)
    assert check(world) == 1
    refused_for(capsys, "version is not 2")

@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE])
def test_archive_with_a_member_restore_would_refuse_is_refused(world, capsys, kind):
    """Codex V9.6 #255 P2: the gate must not pass an archive scripts/restore.sh refuses."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = b"SQLite format 3\x00"
        info = tarfile.TarInfo("data/checkpoints.sqlite")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
        odd = tarfile.TarInfo("data/link")
        odd.type = kind
        odd.linkname = "data/checkpoints.sqlite"
        t.addfile(odd)
    archive = world["archive"]
    archive.write_bytes(buf.getvalue())
    archive.with_name(archive.name + ".sha256").write_text(
        f"{hashlib.sha256(buf.getvalue()).hexdigest()}  {archive.name}\n", encoding="utf-8")
    assert g._tar_ok(archive) is False
    assert check(world) == 1
    assert "plain files with safe member names" in capsys.readouterr().err


def test_the_cli_offers_no_signer_or_signature_override(world, capsys):
    with pytest.raises(SystemExit):
        check(world, extra=("--signers", str(world["signers"])))
    with pytest.raises(SystemExit):
        check(world, extra=("--signature", f"{world['manifest']}.sig"))


def test_committed_signers_are_well_formed_owner_keys():
    """Every committed signer line binds the gate's principal to the manifest namespace with an
    ed25519 public key. A malformed line would silently match no signature (fail-closed, but a
    release blocker found only at deploy time)."""
    import base64
    import struct

    lines = [l for l in g.SIGNERS.read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.lstrip().startswith("#")]
    assert lines, "no signer: every deploy would be refused"
    for line in lines:
        principal, options, keytype, b64 = line.split()[:4]
        assert principal == g.PRINCIPAL
        assert options == f'namespaces="{g.NAMESPACE}"'
        assert keytype == "ssh-ed25519"
        blob = base64.b64decode(b64, validate=True)
        n = struct.unpack(">I", blob[:4])[0]
        assert blob[4:4 + n] == b"ssh-ed25519"
        assert len(blob) == 4 + n + 4 + 32
