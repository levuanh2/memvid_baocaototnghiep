"""Local canonical publication tests. All data, storage and embeddings are synthetic."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from langchain_core.embeddings import Embeddings

from app.domains.vectorstore import generation_catalog as gc
from app.domains.vectorstore import allowlist, persistence, store
from tests.test_index_persistence import KhoGia
from scripts import stage_generation as maintenance


class LocalVectors(Embeddings):
    def embed_documents(self, texts):
        return [[1., 0.] if text.startswith("A") else [0., 1.] for text in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    from app.clients import llm_factory

    identity = {"embedding_provider": "local", "embedding_model_name": "fixture",
                "embedding_strategy": "encode"}
    monkeypatch.setattr(llm_factory, "embedding_identity", lambda: identity.copy())
    monkeypatch.setattr(store, "embedding_identity", lambda: identity.copy())
    monkeypatch.setattr(llm_factory, "get_embeddings", LocalVectors)
    monkeypatch.setattr(allowlist, "tai", lambda: {
        "d": {"classification": allowlist.CONFIRMED_PRODUCTION, "eligible_for_index": True}})
    root = tmp_path / "catalog"
    return root, gc.initialize(root)


def rows(label):
    return [{"document_id": "d", "chunk_id": str(i), "source_stem": "fixture",
             "text": f"{label} {i}", "ingest_origin": "production"} for i in range(2)]


def publish(root, parent, revision=1, label="A"):
    staged = maintenance.stage(root, expected=parent, revision=revision, rows=rows(label))
    return gc.publish(root, staged)


def test_real_publish_restore_and_restart(catalog, tmp_path):
    root, parent = catalog
    with pytest.raises(gc.PublicationError):
        gc.read(root)
    with pytest.raises(FileExistsError):
        gc.initialize(root)
    first = publish(root, parent)
    a = gc.read(root)
    assert a.generation == first and a.revision == 1
    assert json.loads(a.metadata)["0"]["text"] == "A 0"
    # New interpreter without provider configuration or in-process state.
    code = ("from pathlib import Path; import sys; "
            "from app.domains.vectorstore.generation_catalog import read; "
            "print(read(Path(sys.argv[1])).generation)")
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    assert subprocess.check_output([sys.executable, "-c", code, str(root)],
                                   env=env, text=True, timeout=20).strip().endswith(first)
    second = publish(root, first, 2, "B")
    assert first != second and gc.read(root).generation == second
    assert json.loads(gc.read(root).metadata)["0"]["text"] == "B 0"
    # Export an already pinned copy into disposable directories only.
    src, dest = tmp_path / "src", tmp_path / "dest"
    src.mkdir()
    for name, data in a.files().items():
        (src / name).write_bytes(data)
    storage = KhoGia()
    persistence.publish(src, storage=storage, slug="fixture")
    result = persistence.restore(thu_muc=dest, storage=storage, slug="fixture")
    assert result["restored"] and persistence.doc_artifact(dest) == a.files()
    assert gc.head(root) == second


@pytest.mark.parametrize("mode", ["empty", "origin", "filtered", "duplicate", "blank"])
def test_bad_input_does_not_replace(catalog, mode):
    root, parent = catalog
    first = publish(root, parent)
    proposed = rows("B")
    if mode == "empty":
        proposed.clear()
    elif mode == "origin":
        proposed[0]["ingest_origin"] = "local"
    elif mode == "filtered":
        proposed[0]["document_id"] = "not-listed"
    elif mode == "duplicate":
        proposed[1]["chunk_id"] = "0"
    else:
        proposed[0]["text"] = " "
    with pytest.raises(gc.PublicationError):
        maintenance.stage(root, expected=first, revision=2, rows=proposed)
    assert gc.head(root) == first


@pytest.mark.parametrize("revision", [1, 0, -1, True, None])
def test_revision_fence(catalog, revision):
    root, parent = catalog
    first = publish(root, parent)
    with pytest.raises(gc.PublicationError):
        publish(root, first, revision)
    with pytest.raises(gc.Conflict):
        publish(root, parent, 2)
    assert gc.head(root) == first


def test_competing_writers(catalog, monkeypatch):
    root, parent = catalog
    ready = Barrier(2, timeout=10)
    build = maintenance.stage

    def coordinated(*args, **kwargs):
        files = build(*args, **kwargs)
        ready.wait()
        return files

    monkeypatch.setattr(maintenance, "stage", coordinated)

    def compete(label):
        try:
            return publish(root, parent, 1, label)
        except gc.Conflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(compete, ("A", "B")))
    assert results.count(None) == 1
    assert gc.head(root) == next(r for r in results if r)


def test_transaction_rolls_back_on_readback_failure(catalog, monkeypatch):
    root, parent = catalog
    first = publish(root, parent)
    old = gc.read(root)
    original = gc._head

    def reject_second(db):
        result = original(db)
        if result[1] == 2:
            raise gc.PublicationError("synthetic readback failure")
        return result

    monkeypatch.setattr(gc, "_head", reject_second)
    with pytest.raises(gc.PublicationError, match="readback"):
        publish(root, first, 2, "B")
    monkeypatch.setattr(gc, "_head", original)
    assert gc.read(root) == old


@pytest.mark.parametrize("member", ["vectors", "docstore", "metadata", "descriptor"])
def test_corrupt_catalog_is_never_repaired_implicitly(catalog, member):
    root, parent = catalog
    first = publish(root, parent)
    db = sqlite3.connect(root / "generations.sqlite")
    try:
        with db:
            db.execute(f"UPDATE head SET {member} = ?", (b"invalid",))
    finally:
        db.close()
    with pytest.raises(gc.PublicationError):
        gc.read(root)
    with pytest.raises(gc.PublicationError):
        publish(root, first, 2)


def test_missing_catalog_and_read_only_override(catalog, tmp_path):
    root, parent = catalog
    with pytest.raises(sqlite3.OperationalError):
        gc.read(tmp_path)
    assert not (tmp_path / "generations.sqlite").exists()
    with store.read_only_index_override(tmp_path):
        with pytest.raises(RuntimeError):
            publish(root, parent)
    assert gc.head(root) == parent


def test_process_exit_before_commit(catalog):
    root, parent = catalog
    first = publish(root, parent)
    code = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute('BEGIN IMMEDIATE')
db.execute('UPDATE head SET metadata=zeroblob(65536)')
os._exit(17)
"""
    result = subprocess.run([sys.executable, "-c", code, str(root / "generations.sqlite")],
                            timeout=20, check=False)
    assert result.returncode == 17
    assert gc.head(root) == first
    assert publish(root, first, 2, "B") != first


@pytest.mark.parametrize("mode", ["sidecar", "missing", "metadata", "index.faiss", "index.pkl", "legacy"])
def test_partial_build_never_advances(catalog, monkeypatch, mode):
    root, parent = catalog
    first = publish(root, parent)
    old = gc.read(root).files()
    promote = maintenance.rebuild.thang_cap

    def incomplete(staging, active, **kwargs):
        result = promote(staging, active, **kwargs)
        stage = active
        if mode == "sidecar":
            (stage / "chunks.sqlite").write_bytes(b"untracked")
        elif mode == "missing":
            (stage / "index.pkl").rename(stage.parent / "withheld")
        elif mode in old:
            (stage / mode).write_bytes(old[mode])
        else:
            meta = json.loads((stage / "index.json").read_bytes())
            if mode == "legacy":
                meta["__meta__"]["version"] = "1.1"
            else:
                meta["0"]["text"] = "other"
            (stage / "index.json").write_text(json.dumps(meta))
        return result

    monkeypatch.setattr(maintenance.rebuild, "thang_cap", incomplete)
    with pytest.raises(gc.PublicationError):
        publish(root, first, 2, "B")
    assert gc.head(root) == first
    assert not list(root.glob("build-*"))


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 1e100])
def test_invalid_embeddings(catalog, monkeypatch, value):
    root, parent = catalog
    monkeypatch.setattr(LocalVectors, "embed_documents",
                        lambda self, texts: [[value, 0.] for _ in texts])
    with pytest.raises(gc.PublicationError, match="float32"):
        publish(root, parent)
    assert gc.head(root) == parent


def test_nonlocal_provider_rejected_before_embedding(catalog, monkeypatch):
    from app.clients import llm_factory

    root, parent = catalog
    monkeypatch.setattr(llm_factory, "embedding_identity", lambda: {"embedding_provider": "remote"})
    monkeypatch.setattr(llm_factory, "get_embeddings", lambda: pytest.fail("unexpected provider"))
    with pytest.raises(gc.PublicationError, match="local embedding"):
        publish(root, parent)
    assert gc.head(root) == parent


def test_passive_catalog_never_calls_builder_or_provider(catalog, monkeypatch):
    root, parent = catalog
    staged = maintenance.stage(root, expected=parent, revision=1, rows=rows("A"))
    assert gc.head(root) == parent

    def forbidden(*args, **kwargs):
        pytest.fail("passive catalog invoked maintenance or inference")

    monkeypatch.setattr(maintenance.rebuild, "rebuild_index_tu_postgres", forbidden)
    monkeypatch.setattr(maintenance.llm_factory, "get_embeddings", forbidden)
    monkeypatch.setattr(maintenance.llm_factory, "embedding_identity", forbidden)
    monkeypatch.setattr(maintenance.FAISS, "load_local", forbidden)
    assert gc.publish(root, staged) == staged.bundle.generation
    assert gc.read(root) == staged.bundle
    with pytest.raises(gc.Conflict):
        gc.publish(root, staged)


@pytest.mark.parametrize("field", ["docstore", "vectors", "metadata", "revision", "parent", "count"])
def test_stage_binding(catalog, field):
    root, parent = catalog
    staged = maintenance.stage(root, expected=parent, revision=1, rows=rows("A"))
    if field in ("parent", "count"):
        changed = replace(staged, **{field: "other" if field == "parent" else 1})
    else:
        changed = replace(staged, bundle=replace(staged.bundle, **{
            field: 2 if field == "revision" else b"replacement"}))
    with pytest.raises(gc.PublicationError):
        gc.publish(root, changed)
    assert gc.head(root) == parent
