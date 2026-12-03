"""V94 SEC-4: the reconciliation script's guarded delete mode (fake Storage, no network/DB)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.domains.documents import storage as st
from scripts import doi_soat_object_storage as ds

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
OLD = (NOW - timedelta(hours=30)).isoformat()
NEW = (NOW - timedelta(hours=2)).isoformat()
D1, D2, D3, D4 = (str(uuid.uuid4()) for _ in range(4))
SECRET_NAME = "Nguyen Van A - ho so benh an.pdf"


def obj(key, created=OLD):
    return {"key": key, "created_at": created}


def k(doc, name=SECRET_NAME, user="user-123"):
    return f"{user}/{doc}/{name}"


def verdicts(labels, objects, paths=(), rows=(), busy=()):
    return {lab: v for lab, _key, v in ds.plan_deletions(
        labels, objects, list(paths), set(rows), set(busy), NOW)}


def test_old_unreferenced_document_object_is_deletable():
    plan = ds.plan_deletions([D1], [obj(k(D1))], [], set(), set(), NOW)
    assert plan == [(D1, k(D1), "ok")]


@pytest.mark.parametrize("label", ["sha256:0123456789ab", "not-a-uuid", "", "../etc"])
def test_only_document_id_labels_can_be_deleted(label):
    weird = obj("legacy-file.pdf")
    assert verdicts([label], [weird])[label].startswith("refused")


def test_referenced_object_is_never_deletable():
    # soft-deleted rows included: any documents.file_path pointing at the key protects it
    assert verdicts([D1], [obj(k(D1))], paths=[k(D1)])[D1].startswith("refused")


def test_document_row_with_that_id_blocks_delete():
    assert verdicts([D1], [obj(k(D1))], rows=[D1])[D1].startswith("refused")


def test_active_job_blocks_delete():
    assert verdicts([D1], [obj(k(D1))], busy=[D1])[D1].startswith("refused")


def test_grace_period_and_unknown_age_block_delete():
    v = verdicts([D1, D2], [obj(k(D1), NEW), obj(k(D2), None)])
    assert v[D1].startswith("refused") and v[D2].startswith("refused")


def test_label_must_resolve_to_exactly_one_key():
    v = verdicts([D1, D2], [obj(k(D1, "a.pdf")), obj(k(D1, "b.pdf"))])
    assert v[D1].startswith("refused") and v[D2].startswith("refused")


def test_non_document_prefixes_are_never_candidates():
    idx = obj(f"index/{D3}/faiss.bin")
    assert verdicts([D3], [idx])[D3].startswith("refused")


class FakeStorage:
    def __init__(self, objects, *, delete_ok=True):
        self.objects = {o["key"]: o for o in objects}
        self.deleted = []
        self.delete_ok = delete_ok

    def list_objects(self, prefix=""):
        return list(self.objects.values())

    def delete(self, key):
        self.deleted.append(key)
        if self.delete_ok:
            self.objects.pop(key, None)
        return self.delete_ok


@pytest.fixture
def fake(monkeypatch):
    def install(objects, *, paths=(), rows=(), busy=(), delete_ok=True):
        f = FakeStorage(objects, delete_ok=delete_ok)
        monkeypatch.setattr(st, "is_configured", lambda: True)
        monkeypatch.setattr(st, "list_objects", f.list_objects)
        monkeypatch.setattr(st, "list_keys", lambda prefix="": [o["key"] for o in f.list_objects()])
        monkeypatch.setattr(st, "delete", f.delete)
        monkeypatch.setattr(ds, "_file_paths", lambda: list(paths))
        monkeypatch.setattr(ds, "_db_blockers", lambda labels: (set(rows), set(busy)))
        monkeypatch.setattr(ds, "_now", lambda: NOW)
        return f
    return install


def test_dry_run_deletes_nothing(fake, capsys):
    f = fake([obj(k(D1))])
    assert ds.main(["--delete", D1]) == 0
    assert f.deleted == []
    assert f"WOULD DELETE document_id={D1}" in capsys.readouterr().out


def test_yes_deletes_only_approved_eligible_labels_and_rechecks(fake, capsys):
    f = fake([obj(k(D1)), obj(k(D2)), obj(k(D3), NEW), obj("legacy.pdf")], busy=[D2])
    rc = ds.main(["--delete", D1, D2, D3, "sha256:" + "0" * 12, "--yes"])
    out = capsys.readouterr().out
    assert f.deleted == [k(D1)]
    assert rc == 1  # some approved labels were refused
    assert f"DELETED document_id={D1}" in out
    assert out.count("REFUSED") == 3
    assert k(D4) not in out


def test_failed_delete_is_reported(fake, capsys):
    f = fake([obj(k(D1))], delete_ok=False)
    assert ds.main(["--delete", D1, "--yes"]) == 1
    assert f"DELETE FAILED document_id={D1}" in capsys.readouterr().out


def test_output_never_contains_keys_user_ids_or_file_names(fake, capsys):
    fake([obj(k(D1)), obj(k(D2), NEW), obj("legacy/" + SECRET_NAME)])
    ds.main([])
    ds.main(["--delete", D1, D2, "--yes"])
    out = capsys.readouterr().out
    assert SECRET_NAME not in out and "user-123" not in out and "legacy/" not in out


def test_detect_mode_unchanged(fake, capsys):
    fake([obj(k(D1)), obj(k(D2))], paths=[k(D2)])
    assert ds.main([]) == 0
    out = capsys.readouterr().out
    assert "objects=2 document_rows=1 orphans=1" in out and f"ORPHAN document_id={D1}" in out
