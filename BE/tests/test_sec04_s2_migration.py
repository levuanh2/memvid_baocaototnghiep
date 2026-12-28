"""Real S2 migration and registry snapshot on a unique guarded disposable DB."""
from __future__ import annotations

import os
import uuid
from urllib.parse import urlsplit

import pytest
import sqlalchemy as sa

from tests._owner_db import owner_url
from tests.test_review_item_archive_migration import _fresh_database, _run_on
from app.domains.documents.public_registry import SQL, project_rows, PublicSnapshot, PublicDocument
from shared.source_id import canonical_source_stem

PREVIOUS = "20261224_document_visibility"
HEAD = "20261224_public_catalog"


def migrate(url, *args):
    result = _run_on(url, "alembic", *args)
    assert result.returncode == 0, result.stdout + result.stderr


def test_s2_disposable_registry_schema_and_snapshot():
    if not (os.getenv("TEST_DATABASE_URL") or "").startswith(("postgres://", "postgresql://")):
        pytest.skip("requires disposable PostgreSQL TEST_DATABASE_URL")
    from shared.migration_guard import chuan_hoa_driver, kiem_tra_dich, CHE_DO_TEST

    source = owner_url()
    kiem_tra_dich(source, CHE_DO_TEST)
    source_engine = sa.create_engine(chuan_hoa_driver(source), poolclass=sa.pool.NullPool)
    try:
        with source_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as owner:
            source_name = owner.execute(sa.text("SELECT current_database()")).scalar_one()
            kiem_tra_dich(source, CHE_DO_TEST, live_db_name=source_name)
            with _fresh_database(owner) as url:
                target = urlsplit(url).path.lstrip("/")
                assert target.startswith("mig_") and target.endswith("_test") and target != source_name
                kiem_tra_dich(url, CHE_DO_TEST)
                migrate(url, "upgrade", PREVIOUS)
                eng = sa.create_engine(chuan_hoa_driver(url), poolclass=sa.pool.NullPool)
                uid, did = str(uuid.uuid4()), str(uuid.uuid4())
                params = {"uid": uid, "id": did, "email": uid + "@example.invalid"}
                try:
                    with eng.begin() as c:
                        assert c.execute(sa.text("SELECT current_database()")).scalar_one() == target
                        c.execute(sa.text(
                            "INSERT INTO users(id,full_name,email,password_hash) "
                            "VALUES(:uid,'synthetic',:email,'x')"
                        ), params)
                        c.execute(sa.text(
                            "INSERT INTO documents(id,user_id,title,file_type,file_path,status) "
                            "VALUES(:id,:uid,'s2-test.txt','txt','fixture','completed')"
                        ), params)
                    migrate(url, "upgrade", HEAD)
                    with eng.begin() as c:
                        assert c.execute(sa.text(
                            "SELECT visibility,visibility_revision FROM documents WHERE id=:id"
                        ), params).one() == ("private", None)
                        assert next(col for col in sa.inspect(c).get_columns("documents")
                                    if col["name"] == "visibility_revision")["default"] is None
                        assert project_rows(c.execute(sa.text(SQL)).mappings()) == PublicSnapshot(0)
                        with pytest.raises(sa.exc.IntegrityError), c.begin_nested():
                            c.execute(sa.text("UPDATE documents SET visibility='public' WHERE id=:id"), params)
                    expected = PublicSnapshot(1, (PublicDocument(did, 1, canonical_source_stem("s2-test.txt")),))
                    # Disposable synthetic owner transaction, not a runtime publication writer.
                    with eng.connect() as reader, eng.connect() as writer:
                        assert reader.get_isolation_level() == "READ COMMITTED"
                        assert project_rows(reader.execute(sa.text(SQL)).mappings()) == PublicSnapshot(0)
                        with writer.begin():
                            writer.execute(sa.text(
                                "UPDATE documents SET visibility='public',visibility_revision=1 WHERE id=:id"
                            ), params)
                            writer.execute(sa.text("UPDATE public_catalog_generation SET generation=1 WHERE singleton=1"))
                            assert project_rows(reader.execute(sa.text(SQL)).mappings()) == PublicSnapshot(0)
                        assert project_rows(reader.execute(sa.text(SQL)).mappings()) == expected
                    migrate(url, "stamp", PREVIOUS)
                    migrate(url, "upgrade", HEAD)
                    with eng.begin() as c:
                        assert project_rows(c.execute(sa.text(SQL)).mappings()) == expected
                        # Synthetic fixture reset only, not production downgrade/recovery.
                        c.execute(sa.text("UPDATE documents SET visibility='private',visibility_revision=NULL WHERE id=:id"),
                                  params)
                    migrate(url, "downgrade", PREVIOUS)
                    with eng.connect() as c:
                        assert not sa.inspect(c).has_table("public_catalog_generation")
                        assert "visibility_revision" not in {col["name"] for col in sa.inspect(c).get_columns("documents")}
                        assert c.execute(sa.text("SELECT visibility FROM documents WHERE id=:id"), params).scalar_one() == "private"
                    migrate(url, "upgrade", HEAD)
                    with eng.connect() as c:
                        assert project_rows(c.execute(sa.text(SQL)).mappings()) == PublicSnapshot(0)
                finally:
                    eng.dispose()
    finally:
        source_engine.dispose()
