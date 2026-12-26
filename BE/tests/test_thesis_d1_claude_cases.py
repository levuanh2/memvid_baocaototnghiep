"""THESIS-D1 Appendix D evidence (Claude's cases D01, D03b, D08, D11) on pinned 96817c0f.

Each test fills a gap that the existing suite leaves: real accounts and real bearer
tokens instead of a patched `_current_user_id`, and end-to-end API checks instead of a
pure unit. Synthetic data only, local Postgres test database, no LLM, no network.
"""
from __future__ import annotations

import io
import os
import uuid

import pytest

from tests._owner_db import owner_session_scope


@pytest.fixture(scope="module", autouse=True)
def _need_db():
    from shared.env_loader import load_project_env
    load_project_env()
    if not (os.getenv("TEST_DATABASE_URL") or "").strip():
        pytest.skip("cần TEST_DATABASE_URL")


@pytest.fixture()
def be(client):
    import app.main as main
    return main


@pytest.fixture()
def accounts(client):
    """Two real accounts registered through the API; deleted afterwards."""
    from app.db.models import User
    made = []

    def _make():
        email = f"d1_{uuid.uuid4().hex[:10]}@example.com"
        r = client.post("/auth/register", json={"email": email, "password": "password123",
                                                "display_name": "D1"})
        assert r.status_code == 201, r.get_data(as_text=True)
        body = r.get_json()
        made.append(body["user"]["id"])
        return {"user_id": body["user"]["id"], "token": body["token"]}

    yield _make
    with owner_session_scope() as s:
        for uid in made:
            row = s.get(User, uid)
            if row is not None:
                s.delete(row)
    from app.domains.documents import repository as docs_repo
    docs_repo.invalidate_cache()


def _bearer(acc):
    return {"Authorization": f"Bearer {acc['token']}"}


def _auth_on(be, monkeypatch):
    # Real token resolution: only the protect flag is forced on, the user comes from
    # the bearer token through `_current_user_id`.
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)


def _upload(client, acc, name="tai lieu d1.md", body=b"# Chuong 1\n\nnoi dung"):
    r = client.post("/api/documents/upload", headers=_bearer(acc),
                    data={"file": (io.BytesIO(body), name)},
                    content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)
    return r.get_json()["document_id"]


# ── D01: revoked session or expired token is refused, nothing protected returned ──

def test_d01_revoked_session_gets_401_and_no_document_data(be, client, monkeypatch, accounts):
    _auth_on(be, monkeypatch)
    a = accounts()
    doc_id = _upload(client, a)
    ok = client.get("/api/documents", headers=_bearer(a))
    assert ok.status_code == 200 and doc_id in [d["document_id"] for d in ok.get_json()["documents"]]

    assert client.post("/auth/logout-all", headers=_bearer(a)).status_code in (200, 204)

    for path in ("/api/documents", f"/api/documents/{doc_id}", f"/api/documents/{doc_id}/chunks"):
        r = client.get(path, headers=_bearer(a))
        assert r.status_code == 401, (path, r.status_code)
        assert doc_id not in r.get_data(as_text=True), path


def test_d01_expired_token_gets_401_on_a_protected_route(be, client, monkeypatch, accounts):
    _auth_on(be, monkeypatch)
    a = accounts()
    doc_id = _upload(client, a)
    from app.domains.auth import tokens
    monkeypatch.setattr(tokens, "token_ttl_sec", lambda: -1)  # every token is past its age
    r = client.get(f"/api/documents/{doc_id}", headers=_bearer(a))
    assert r.status_code == 401
    assert doc_id not in r.get_data(as_text=True)


# ── D03b: reprocessing the same document serves the new version ───────────────

def _write_version(doc_id, texts):
    from app.domains.documents import repository as docs_repo
    from app.domains.documents.sections import build_sections
    headings = ["Chuong 1"] * len(texts)
    sections, keys = build_sections(headings)
    key_to_id = docs_repo.replace_sections(doc_id, sections)
    docs_repo.replace_chunks(doc_id, [
        {"chunk_index": i, "text": t, "heading": headings[i],
         "section_id": key_to_id.get(keys[i]), "embedding_id": str(100 + i)}
        for i, t in enumerate(texts)])


def test_d03b_reprocess_replaces_chunks_with_the_new_version(be, client, monkeypatch, accounts):
    _auth_on(be, monkeypatch)
    a = accounts()
    doc_id = _upload(client, a)
    _write_version(doc_id, ["phien ban cu mot", "phien ban cu hai", "phien ban cu ba"])
    old = client.get(f"/api/documents/{doc_id}/chunks", headers=_bearer(a)).get_json()
    old_ids = {c["chunk_id"] for c in old["chunks"]}

    _write_version(doc_id, ["phien ban moi mot", "phien ban moi hai"])
    new = client.get(f"/api/documents/{doc_id}/chunks", headers=_bearer(a)).get_json()
    texts = [c["text"] for c in new["chunks"]]
    assert new["total"] == 2
    assert texts == ["phien ban moi mot", "phien ban moi hai"]
    assert not any("cu" in t.split() for t in texts)
    assert old_ids.isdisjoint({c["chunk_id"] for c in new["chunks"]})


class _Pipeline:
    def __init__(self, enrich_nodes):
        self._nodes = enrich_nodes

    def skeleton(self, mm_input):
        return [{"id": "r", "parent": None, "kind": "root", "title": "Goc", "order": 0}], "headings"

    def enrich(self, mm_input, skeleton_nodes, progress_cb=None, cancel_cb=None, job_id=""):
        return skeleton_nodes + self._nodes, False

    def relations(self, nodes, cancel_cb=None, job_id=""):
        return [], False


_GOOD = [{"id": "a", "parent": "r", "kind": "section", "title": "Chuong 1",
          "chunk_refs": ["100"], "order": 1},
         {"id": "b", "parent": "a", "kind": "idea", "title": "Khai niem",
          "chunk_refs": ["101"], "order": 2}]


def _wire_map_job(monkeypatch, pipeline, name):
    import app.application.study_map_generation as uc
    import app.jobs.queue as queue_mod
    monkeypatch.setattr(uc, "collect_mindmap_input",
                        lambda meta, stems: {"title": name, "sources": stems,
                                             "chunks": [{"key": "100", "text": "x"}],
                                             "tree_sections": []})
    monkeypatch.setattr(uc, "_get_mindmap_pipeline", lambda: pipeline)

    def _sync(fn, args=(), queue=None, job_id=None, **kw):
        fn(*args)
        return {"mode": "sync"}
    monkeypatch.setattr(queue_mod, "enqueue_job", _sync)


def _generate(client, acc, doc_id, force=False):
    r = client.post("/api/study-maps/generate", headers=_bearer(acc),
                    json={"document_id": doc_id, "force": force})
    assert r.status_code == 202, r.get_data(as_text=True)
    return client.get(f"/api/study-maps/jobs/{r.get_json()['job_id']}",
                      headers=_bearer(acc)).get_json()


def test_d03b_map_regenerated_after_reprocess_links_only_new_chunks(be, client, monkeypatch,
                                                                     accounts):
    _auth_on(be, monkeypatch)
    a = accounts()
    name = "giao trinh d03b.md"
    doc_id = _upload(client, a, name=name)
    _write_version(doc_id, ["cu mot", "cu hai"])
    _wire_map_job(monkeypatch, _Pipeline(_GOOD), name)
    first = _generate(client, a, doc_id)
    assert first["status"] == "done", first
    old_chunk_ids = {c["chunk_id"] for c in client.get(
        f"/api/documents/{doc_id}/chunks", headers=_bearer(a)).get_json()["chunks"]}

    _write_version(doc_id, ["moi mot", "moi hai"])
    second = _generate(client, a, doc_id, force=True)
    assert second["status"] == "done", second
    m = client.get(f"/api/study-maps/{second['result']['map_id']}", headers=_bearer(a)).get_json()
    linked = {cid for n in m["nodes"] for cid in (n.get("chunk_ids") or [])}
    current = {c["chunk_id"] for c in client.get(
        f"/api/documents/{doc_id}/chunks", headers=_bearer(a)).get_json()["chunks"]}
    assert linked, "the new map must cite source chunks"
    assert linked <= current
    assert linked.isdisjoint(old_chunk_ids)


# ── D11: malformed model output is not published; valid map belongs to its source ─

def test_d11_all_malformed_nodes_fail_the_job_and_publish_nothing(be, client, monkeypatch,
                                                                  accounts):
    _auth_on(be, monkeypatch)
    a = accounts()
    name = "giao trinh d11.md"
    doc_id = _upload(client, a, name=name)
    _write_version(doc_id, ["noi dung mot", "noi dung hai"])
    broken = [{"id": "x", "parent": "missing", "kind": "idea", "title": "Mo coi", "order": 1},
              {"id": "y", "parent": "y", "kind": "idea", "title": "Tu tro", "order": 2},
              {"id": "z", "parent": "r", "kind": "idea", "title": "   ", "order": 3}]

    class _OnlyBroken(_Pipeline):
        def skeleton(self, mm_input):  # the root itself has no title either
            return [{"id": "r", "parent": None, "kind": "root", "title": "", "order": 0}], "h"

    _wire_map_job(monkeypatch, _OnlyBroken(broken), name)
    job = _generate(client, a, doc_id)
    assert job["status"] == "error" and job["error"], job
    maps = client.get(f"/api/documents/{doc_id}/study-maps",
                      headers=_bearer(a)).get_json()["study_maps"]
    assert [m["status"] for m in maps] == ["failed"]
    m = client.get(f"/api/study-maps/{maps[0]['map_id']}", headers=_bearer(a)).get_json()
    assert m.get("nodes", []) == []


def test_d11_mixed_output_publishes_only_valid_nodes_of_the_right_source(be, client,
                                                                         monkeypatch, accounts):
    _auth_on(be, monkeypatch)
    a = accounts()
    name = "giao trinh d11b.md"
    doc_id = _upload(client, a, name=name)
    _write_version(doc_id, ["noi dung mot", "noi dung hai"])
    mixed = _GOOD + [{"id": "x", "parent": "missing", "kind": "idea", "title": "Mo coi", "order": 3},
                     {"id": "z", "parent": "a", "kind": "idea", "title": "", "order": 4}]
    _wire_map_job(monkeypatch, _Pipeline(mixed), name)
    job = _generate(client, a, doc_id)
    assert job["status"] == "done", job
    m = client.get(f"/api/study-maps/{job['result']['map_id']}", headers=_bearer(a)).get_json()
    assert m["document_id"] == doc_id and m["status"] == "completed"
    titles = sorted(n["title"] for n in m["nodes"])
    assert titles == ["Chuong 1", "Goc", "Khai niem", "Mo coi"], "empty title dropped"
    ids = {n["node_id"] for n in m["nodes"]}
    root = next(n for n in m["nodes"] if n["parent_node_id"] is None)
    orphan = next(n for n in m["nodes"] if n["title"] == "Mo coi")
    assert orphan["parent_node_id"] == root["node_id"], "orphan re-attached to the root"
    assert all(n["parent_node_id"] is None or n["parent_node_id"] in ids for n in m["nodes"])
    current = {c["chunk_id"] for c in client.get(
        f"/api/documents/{doc_id}/chunks", headers=_bearer(a)).get_json()["chunks"]}
    assert {cid for n in m["nodes"] for cid in (n.get("chunk_ids") or [])} <= current

    b = accounts()
    assert client.get(f"/api/study-maps/{job['result']['map_id']}",
                      headers=_bearer(b)).status_code == 404


# ── D08: two real accounts; exporting another account's mind map is refused ──

def test_d08_other_account_cannot_export_or_download_a_mind_map(be, client, monkeypatch,
                                                                tmp_path, accounts):
    _auth_on(be, monkeypatch)
    monkeypatch.setenv("MINDMAPS_DB_PATH", str(tmp_path / "mindmaps.sqlite"))
    out = tmp_path / "exports"
    out.mkdir()
    from app.domains.jobs import export_jobs
    monkeypatch.setattr(export_jobs, "export_output_dir", lambda: out)
    from app.jobs import queue as queue_mod

    def _run_now(func, args=(), queue="ingest", job_id=None, **kw):
        func(*args)
        return {"mode": "thread"}
    monkeypatch.setattr(queue_mod, "enqueue_job", _run_now)

    a, b = accounts(), accounts()
    from app.domains.mindmap import store
    mid = f"d08-{uuid.uuid4().hex[:8]}"
    store.save_record({
        "id": mid, "schema_version": 2, "title": "Ban do cua A", "sources": ["doc_a"],
        "content_hash": uuid.uuid4().hex * 2, "created_at": "2026-12-26T00:00:00Z",
        "nodes": [{"id": "root", "parent": None, "kind": "root", "title": "Ban do cua A", "order": 0},
                  {"id": "c1", "parent": "root", "kind": "section", "title": "Kien truc", "order": 0}],
        "relations": [], "generator": {"degraded": False, "missing": []},
    }, user_id=a["user_id"])

    r = client.post(f"/mindmaps/{mid}/exports", headers=_bearer(b), json={"format": "pdf"})
    assert r.status_code == 404
    assert list(out.iterdir()) == [], "no file may be produced for the other account"

    own = client.post(f"/mindmaps/{mid}/exports", headers=_bearer(a), json={"format": "pdf"})
    assert own.status_code in (200, 201, 202), own.get_data(as_text=True)
    job_id = own.get_json()["job_id"]

    assert client.get(f"/mindmaps/exports/{job_id}", headers=_bearer(b)).status_code == 404
    dl = client.get(f"/mindmaps/exports/{job_id}/download", headers=_bearer(b))
    assert dl.status_code in (401, 404)
    assert not dl.data.startswith(b"%PDF"), "no PDF bytes for the other account"
    mine = client.get(f"/mindmaps/exports/{job_id}/download", headers=_bearer(a))
    assert mine.status_code == 200 and mine.data.startswith(b"%PDF")
