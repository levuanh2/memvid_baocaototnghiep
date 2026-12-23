"""M1 #365: repository.max_numeric_embedding_id on PostgreSQL (Dot Business 8003125064).

Empty, soft-deleted, non-numeric, 19-digit and out-of-range ids, an unreadable database, and
the store's floor on the LangChain path. Writes to the TEST database only (can_db_test)."""
from __future__ import annotations

import uuid

import pytest


@pytest.fixture()
def pg(can_db_test):
    """Rows of its own only: nothing else in the test database is deleted (Dot Business
    8004044106). The ids each test inserts sit above whatever the database already holds."""
    from sqlalchemy import text
    from app.db import get_engine
    from app.domains.documents import repository
    eng = get_engine()
    uid = str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("INSERT INTO users(id, full_name, email, password_hash, role) "
                       "VALUES (:id, 'Floor', :em, 'x', 'learner')"), {"id": uid, "em": f"floor-{uid}@example.invalid"})
    base = repository.max_numeric_embedding_id()
    try:
        yield eng, uid, (base if base is not None else -1)
    finally:
        with eng.begin() as c:
            c.execute(text("DELETE FROM document_chunks WHERE document_id IN "
                           "(SELECT id FROM documents WHERE user_id = :u)"), {"u": uid})
            c.execute(text("DELETE FROM documents WHERE user_id = :u"), {"u": uid})
            c.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})


def _doc(eng, uid, status, ids):
    from sqlalchemy import text
    did = str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("INSERT INTO documents(id, user_id, title, file_type, file_path, status) "
                       "VALUES (:id, :uid, 'Doc', 'txt', 'p', :st)"), {"id": did, "uid": uid, "st": status})
        for i, e in enumerate(ids):
            c.execute(text("INSERT INTO document_chunks(id, document_id, chunk_index, text, embedding_id) "
                           "VALUES (:id, :did, :i, 'x', :e)"), {"id": str(uuid.uuid4()), "did": did, "i": i, "e": e})
    return did


def test_empty_table(pg):
    from app.domains.documents import repository
    _, _, base = pg
    if base != -1:
        pytest.skip("the test database already holds numeric chunk ids")
    assert repository.max_numeric_embedding_id() is None


def test_soft_deleted_rows_keep_their_ids(pg):
    from app.domains.documents import repository
    eng, uid, base = pg
    _doc(eng, uid, "completed", [str(base + 3)])
    _doc(eng, uid, "deleted", [str(base + 41)])
    assert repository.max_numeric_embedding_id() == base + 41


def test_non_numeric_and_null_ids_are_ignored(pg):
    from app.domains.documents import repository
    eng, uid, base = pg
    _doc(eng, uid, "completed", [str(base + 7), "abc", "12a", "-5", None, ""])
    assert repository.max_numeric_embedding_id() == base + 7


def test_nineteen_digit_ids_inside_int64(pg):
    from app.domains.documents import repository
    eng, uid, base = pg
    _doc(eng, uid, "completed", [str(base + 9), str(2**63 - 1)])
    assert repository.max_numeric_embedding_id() == 2**63 - 1


def test_id_above_int64_is_refused(pg):
    from app.domains.documents import repository
    eng, uid, base = pg
    _doc(eng, uid, "completed", [str(2**63)])
    with pytest.raises(ValueError):
        repository.max_numeric_embedding_id()


def test_unreadable_database_raises_not_configured_error(can_db_test, monkeypatch):
    import app.db as db
    from app.domains.documents import repository
    from app.domains.vectorstore import store
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql://u:p@127.0.0.1:1/memvid_test")
    db.reset_engine()
    try:
        with pytest.raises(Exception) as exc:
            repository.max_numeric_embedding_id()
        assert not isinstance(exc.value, db.DatabaseNotConfigured)
        with pytest.raises(Exception):
            store._chunk_id_floor()
    finally:
        monkeypatch.undo()
        db.reset_engine()


def test_lc_path_numbers_above_postgres(pg, tmp_path, monkeypatch):
    from langchain_core.embeddings import Embeddings
    import app.domains.vectorstore.store as store
    eng, uid, base = pg
    _doc(eng, uid, "deleted", [str(base + 11)])

    class FakeEmb(Embeddings):
        def embed_documents(self, texts):
            return [[float(i + 1), 0.0, 0.0] for i, _ in enumerate(texts)]

        def embed_query(self, text):
            return [1.0, 0.0, 0.0]

    monkeypatch.setenv("USE_LC_VECTOR_STORE", "1")
    monkeypatch.setattr(store, "INDEX_DIR", tmp_path)
    monkeypatch.setattr(store, "INDEX_PATH", str(tmp_path / "index.faiss"))
    monkeypatch.setattr(store, "META_PATH", str(tmp_path / "index.json"))
    monkeypatch.setattr(store, "get_embeddings", lambda: FakeEmb())
    monkeypatch.setattr(store, "_skip_faiss_in_ci", lambda: False)
    ids = store.append_chunks_to_lc_index(["a", "b"], custom_metadata=[{"source_id": "s"}] * 2)
    assert list(ids) == [base + 12, base + 13]
