"""S3/S4 registry-only scaling receipt on a guarded, disposable PostgreSQL DB.

No providers, application traffic, production data, cache or service activation.
The ordinary CI fixture can execute this test and retain the receipt in JUnit.
"""
from __future__ import annotations

import json
import math
import os
import platform
import statistics
import time
import uuid
from urllib.parse import urlsplit

import pytest
import sqlalchemy as sa

from app import db as app_db
from app.domains.documents.public_registry import PublicDocument, PublicSnapshot, read_public_registry
from shared.source_id import canonical_source_stem
from tests._owner_db import owner_url
from tests.test_review_item_archive_migration import _fresh_database, _run_on

N = 10_000
PUBLIC = 100
WARMUPS = 3
SAMPLES = 20
PREFIX = "00000000-0000-4000-8000-"


def _measure(expected):
    """Full call, including normal session checkout/execute/fetch/project/close."""
    for _ in range(WARMUPS):
        assert read_public_registry() == expected
    samples = []
    for _ in range(SAMPLES):
        started = time.perf_counter_ns()
        actual = read_public_registry()
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        assert actual == expected
        samples.append(elapsed_ms)
    ordered = sorted(samples)
    return {
        "documents_total": N,
        "public_documents": len(expected.documents),
        "catalog_generation": expected.generation,
        "warmups": WARMUPS,
        "measured_calls": len(samples),
        "samples_ms": samples,
        "median_ms": statistics.median(samples),
        "p95_ms_nearest_rank": ordered[math.ceil(.95 * len(ordered)) - 1],
        "min_ms": ordered[0],
        "max_ms": ordered[-1],
    }


def test_s34_disposable_registry_measurement(monkeypatch, record_testsuite_property):
    if not (os.getenv("TEST_DATABASE_URL") or "").startswith(("postgres://", "postgresql://")):
        pytest.skip("requires disposable PostgreSQL TEST_DATABASE_URL")
    from shared.migration_guard import CHE_DO_TEST, chuan_hoa_driver, kiem_tra_dich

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
                migration = _run_on(url, "alembic", "upgrade", "20261224_public_catalog")
                assert migration.returncode == 0, migration.stdout + migration.stderr

                # Normal application engine and session_scope on the disposable DB.
                # Restore the suite's existing engine/session factory afterwards;
                # do not reset/dispose the suite's other connections.
                with monkeypatch.context() as patch:
                    patch.setenv("TEST_DATABASE_URL", url)
                    patch.setattr(app_db, "_engine", None)
                    patch.setattr(app_db, "_SessionFactory", None)
                    engine = app_db.get_engine()
                    try:
                        uid = str(uuid.uuid4())
                        with engine.begin() as c:
                            actual_db = c.execute(sa.text("SELECT current_database()")).scalar_one()
                            assert actual_db == target
                            kiem_tra_dich(url, CHE_DO_TEST, live_db_name=actual_db)
                            assert c.execute(sa.text("SELECT count(*) FROM documents")).scalar_one() == 0
                            pg_version = c.execute(sa.text("SHOW server_version")).scalar_one()
                            reader_role = dict(c.execute(sa.text(
                                "SELECT current_user AS effective_role, session_user AS login_role, "
                                "r.rolsuper AS superuser, r.rolbypassrls AS bypass_rls, "
                                "(SELECT tableowner FROM pg_tables WHERE schemaname='public' "
                                "AND tablename='documents') = current_user AS documents_owner "
                                "FROM pg_roles AS r WHERE r.rolname=current_user"
                            )).mappings().one())
                            assert reader_role["documents_owner"] is True
                            assert reader_role["effective_role"] == reader_role["login_role"]
                            c.execute(sa.text(
                                "INSERT INTO users(id,full_name,email,password_hash) "
                                "VALUES (:uid,'synthetic scale fixture',:email,'not-a-password')"
                            ), {"uid": uid, "email": uid + "@example.invalid"})
                            c.execute(sa.text(
                                "INSERT INTO documents(id,user_id,title,file_type,file_path,status) "
                                "SELECT CAST(:prefix || lpad(CAST(i AS text),12,'0') AS uuid), "
                                "CAST(:uid AS uuid), 'sec04-scale-' || lpad(CAST(i AS text),5,'0') || '.txt', "
                                "'txt','synthetic-fixture','completed' "
                                "FROM generate_series(1,:n) AS s(i)"
                            ), {"prefix": PREFIX, "uid": uid, "n": N})
                            assert tuple(c.execute(sa.text(
                                "SELECT count(*), count(*) FILTER (WHERE visibility='public'), "
                                "count(DISTINCT title) FROM documents"
                            )).one()) == (N, 0, N)
                        private = _measure(PublicSnapshot(0))
                        # A fixture owner transaction only, not a runtime publication writer.
                        expected = PublicSnapshot(1, tuple(
                            PublicDocument(PREFIX + f"{i:012d}", 1,
                                           canonical_source_stem(f"sec04-scale-{i:05d}.txt"))
                            for i in range(1, PUBLIC + 1)
                        ))
                        with engine.begin() as c:
                            updated = c.execute(sa.text(
                                "UPDATE documents SET visibility='public',visibility_revision=1 "
                                "WHERE id <= CAST(:last AS uuid)"
                            ), {"last": PREFIX + f"{PUBLIC:012d}"})
                            assert updated.rowcount == PUBLIC
                            assert c.execute(sa.text(
                                "UPDATE public_catalog_generation SET generation=1 WHERE singleton=1"
                            )).rowcount == 1
                            assert tuple(c.execute(sa.text(
                                "SELECT count(*), count(*) FILTER (WHERE visibility='public') FROM documents"
                            )).one()) == (N, PUBLIC)
                        one_percent = _measure(expected)
                        receipt = {
                            "scope": "disposable synthetic registry-only; owner DB role; not request/production latency",
                            "postgresql_version": pg_version,
                            "python": platform.python_version(),
                            "machine": platform.machine(),
                            "os": platform.system(),
                            "sqlalchemy": sa.__version__,
                            "reader_role": reader_role,
                            "pool_class": type(engine.pool).__name__,
                            "pool_size": engine.pool.size(),
                            "logical_cpu_count": os.cpu_count(),
                            "cpu_affinity_count": (len(os.sched_getaffinity(0))
                                                   if hasattr(os, "sched_getaffinity") else None),
                            "all_private": private,
                            "one_percent_public": one_percent,
                        }
                        # JUnit testsuite property (valid under the default xunit2 family; a test-case
                        # property is dropped there) retains actual sample timings even without
                        # pytest stdout capture on success. No threshold or SLA assertion.
                        encoded = json.dumps(receipt, sort_keys=True)
                        record_testsuite_property("sec04_s34_registry_measurement", encoded)
                        print("SEC04_S34_REGISTRY_MEASUREMENT " + encoded)
                    finally:
                        engine.dispose()
    finally:
        source_engine.dispose()
