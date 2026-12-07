"""V93-SEC-4: a failed upload must not leave a private storage object that no document row points to.

Review of #209 (indep-209-r2.md, P3): when the object store commits an upload but the client gets
an error or a timeout, the upload path removed only the local temp file; the attempted key stayed
in the bucket. Later clean-up called `storage.delete()` and ignored its False result. Either way a
private object could exist with no `documents` row, so normal document clean-up never finds it.

Synthetic store only: every storage call goes to an in-memory dict, no network, no real bucket.
"""

from __future__ import annotations

import io as _io

import pytest

from app.domains.documents import storage as st


class FakeStore:
    """In-memory bucket. `commit_then_fail` stores the bytes and then raises, like a timeout
    after the server accepted the object. `delete_ok=False` makes delete report failure."""

    def __init__(self, *, commit_then_fail=False, delete_ok=True):
        self.objects: dict = {}
        self.commit_then_fail = commit_then_fail
        self.delete_ok = delete_ok
        self.deleted: list = []

    def upload(self, path, data, **kw):
        self.objects[path] = data
        if self.commit_then_fail:
            raise TimeoutError("read timed out after the server stored the object")
        return path

    def delete(self, path):
        self.deleted.append(path)
        if not self.delete_ok:
            return False
        self.objects.pop(path, None)
        return True


def _upload(monkeypatch, tmp_path, store, *, nguon="production", create_no=None):
    import app.main as be
    from app.domains.documents import provenance as prov
    from app.domains.documents import repository as _docs

    rows: dict = {}

    def create_gia(**kw):
        if create_no is not None:
            raise create_no
        rows.update(kw)
        return {"filename": kw.get("filename"), "status": "processing",
                "source_stem": "x", "progress": 0.0, "created_at": "2026-01-01T00:00:00"}

    monkeypatch.setattr(_docs, "create", create_gia)
    monkeypatch.setattr(be, "_trigger_background_ingest", lambda *a, **k: None)
    monkeypatch.setattr(be, "INPUT_DIR", str(tmp_path))
    monkeypatch.setattr(be, "_current_user_id", lambda: "u-1")
    monkeypatch.setattr(be, "_require_app_user", lambda: ("u-1", None))
    monkeypatch.setattr(prov, "nguon_ingest", lambda: nguon)
    monkeypatch.setattr(st, "is_configured", lambda: True)
    monkeypatch.setattr(st, "ensure_bucket", lambda: None)
    monkeypatch.setattr(st, "upload", store.upload)
    monkeypatch.setattr(st, "delete", store.delete)

    r = be.app.test_client().post(
        "/upload-file",
        data={"file": (_io.BytesIO(b"noi dung tai lieu thu"), "bai giang.txt")},
        content_type="multipart/form-data")
    return r, rows


def test_production_upload_that_committed_then_failed_leaves_no_object(monkeypatch, tmp_path):
    store = FakeStore(commit_then_fail=True)
    r, rows = _upload(monkeypatch, tmp_path, store)
    assert r.status_code == 503
    assert not rows
    assert store.objects == {}, "the attempted key must be deleted when the upload call fails"
    assert len(store.deleted) == 1


def test_dev_fallback_after_a_committed_failed_upload_leaves_no_object(monkeypatch, tmp_path):
    """Dev/test keeps the local copy as the store; the half-written object must still go."""
    store = FakeStore(commit_then_fail=True)
    r, rows = _upload(monkeypatch, tmp_path, store, nguon="local")
    assert r.status_code in (200, 201, 202), r.get_data(as_text=True)[:200]
    assert rows["file_path"] == rows["input_path"], "falls back to the local copy"
    assert store.objects == {}


def test_failed_clean_up_after_upload_error_is_reported_with_the_key(monkeypatch, tmp_path, capsys):
    store = FakeStore(commit_then_fail=True, delete_ok=False)
    r, _ = _upload(monkeypatch, tmp_path, store)
    assert r.status_code == 503
    key = store.deleted[0]
    out = capsys.readouterr().out
    assert f"STORAGE_ORPHAN document_id={st.document_id_of(key)}" in out
    assert "bai_giang" not in out and "u-1/" not in out, "no file name or user id in the log"


def test_failed_clean_up_after_row_error_is_reported_with_the_key(monkeypatch, tmp_path, capsys):
    store = FakeStore(delete_ok=False)
    r, rows = _upload(monkeypatch, tmp_path, store, create_no=RuntimeError("row insert failed"))
    assert r.status_code == 500 and not rows, "Flask turns the row error into a 500"
    assert len(store.objects) == 1, "delete reported failure, so the object is still there"
    key = next(iter(store.objects))
    out = capsys.readouterr().out
    assert f"STORAGE_ORPHAN document_id={st.document_id_of(key)}" in out
    assert "bai_giang" not in out


def test_row_failure_deletes_the_stored_object(monkeypatch, tmp_path, capsys):
    store = FakeStore()
    r, rows = _upload(monkeypatch, tmp_path, store, create_no=RuntimeError("row insert failed"))
    assert r.status_code == 500 and not rows
    assert store.objects == {} and len(store.deleted) == 1
    assert "STORAGE_ORPHAN" not in capsys.readouterr().out


def test_ensure_bucket_failure_cleans_up_and_refuses(monkeypatch, tmp_path, capsys):
    store = FakeStore()

    def bucket_down():
        raise RuntimeError("bucket API 500")

    monkeypatch.setattr(st, "ensure_bucket", bucket_down)
    monkeypatch.setattr(st, "is_configured", lambda: True)
    import app.main as be
    from app.domains.documents import provenance as prov
    from app.domains.documents import repository as _docs
    monkeypatch.setattr(_docs, "create", lambda **kw: pytest.fail("no row when the bucket is down"))
    monkeypatch.setattr(be, "INPUT_DIR", str(tmp_path))
    monkeypatch.setattr(be, "_current_user_id", lambda: "u-1")
    monkeypatch.setattr(be, "_require_app_user", lambda: ("u-1", None))
    monkeypatch.setattr(prov, "nguon_ingest", lambda: "production")
    monkeypatch.setattr(st, "upload", store.upload)
    monkeypatch.setattr(st, "delete", store.delete)
    r = be.app.test_client().post(
        "/upload-file",
        data={"file": (_io.BytesIO(b"noi dung"), "bai giang.txt")},
        content_type="multipart/form-data")
    assert r.status_code == 503
    assert store.objects == {} and len(store.deleted) == 1
    assert "STORAGE_ORPHAN" not in capsys.readouterr().out


# ── Reconciliation (read-only): which objects does no document row point to? ───────────────
def test_list_keys_walks_folders(monkeypatch):
    tree = {
        "": [{"name": "u1", "id": None}, {"name": "u2", "id": None}],
        "u1/": [{"name": "d1", "id": None}],
        "u1/d1/": [{"name": "a.pdf", "id": "x1"}],
        "u2/": [{"name": "d9", "id": None}],
        "u2/d9/": [{"name": "b.txt", "id": "x2"}, {"name": "c.txt", "id": "x3"}],
    }
    calls = []

    class Resp:
        def __init__(self, body):
            self.status_code, self._body = 200, body

        def json(self):
            return self._body

    def post(url, headers=None, json=None, timeout=None):
        calls.append(json["prefix"])
        page = tree.get(json["prefix"], [])
        return Resp(page[json["offset"]:json["offset"] + json["limit"]])

    monkeypatch.setattr(st, "_base_url", lambda: "http://store.test/storage/v1")
    monkeypatch.setattr(st, "_secret", lambda: "synthetic")
    monkeypatch.setattr(st.requests, "post", post)
    assert sorted(st.list_keys()) == ["u1/d1/a.pdf", "u2/d9/b.txt", "u2/d9/c.txt"]


def test_list_keys_reads_every_page(monkeypatch):
    names = [{"name": f"f{i}.txt", "id": f"x{i}"} for i in range(5)]
    seen = []

    class Resp:
        status_code = 200

        def __init__(self, body):
            self._body = body

        def json(self):
            return self._body

    def post(url, headers=None, json=None, timeout=None):
        seen.append(json["offset"])
        return Resp(names[json["offset"]:json["offset"] + json["limit"]] if json["prefix"] == "u1/d1/" else [])

    monkeypatch.setattr(st, "_base_url", lambda: "http://store.test/storage/v1")
    monkeypatch.setattr(st, "_secret", lambda: "synthetic")
    monkeypatch.setattr(st.requests, "post", post)
    assert st.list_keys("u1/d1/", page=2) == [f"u1/d1/f{i}.txt" for i in range(5)]
    assert seen == [0, 2, 4]


def test_document_id_of_logs_no_user_or_file_name():
    doc = "0b6f7c1e-4a2d-4c8e-9f10-2b3c4d5e6f70"
    assert st.document_id_of(f"user-9/{doc}/Ho_so_Nguyen_Van_A.pdf") == doc
    for odd in ("legacy/Nguyen_Van_A/report.pdf", "Nguyen_Van_A.pdf", "a/b/c/d.pdf"):
        label = st.document_id_of(odd)
        assert label.startswith("sha256:") and "Nguyen" not in label and "legacy" not in label


def test_naming_refusal_deletes_the_stored_object(monkeypatch, tmp_path, capsys):
    import app.main as be

    def no_name(original, releases):
        raise be.StemOwnershipUnavailable("document owner view unavailable")

    monkeypatch.setattr(be, "_choose_and_lock_display_filename", no_name)
    store = FakeStore()
    r, rows = _upload(monkeypatch, tmp_path, store)
    assert r.status_code == 503 and not rows
    assert store.objects == {} and len(store.deleted) == 1
    assert "STORAGE_ORPHAN" not in capsys.readouterr().out


def test_orphan_keys_are_objects_without_a_document_row():
    keys = ["u1/d1/a.pdf", "u2/d9/b.txt", "u2/d9/c.txt",
            "index/default/current.json", "_index_persistence_probe/p.txt"]
    file_paths = ["u1/d1/a.pdf", "u2/d9/c.txt", "/tmp/local-only.txt", None]
    assert st.orphan_keys(keys, file_paths) == ["u2/d9/b.txt"]
