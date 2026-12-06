"""scripts.storage_backup against an in-memory fake of the Supabase Storage REST API."""
import hashlib
import json
import os
from urllib.parse import unquote

import pytest

from scripts import storage_backup as sb

REF, PROD = "abcdefghijklmnopqrst", "zyxwvutsrqponmlkjihg"
KEY = "sb_secret_TESTKEY"


def env(ref=REF):
    return {"SUPABASE_URL": f"https://{ref}.supabase.co", "SUPABASE_SECRET_KEY": KEY,
            "SUPABASE_STORAGE_BUCKET": "documents"}


class Resp:
    def __init__(self, status, body=b"", js=None):
        self.status_code, self.body, self.js = status, body, js

    def json(self):
        return self.js

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeStorage:
    """Folders are implicit in keys; list returns one level with folders as id=None."""

    def __init__(self, objects, page=None, fail=None, lie_size=None):
        self.objects = dict(objects)
        self.updated = {}                  # key -> updated_at override
        self.fail = dict(fail or {})        # key -> number of failures before success
        self.lie_size = lie_size or {}     # key -> size reported by the listing
        self.gets, self.uploads = [], []
        if page:
            sb.PAGE = page

    def _level(self, prefix):
        seen, out = set(), []
        for k in sorted(self.objects):
            if not k.startswith(prefix):
                continue
            head, sep, _ = k[len(prefix):].partition("/")
            if sep:
                if head not in seen:
                    seen.add(head)
                    out.append({"name": head, "id": None})
            else:
                out.append({"name": head, "id": "x",
                            "updated_at": self.updated.get(k, "2026-12-01T00:00:00.000Z"),
                            "metadata": {"size": self.lie_size.get(k, len(self.objects[k]))}})
        return out

    def post(self, url, headers=None, json=None, data=None, timeout=None):
        assert headers["Authorization"] == f"Bearer {KEY}"
        if "/object/list/" in url:
            items = self._level(json["prefix"])
            return Resp(200, js=items[json["offset"]:json["offset"] + json["limit"]])
        key = unquote(url.split("/object/documents/", 1)[1])
        assert headers["x-upsert"] == "false"
        if key in self.objects:
            return Resp(409)
        self.objects[key] = data.read()
        self.uploads.append(key)
        return Resp(200)

    def get(self, url, headers=None, stream=None, timeout=None):
        key = unquote(url.split("/object/documents/", 1)[1])
        self.gets.append(key)
        if self.fail.get(key, 0) > 0:
            self.fail[key] -= 1
            return Resp(503)
        return Resp(200, self.objects[key])


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(sb, "_SLEEP", 0)
    monkeypatch.setattr(sb, "PAGE", 1000)


OBJS = {f"user-{u}/doc-{d}/file {d}.pdf": f"content {u}-{d}".encode() * (d + 1)
        for u in range(3) for d in range(4)}
OBJS["index/vectors.bin"] = b"\x00" * 5000


def test_backup_is_complete_verified_and_names_no_object(tmp_path, capsys):
    fake = FakeStorage(OBJS, page=2)  # pagination exercised at every level
    run = sb.backup(env(), REF, tmp_path, s=fake)
    assert not run.name.endswith(".partial")
    rows = sb.read_manifest(run)
    assert {r["key"] for r in rows} == set(OBJS)
    for r in rows:
        assert (run / "objects" / r["sha256"]).read_bytes() == OBJS[r["key"]]
        assert r["sha256"] == hashlib.sha256(OBJS[r["key"]]).hexdigest()
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "complete" and summary["listed"] == summary["stored"] == len(OBJS)
    assert sb.verify(run) == []
    printed = capsys.readouterr().out + (run / "summary.json").read_text(encoding="utf-8")
    assert "user-" not in printed and "file " not in printed and KEY not in printed
    assert not any("user-" in p.name for p in run.rglob("*"))  # no object names on disk


def test_transient_errors_are_retried(tmp_path):
    k = "user-1/doc-2/file 2.pdf"
    fake = FakeStorage(OBJS, fail={k: 2})
    run = sb.backup(env(), REF, tmp_path, s=fake)
    assert not run.name.endswith(".partial") and fake.gets.count(k) == 3


def test_persistent_failure_leaves_a_partial_run_and_resume_finishes_it(tmp_path):
    k = "user-0/doc-0/file 0.pdf"
    fake = FakeStorage(OBJS, fail={k: 99})
    run = sb.backup(env(), REF, tmp_path, s=fake)
    assert run.name.endswith(".partial")
    assert json.loads((run / "summary.json").read_text(encoding="utf-8"))["status"] == "partial"
    with pytest.raises(sb.Refused):
        sb.restore(run, env(), REF, PROD, s=FakeStorage({}))
    fake.fail[k] = 0
    fake.gets.clear()
    final = sb.backup(env(), REF, tmp_path, resume=run, s=fake)
    assert not final.name.endswith(".partial") and fake.gets == [k]  # only the missing one
    assert sb.verify(final) == [] and len(sb.read_manifest(final)) == len(OBJS)


def test_short_download_is_rejected(tmp_path):
    k = "index/vectors.bin"
    fake = FakeStorage(OBJS, lie_size={k: 9999})
    run = sb.backup(env(), REF, tmp_path, s=fake)
    assert run.name.endswith(".partial") and fake.gets.count(k) == sb.RETRIES


def test_a_new_run_never_touches_an_earlier_backup(tmp_path):
    first = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    before = {p: p.read_bytes() for p in first.rglob("*") if p.is_file()}
    second = sb.backup(env(), REF, tmp_path, s=FakeStorage({"a": b"other"}))
    assert second != first
    assert {p: p.read_bytes() for p in first.rglob("*") if p.is_file()} == before


def test_tampered_backup_fails_verify_and_cannot_be_restored(tmp_path):
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    victim = next((run / "objects").iterdir())
    victim.write_bytes(b"tampered")
    assert sb.verify(run)
    target = FakeStorage({})
    with pytest.raises(sb.Refused, match="verification"):
        sb.restore(run, env("testtesttesttesttest"), "testtesttesttesttest", REF, s=target)
    assert target.uploads == []


@pytest.mark.parametrize("ref,deny,why", [
    (PROD, PROD, "deny equals expect"),
    ("testtesttesttesttest", "", "no deny ref"),
])
def test_restore_needs_a_distinct_production_deny_ref(tmp_path, ref, deny, why):
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    with pytest.raises(sb.Refused):
        sb.restore(run, env(ref), ref, deny, s=FakeStorage({}))


def test_restore_refuses_a_url_that_is_not_the_named_project(tmp_path):
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    target = FakeStorage({})
    with pytest.raises(sb.Refused, match="--expect-ref"):
        sb.restore(run, env(PROD), "testtesttesttesttest", REF, s=target)
    assert target.uploads == []


def test_restore_refuses_a_non_empty_bucket_and_never_overwrites(tmp_path):
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    target = FakeStorage({"existing": b"keep"})
    with pytest.raises(sb.Refused, match="not empty"):
        sb.restore(run, env("testtesttesttesttest"), "testtesttesttesttest", REF, s=target)
    assert target.objects == {"existing": b"keep"}


def test_restore_round_trip_into_an_empty_test_bucket(tmp_path):
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    target = FakeStorage({})
    assert sb.restore(run, env("testtesttesttesttest"), "testtesttesttesttest", REF, s=target) == len(OBJS)
    assert target.objects == OBJS


@pytest.mark.parametrize("e,why", [
    ({"SUPABASE_URL": f"https://{PROD}.supabase.co", "SUPABASE_SECRET_KEY": KEY}, "other project"),
    ({"SUPABASE_URL": f"https://{REF}.supabase.co.evil.example", "SUPABASE_SECRET_KEY": KEY}, "lookalike"),
    ({"SUPABASE_URL": f"https://{REF}.supabase.co"}, "no key"),
    ({"SUPABASE_URL": f"http://{REF}.supabase.co", "SUPABASE_SECRET_KEY": KEY}, "cleartext http"),
    ({"SUPABASE_URL": f"https://{REF}.supabase.co:8443", "SUPABASE_SECRET_KEY": KEY}, "other port"),
    ({"SUPABASE_URL": f"https://{REF}.supabase.co/proxy", "SUPABASE_SECRET_KEY": KEY}, "extra path"),
    ({"SUPABASE_URL": f"https://u:p@{REF}.supabase.co", "SUPABASE_SECRET_KEY": KEY}, "userinfo"),
])
def test_backup_refuses_a_source_that_is_not_the_named_project(tmp_path, e, why):
    fake = FakeStorage(OBJS)
    with pytest.raises(sb.Refused):
        sb.backup(e, REF, tmp_path, s=fake)
    assert fake.gets == [], why


def test_out_inside_the_repository_is_refused():
    with pytest.raises(sb.Refused, match="inside the repository"):
        sb.backup(env(), REF, sb.REPO_ROOT / "BE" / "backups", s=FakeStorage(OBJS))


def test_main_reports_refusal_without_the_key(monkeypatch, tmp_path, capsys):
    for k, v in env(PROD).items():
        monkeypatch.setenv(k, v)
    assert sb.main(["backup", "--expect-ref", REF, "--out", str(tmp_path)]) == 2
    out = capsys.readouterr()
    assert KEY not in out.out + out.err


TEST = "testtesttesttesttest"


def test_mislabelled_deny_ref_cannot_clear_the_source_project_as_target(tmp_path, monkeypatch):
    # Codex V9.5 #254 P1: SUPABASE_URL and --expect-ref both name the project the backup came
    # from (production), --deny-ref names something else. The backup itself says where it came
    # from, so this is refused before anything is listed or uploaded, even if the source ref
    # were wrongly put on the allowlist.
    monkeypatch.setattr(sb, "APPROVED_TEST_REFS", frozenset({REF, TEST}))
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    target = FakeStorage({})
    with pytest.raises(sb.Refused, match="project this backup came from"):
        sb.restore(run, env(REF), REF, PROD, s=target)
    with pytest.raises(sb.Refused, match="project this backup came from"):
        sb.restore(run, env(TEST), TEST, PROD, s=target)
    assert target.uploads == []


@pytest.mark.parametrize("key", ["../other/x", "a/../../b", "a//b", "./a", "a/.", "", "a\x00b", "a/\b"])
def test_unsafe_object_keys_are_refused(key):
    with pytest.raises(sb.Refused):
        sb.object_url("https://x/storage/v1", "documents", key)


def test_object_url_encodes_every_segment():
    url = sb.object_url("https://x/storage/v1", "documents", "user 1/a?b#c%2F..x/f.pdf")
    assert url == "https://x/storage/v1/object/documents/user%201/a%3Fb%23c%252F..x/f.pdf"


def test_tampered_traversal_key_is_never_uploaded(tmp_path):
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    rows = sb.read_manifest(run)
    rows[0]["key"] = "../otherbucket/" + rows[0]["key"]
    (run / "manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert any("unsafe key" in p for p in sb.verify(run))
    target = FakeStorage({})
    with pytest.raises(sb.Refused, match="verification"):
        sb.restore(run, env(TEST), TEST, REF, s=target)
    assert target.uploads == []


def test_verify_rejects_partial_runs_and_dropped_rows(tmp_path):
    partial = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS, fail={"index/vectors.bin": 99}))
    assert partial.name.endswith(".partial")
    assert any(".partial" in p for p in sb.verify(partial))
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    assert sb.verify(run) == []
    rows = sb.read_manifest(run)
    (run / "manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows[1:]), encoding="utf-8")
    assert any("row count" in p for p in sb.verify(run))
    target = FakeStorage({})
    with pytest.raises(sb.Refused, match="verification"):
        sb.restore(run, env(TEST), TEST, REF, s=target)
    assert target.uploads == []


@pytest.mark.parametrize("listing", [
    [{"key": "a", "size": 1}, {"key": "a", "size": 1}],      # listing changed under us
    [{"key": "a", "size": 1}, {"key": "../x", "size": 1}],   # unsafe key: counted, never fetched
])
def test_duplicate_or_unsafe_listing_keeps_the_run_partial(tmp_path, monkeypatch, listing):
    fake = FakeStorage({"a": b"1"})
    monkeypatch.setattr(sb, "list_objects", lambda *a, **k: list(listing))
    run = sb.backup(env(), REF, tmp_path, s=fake)
    assert run.name.endswith(".partial")
    assert "../x" not in fake.gets


@pytest.fixture(autouse=True)
def _approved_test_project(monkeypatch):
    # The fake test project used by the restore tests; production never is.
    monkeypatch.setattr(sb, "APPROVED_TEST_REFS", frozenset({"testtesttesttesttest"}))


def test_restore_into_an_unapproved_project_is_refused_whatever_the_labels(tmp_path):
    """Codex V9.5 #254 round 2 P1: a backup of project A (REF) restored with --deny-ref A and a
    target that is really production (PROD) passed every label check. The target must be on
    the reviewed allowlist."""
    run = sb.backup(env(), REF, tmp_path, s=FakeStorage(OBJS))
    target = FakeStorage({})
    with pytest.raises(sb.Refused, match="approved test project"):
        sb.restore(run, env(PROD), PROD, REF, s=target)
    assert target.uploads == []


def test_shipped_allowlist_is_empty(monkeypatch):
    monkeypatch.undo()
    assert sb.APPROVED_TEST_REFS == frozenset()


# Codex V9.6 #254 review.

posix_only = pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")


@posix_only
def test_backup_files_are_private_under_a_permissive_umask(tmp_path):
    old = os.umask(0o022)
    try:
        run = sb.backup(env(), REF, tmp_path / "out", s=FakeStorage(OBJS))
    finally:
        os.umask(old)
    for d in (tmp_path / "out", run, run / "objects"):
        assert d.stat().st_mode & 0o777 == 0o700, d
    for f in (run / "objects").iterdir():
        assert f.stat().st_mode & 0o777 == 0o600, f
    assert (run / "manifest.jsonl").stat().st_mode & 0o777 == 0o600


@posix_only
def test_an_existing_out_dir_readable_by_others_is_refused(tmp_path):
    out = tmp_path / "shared"
    out.mkdir()
    out.chmod(0o755)
    fake = FakeStorage(OBJS)
    with pytest.raises(sb.Refused, match="readable by other users"):
        sb.backup(env(), REF, out, s=fake)
    assert fake.gets == []


def test_resume_refuses_a_run_of_another_project(tmp_path):
    fake = FakeStorage(OBJS, fail={"user-0/doc-0/file 0.pdf": 99})
    run = sb.backup(env(PROD), PROD, tmp_path, s=FakeStorage(OBJS, fail={"user-0/doc-0/file 0.pdf": 99}))
    renamed = run.with_name(run.name.replace(PROD, REF))  # the name alone must not be trusted
    run.rename(renamed)
    with pytest.raises(sb.Refused, match="another project"):
        sb.backup(env(), REF, tmp_path, resume=renamed, s=fake)
    assert fake.gets == []


def test_resume_refuses_a_run_of_another_bucket(tmp_path):
    fake = FakeStorage(OBJS, fail={"user-0/doc-0/file 0.pdf": 99})
    run = sb.backup(env(), REF, tmp_path, s=fake)
    with pytest.raises(sb.Refused, match="another project or bucket"):
        sb.backup({**env(), "SUPABASE_STORAGE_BUCKET": "avatars"}, REF, tmp_path, resume=run, s=fake)


def test_resume_refetches_an_object_rewritten_at_the_same_size(tmp_path):
    stuck, changed = "user-0/doc-0/file 0.pdf", "user-1/doc-1/file 1.pdf"
    fake = FakeStorage(OBJS, fail={stuck: 99})
    run = sb.backup(env(), REF, tmp_path, s=fake)
    new = bytes(reversed(OBJS[changed]))
    assert len(new) == len(OBJS[changed]) and new != OBJS[changed]
    fake.objects[changed] = new
    fake.updated[changed] = "2026-12-02T00:00:00.000Z"
    fake.fail[stuck] = 0
    fake.gets.clear()
    final = sb.backup(env(), REF, tmp_path, resume=run, s=fake)
    assert sorted(fake.gets) == sorted([stuck, changed])
    row = next(x for x in sb.read_manifest(final) if x["key"] == changed)
    assert (final / "objects" / row["sha256"]).read_bytes() == new
    assert sb.verify(final) == []


def interrupted_run(tmp_path, monkeypatch):
    """A run killed during the download loop: run.json and some manifest rows, no summary."""
    fake = FakeStorage(OBJS)
    calls = {"n": 0}
    real = sb._download

    def die_after_three(*a, **k):
        calls["n"] += 1
        if calls["n"] > 3:
            raise KeyboardInterrupt
        return real(*a, **k)
    monkeypatch.setattr(sb, "_download", die_after_three)
    with pytest.raises(KeyboardInterrupt):
        sb.backup(env(), REF, tmp_path, s=fake)
    monkeypatch.setattr(sb, "_download", real)
    (run,) = [p for p in tmp_path.iterdir() if p.name.endswith(".partial")]
    assert not (run / "summary.json").exists() and len(sb.read_manifest(run)) == 3
    return run


def test_resume_of_an_interrupted_run_refuses_another_bucket(tmp_path, monkeypatch):
    run = interrupted_run(tmp_path, monkeypatch)  # a "documents" run, killed before its summary
    fake = FakeStorage(OBJS)
    with pytest.raises(sb.Refused, match="another project or bucket"):
        sb.backup({**env(), "SUPABASE_STORAGE_BUCKET": "avatars"}, REF, tmp_path, resume=run, s=fake)
    assert fake.gets == []


def test_resume_of_an_interrupted_run_finishes_it(tmp_path, monkeypatch):
    run = interrupted_run(tmp_path, monkeypatch)
    fake = FakeStorage(OBJS)
    final = sb.backup(env(), REF, tmp_path, resume=run, s=fake)
    assert len(fake.gets) == len(OBJS) - 3 and sb.verify(final) == []


def test_resume_without_run_identity_is_refused(tmp_path, monkeypatch):
    run = interrupted_run(tmp_path, monkeypatch)
    (run / "run.json").unlink()
    with pytest.raises(sb.Refused, match="no readable run.json"):
        sb.backup(env(), REF, tmp_path, resume=run, s=FakeStorage(OBJS))
