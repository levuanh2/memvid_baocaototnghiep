"""SEC-04 S1 real PostgreSQL migration: no live or shared DB DDL.

The fixture creates a fresh uniquely named *_test database on the existing
guarded local test server; all synthetic rows and schema changes stay there.
"""
from __future__ import annotations

import os
import uuid

import pytest
import sqlalchemy as sa

from tests._owner_db import owner_url
from tests.test_review_item_archive_migration import _fresh_database, _run_on

PREVIOUS = "20261208_v7_preferences"
HEAD = "20261224_document_visibility"


def _alembic(url, *args):
    result = _run_on(url, "alembic", *args)
    assert result.returncode == 0, result.stdout + result.stderr


def _version(conn):
    return conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()


def _insert(conn, user_id, *, visibility=None, explicit=False):
    doc_id = str(uuid.uuid4())
    extra_col = ", visibility" if explicit else ""
    extra_val = ", :visibility" if explicit else ""
    conn.execute(sa.text(
        "INSERT INTO documents (id,user_id,title,file_type,file_path,status"
        + extra_col + ") VALUES (:id,:user,'synthetic','txt','synthetic','completed'"
        + extra_val + ")"
    ), {"id": doc_id, "user": user_id, "visibility": visibility})
    return doc_id


def test_document_visibility_upgrade_replay_and_downgrade():
    if not (os.getenv("TEST_DATABASE_URL") or "").startswith(
        ("postgres://", "postgresql://")
    ):
        pytest.skip("requires disposable PostgreSQL TEST_DATABASE_URL")

    from shared.migration_guard import chuan_hoa_driver, kiem_tra_dich, CHE_DO_TEST
    from urllib.parse import urlsplit

    # Refuse production/shared destinations before connecting or issuing DDL.
    source_url = owner_url()
    kiem_tra_dich(source_url, CHE_DO_TEST)
    with sa.create_engine(chuan_hoa_driver(source_url), poolclass=sa.pool.NullPool).connect().execution_options(
        isolation_level="AUTOCOMMIT"
    ) as owner:
        source_name = owner.execute(sa.text("SELECT current_database()")).scalar_one()
        kiem_tra_dich(source_url, CHE_DO_TEST, live_db_name=source_name)
        with _fresh_database(owner) as url:
            kiem_tra_dich(url, CHE_DO_TEST)
            target_name = urlsplit(url).path.lstrip("/")
            assert target_name.startswith("mig_") and target_name.endswith("_test")
            assert target_name != source_name
            _alembic(url, "upgrade", PREVIOUS)
            engine = sa.create_engine(chuan_hoa_driver(url), poolclass=sa.pool.NullPool)
            uid = str(uuid.uuid4())
            try:
                with engine.begin() as c:
                    assert c.execute(sa.text("SELECT current_database()")).scalar_one() == target_name
                    assert _version(c) == PREVIOUS
                    assert "visibility" not in {x["name"] for x in sa.inspect(c).get_columns("documents")}
                    c.execute(sa.text(
                        "INSERT INTO users(id,full_name,email,password_hash) "
                        "VALUES (:id,'synthetic','s1@example.invalid','not-a-password')"
                    ), {"id": uid})
                    old = _insert(c, uid)
                _alembic(url, "upgrade", "head")
                with engine.begin() as c:
                    assert _version(c) == HEAD
                    assert c.execute(sa.text("SELECT visibility FROM documents WHERE id=:id"),
                                     {"id": old}).scalar_one() == "private"
                    implicit = _insert(c, uid)
                    public = _insert(c, uid, visibility="public", explicit=True)
                    private = _insert(c, uid, visibility="private", explicit=True)
                    assert {str(row[0]): row[1] for row in c.execute(sa.text("SELECT id,visibility FROM documents"))} == {
                        old:"private", implicit:"private", public:"public", private:"private"
                    }
                    for bad in (None, "", "PUBLIC", "unknown"):
                        with pytest.raises(sa.exc.IntegrityError), c.begin_nested():
                            _insert(c, uid, visibility=bad, explicit=True)
                    for bad in (None, "PUBLIC"):
                        with pytest.raises(sa.exc.IntegrityError), c.begin_nested():
                            c.execute(sa.text("UPDATE documents SET visibility=:bad WHERE id=:id"),
                                      {"bad": bad, "id": old})
                # Historical migration tests intentionally stamp earlier revisions
                # on the current schema, so reapplication must preserve explicit values.
                _alembic(url, "stamp", PREVIOUS)
                _alembic(url, "upgrade", "head")
                with engine.connect() as c:
                    assert _version(c) == HEAD
                    assert c.execute(sa.text("SELECT visibility FROM documents WHERE id=:id"),
                                     {"id": public}).scalar_one() == "public"
                _alembic(url, "downgrade", PREVIOUS)
                with engine.connect() as c:
                    assert _version(c) == PREVIOUS
                    assert "visibility" not in {x["name"] for x in sa.inspect(c).get_columns("documents")}
                    assert {str(x[0]) for x in c.execute(sa.text("SELECT id FROM documents"))} == {
                        old, implicit, public, private
                    }
                    assert "ck_documents_visibility" not in {
                        x["name"] for x in sa.inspect(c).get_check_constraints("documents")
                    }
                _alembic(url, "upgrade", "head")
                with engine.connect() as c:
                    assert _version(c) == HEAD
                    assert c.execute(sa.text("SELECT count(*) FROM documents WHERE visibility='private'")).scalar_one() == 4
            finally:
                engine.dispose()
