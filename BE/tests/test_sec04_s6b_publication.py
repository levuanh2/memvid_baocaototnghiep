"""S6b real PostgreSQL owner transactions; no product/transport wiring, fake data."""
from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.domains.documents.public_publication import PublicPublication, PublicationRefused
from app.domains.documents.public_registry import PublicSnapshot
from shared.interfaces.rag import PublicRegistryScope
from shared.migration_guard import chuan_hoa_driver, kiem_tra_dich, CHE_DO_TEST
from tests._owner_db import owner_url
from tests.test_review_item_archive_migration import _fresh_database, _run_on

HEAD = "20261228_public_boundary"


def uid():
    return str(uuid4())


@pytest.fixture
def db():
    if not (os.getenv("TEST_DATABASE_URL") or "").startswith(("postgres://", "postgresql://")):
        pytest.skip("requires disposable PostgreSQL TEST_DATABASE_URL")
    url = owner_url()
    kiem_tra_dich(url, CHE_DO_TEST)
    admin = sa.create_engine(chuan_hoa_driver(url), poolclass=sa.pool.NullPool)
    try:
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as owner:
            with _fresh_database(owner) as target:
                kiem_tra_dich(target, CHE_DO_TEST)
                result = _run_on(target, "alembic", "upgrade", HEAD)
                assert result.returncode == 0, result.stdout + result.stderr
                engine = sa.create_engine(chuan_hoa_driver(target), poolclass=sa.pool.NullPool)
                try:
                    with engine.begin() as c:
                        user = uid()
                        c.execute(sa.text("INSERT INTO users(id,full_name,email,password_hash) "
                                          "VALUES(:id,'synthetic',:email,'x')"),
                                  {"id": user, "email": user + "@example.invalid"})
                        ids = [uid(), uid(), uid()]
                        for i, doc in enumerate(ids):
                            c.execute(sa.text("INSERT INTO documents(id,user_id,title,file_type,file_path,status) "
                                              "VALUES(:doc,:user,:title,'txt','fixture','completed')"),
                                      {"doc": doc, "user": user, "title": f"synthetic-{i}.txt"})
                            c.execute(sa.text("INSERT INTO document_chunks(id,document_id,chunk_index,text) "
                                              "VALUES(:id,:doc,0,:text)"),
                                      {"id": uid(), "doc": doc, "text": f"synthetic text {i}"})
                    yield engine, ids
                finally:
                    engine.dispose()
    finally:
        admin.dispose()


def grant(service, manifest, rows, *, holder=None, unit=None, scope=None):
    rows = tuple(rows)
    if scope is None:
        scope = PublicRegistryScope.checked(manifest.generation, sorted({
            (r.document_id, r.visibility_revision, r.video_stem) for r in rows}))
    return service.grant(unit_id=unit or uid(), holder=holder or uid(), generation=manifest.generation,
                         manifest_sha256=manifest.manifest_sha256, scope=scope, evidence=rows)


def read(service):
    snapshot, store, manifest = service.current_projection()
    return snapshot, store, manifest


def test_default_off_and_complete_publication_withdrawal_lifecycle(db):
    engine, (one, two, private) = db
    disabled = PublicPublication(engine)
    with pytest.raises(PublicationRefused, match="DISABLED"):
        disabled.publish(one)
    s = PublicPublication(engine, enabled=True)
    assert read(s)[0] == PublicSnapshot(0)
    first = s.publish(one)
    second = s.publish(two)
    assert (first.generation, second.generation) == (1, 2)
    snap, store, manifest = read(s)
    assert manifest == second
    assert {d.document_id for d in snap.documents} == {one, two}
    assert all(r.document_id != private for r in store._chunks.values())
    rows = tuple(store._chunks.values())
    assert grant(s, first, rows) is None
    assert grant(s, manifest, [replace(rows[0], text="wrong")]) is None
    assert grant(s, manifest, []) is None
    assert grant(s, manifest, [rows[0], rows[0]]) is None
    narrow = PublicRegistryScope.checked(manifest.generation, [
        (rows[0].document_id, rows[0].visibility_revision, rows[0].video_stem)])
    assert grant(s, manifest, rows, scope=narrow) is None
    assert grant(s, manifest, [rows[0]], scope=PublicRegistryScope.checked(None)) is None
    holder, unit = uid(), uid()
    lease = grant(s, manifest, rows, holder=holder, unit=unit)
    assert lease and lease.documents == tuple(sorted(manifest.documents))
    assert grant(s, manifest, [rows[0]], holder=holder, unit=unit) is None
    # Withdraw non-max first. New admission excludes it immediately, but the
    # effective private commit cannot occur while the earlier unit is outstanding.
    start = s.begin_withdrawal(one)
    assert start.generation == 3 and start.documents == ((two, 2),)
    assert grant(s, manifest, rows) is None
    assert s.finish_withdrawal(one) is None
    assert not s.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    assert not s.record_boundary_receipt(lease, holder=uid(), kind="acked")
    assert not s.record_boundary_receipt(replace(lease, documents=lease.documents[:1]), holder=holder, kind="acked")
    assert not s.record_boundary_receipt(replace(lease, grant_id=uid()), holder=holder, kind="acked")
    assert s.finish_withdrawal(one) is None
    assert s.record_boundary_receipt(lease, holder=holder, kind="acked")
    assert not s.record_boundary_receipt(lease, holder=holder, kind="acked")
    finished = s.finish_withdrawal(one)
    assert finished.generation == 4 and finished.documents == ((two, 2),)
    with pytest.raises(PublicationRefused):
        s.finish_withdrawal(one)
    assert s.begin_withdrawal(two).generation == 5
    empty = s.finish_withdrawal(two)
    assert empty.generation == 6 and empty.documents == ()
    repub = s.publish(one)
    assert repub.generation == 7 and repub.documents == ((one, 7),)
    with engine.connect() as c:
        assert c.execute(sa.text("SELECT generation FROM public_catalog_generation")).scalar_one() == 7
        assert c.execute(sa.text("SELECT count(*) FROM public_projection_manifests")).scalar_one() == 7
        assert c.execute(sa.text("SELECT visibility FROM documents WHERE id=:id"), {"id": private}).scalar_one() == "private"


def test_frozen_source_and_atomic_abort_on_invalid_projection(db):
    engine, (one, two, private) = db
    s = PublicPublication(engine, enabled=True)
    s.publish(one)
    with engine.begin() as c:
        for sql in ("UPDATE documents SET title='changed' WHERE id=:doc",
                    "UPDATE documents SET status='deleted' WHERE id=:doc",
                    "DELETE FROM documents WHERE id=:doc",
                    "UPDATE document_chunks SET text='changed' WHERE document_id=:doc",
                    "DELETE FROM document_chunks WHERE document_id=:doc"):
            with pytest.raises(sa.exc.DBAPIError), c.begin_nested():
                c.execute(sa.text(sql), {"doc": one})
        c.execute(sa.text("UPDATE document_chunks SET text='private edit' WHERE document_id=:doc"), {"doc": private})
        # Conflicting canonical stem makes full registry invalid; the entire
        # publication transaction must roll back, not advance generation.
        c.execute(sa.text("UPDATE documents SET title=(SELECT title FROM documents WHERE id=:a) WHERE id=:b"),
                  {"a": one, "b": two})
    with pytest.raises(PublicationRefused):
        s.publish(two)
    with engine.connect() as c:
        assert c.execute(sa.text("SELECT generation FROM public_catalog_generation")).scalar_one() == 1
        assert c.execute(sa.text("SELECT visibility FROM documents WHERE id=:id"), {"id": two}).scalar_one() == "private"
    with engine.begin() as c:
        c.execute(sa.text("UPDATE documents SET title='synthetic-two-restored.txt' WHERE id=:b"), {"b": two})
    s.begin_withdrawal(one)
    with engine.begin() as c:
        with pytest.raises(sa.exc.DBAPIError), c.begin_nested():
            c.execute(sa.text("UPDATE document_chunks SET text='changed' WHERE document_id=:doc"), {"doc": one})
    s.finish_withdrawal(one)
    with engine.begin() as c:
        assert c.execute(sa.text("UPDATE document_chunks SET text='now private' WHERE document_id=:doc"), {"doc": one}).rowcount == 1


def test_uncertain_commit_stays_pending_until_exact_non_yieldable_reconciliation(db):
    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    manifest = s.publish(one)
    _, store, _ = read(s)
    holder, unit = uid(), uid()

    class LostReply:
        fail = True

        @contextmanager
        def begin(self):
            with engine.begin() as c:
                yield c
            if self.fail:
                raise OSError("synthetic reply lost after commit")

    transport = LostReply()
    uncertain = PublicPublication(transport, enabled=True)
    assert grant(uncertain, manifest, store._chunks.values(), holder=holder, unit=unit) is None
    s.begin_withdrawal(one)
    assert s.finish_withdrawal(one) is None
    assert not s.reconcile_non_yieldable_grant(unit_id=unit, holder=uid())
    assert not uncertain.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    # The known non-yieldable claim is now confirmed ended by a new DB transaction.
    assert not s.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    transport.fail = False
    assert uncertain.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    assert s.finish_withdrawal(one).documents == ()


def test_manifest_corruption_refuses_current_read_and_lease(db):
    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    manifest = s.publish(one)
    _, store, _ = read(s)
    with engine.begin() as c:
        c.execute(sa.text("UPDATE public_projection_manifests SET manifest='{}'::jsonb"))
    with pytest.raises(PublicationRefused):
        read(s)
    assert grant(s, manifest, store._chunks.values()) is None


def test_guard_missing_or_disabled_refuses_publication(db):
    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    with engine.begin() as c:
        c.execute(sa.text("ALTER TABLE documents DISABLE TRIGGER sec04_freeze_document"))
    with pytest.raises(PublicationRefused):
        s.publish(one)
    with engine.begin() as c:
        c.execute(sa.text("ALTER TABLE documents ENABLE TRIGGER sec04_freeze_document"))
    assert s.publish(one).generation == 1


def _await_db_lock(engine, substring):
    """Observe the actual PostgreSQL lock wait, not a sleep-based race oracle."""
    from time import monotonic
    from threading import Event
    deadline = monotonic() + 1.5
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        while monotonic() < deadline:
            if c.execute(sa.text("SELECT 1 FROM pg_stat_activity WHERE datname=current_database() "
                                 "AND wait_event_type='Lock' AND query LIKE :q"),
                         {"q": "%" + substring + "%"}).first():
                return
            Event().wait(.02)
    pytest.fail("no observed PostgreSQL lock wait")


def test_grant_commits_before_withdrawal_then_next_grant_refused(db):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    m = s.publish(one)
    _, store, _ = read(s)
    entered, release = Event(), Event()

    class HoldCommit:
        @contextmanager
        def begin(self):
            with engine.begin() as c:
                yield c
                entered.set()
                assert release.wait(5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        closing = PublicPublication(HoldCommit(), enabled=True)
        grant_future = pool.submit(grant, closing, m, tuple(store._chunks.values()))
        try:
            assert entered.wait(5)
            withdrawal = pool.submit(s.begin_withdrawal, one)
            _await_db_lock(engine, "public_catalog_generation")
            assert not withdrawal.done()
        finally:
            release.set()
        lease = grant_future.result(timeout=5)
        assert lease and withdrawal.result(timeout=5).generation == 2
    assert s.finish_withdrawal(one) is None
    assert grant(s, m, store._chunks.values()) is None
    assert s.record_boundary_receipt(lease, holder=lease.holder, kind="ended")
    assert s.finish_withdrawal(one).generation == 3


def test_chunk_writer_commits_before_publication_snapshot(db):
    from concurrent.futures import ThreadPoolExecutor
    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.begin() as c:
            c.execute(sa.text("UPDATE document_chunks SET text='new private revision' WHERE document_id=:doc"),
                      {"doc": one})
            future = pool.submit(s.publish, one)
            _await_db_lock(engine, "FOR UPDATE")
            assert not future.done()
        assert future.result(timeout=5).generation == 1
    _, store, manifest = read(s)
    assert [r.text for r in store._chunks.values()] == ["new private revision"]
    assert all(manifest.supports(r) for r in store._chunks.values())


def test_manifest_json_bool_not_accepted_as_int(db):
    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    m = s.publish(one)
    _, store, _ = read(s)
    with engine.begin() as c:
        c.execute(sa.text("UPDATE public_projection_manifests SET manifest=jsonb_set(manifest,'{generation}','true')"))
    assert grant(s, m, store._chunks.values()) is None


def test_withdrawal_commits_before_blocked_grant_denies_old_unit(db):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    m = s.publish(one)
    _, store, _ = read(s)
    entered, release = Event(), Event()

    class HoldCommit:
        @contextmanager
        def begin(self):
            with engine.begin() as c:
                yield c
                entered.set()
                assert release.wait(5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        held = PublicPublication(HoldCommit(), enabled=True)
        withdrawal = pool.submit(held.begin_withdrawal, one)
        try:
            assert entered.wait(5)
            waiting = pool.submit(grant, s, m, tuple(store._chunks.values()))
            _await_db_lock(engine, "public_catalog_generation")
            assert not waiting.done()
        finally:
            release.set()
        assert withdrawal.result(timeout=5).generation == 2
        assert waiting.result(timeout=5) is None
    with engine.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM public_generation_leases")).scalar_one() == 0
    assert s.finish_withdrawal(one).generation == 3


def test_grant_transaction_rollback_reconciles_only_confirmed_absence(db):
    engine, (one, _, _) = db
    s = PublicPublication(engine, enabled=True)
    m = s.publish(one)
    _, store, _ = read(s)

    class RollbackReply:
        fail = True

        @contextmanager
        def begin(self):
            with engine.begin() as c:
                yield c
                if self.fail:
                    raise OSError("synthetic rollback before commit")

    transport = RollbackReply()
    caller = PublicPublication(transport, enabled=True)
    holder, unit = uid(), uid()
    assert grant(caller, m, store._chunks.values(), holder=holder, unit=unit) is None
    assert not caller.reconcile_non_yieldable_grant(unit_id=unit, holder=uid())
    assert not caller.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    transport.fail = False
    assert caller.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    assert not caller.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    s.begin_withdrawal(one)
    assert s.finish_withdrawal(one).generation == 3


def test_no_normal_app_ledger_writes_and_private_mutation_remains_valid(db):
    from shared.db_roles import APP_TABLE_PRIVILEGES
    # The production migration grants nothing to normal app from either table.
    assert APP_TABLE_PRIVILEGES["public_projection_manifests"] == ()
    assert APP_TABLE_PRIVILEGES["public_generation_leases"] == ()
    assert APP_TABLE_PRIVILEGES["public_serving_workers"] == ()
    engine, (one, two, _) = db
    s = PublicPublication(engine, enabled=True)
    m = s.publish(one)
    _, store, _ = read(s)
    assert grant(s, m, store._chunks.values()) is not None
    # Actual constrained synthetic role, not production credentials or roles.
    role = "s6b_fixture_" + uuid4().hex[:12]
    with engine.begin() as c:
        c.execute(sa.text(f'CREATE ROLE "{role}" NOLOGIN'))
        c.execute(sa.text(f'GRANT USAGE ON SCHEMA public TO "{role}"'))
        c.execute(sa.text(f'GRANT SELECT, UPDATE(title) ON documents TO "{role}"'))
        c.execute(sa.text(f'GRANT SELECT, UPDATE(text) ON document_chunks TO "{role}"'))
        c.execute(sa.text(f'CREATE POLICY s6b_fixture_docs ON documents TO "{role}" USING (true) WITH CHECK (true)'))
        c.execute(sa.text(f'CREATE POLICY s6b_fixture_chunks ON document_chunks TO "{role}" USING (true) WITH CHECK (true)'))
        c.execute(sa.text(f'SET LOCAL ROLE "{role}"'))
        assert c.execute(sa.text("UPDATE document_chunks SET text='private edited' WHERE document_id=:doc"), {"doc": two}).rowcount == 1
        for sql in ("SELECT * FROM public_projection_manifests WHERE false",
                    "UPDATE public_generation_leases SET state='acked' WHERE false",
                    "DELETE FROM public_projection_manifests WHERE false",
                    "SELECT * FROM public_serving_workers WHERE false",
                    "UPDATE public_serving_workers SET acknowledged_generation=0 WHERE false"):
            with pytest.raises(sa.exc.DBAPIError) as err, c.begin_nested():
                c.execute(sa.text(sql))
            assert err.value.orig.sqlstate == "42501"
        with pytest.raises(sa.exc.DBAPIError), c.begin_nested():
            c.execute(sa.text("UPDATE document_chunks SET text='blocked' WHERE document_id=:doc"), {"doc": one})
        c.execute(sa.text("RESET ROLE"))
        c.execute(sa.text("DROP POLICY s6b_fixture_docs ON documents"))
        c.execute(sa.text("DROP POLICY s6b_fixture_chunks ON document_chunks"))
        c.execute(sa.text(f'DROP OWNED BY "{role}"'))
        c.execute(sa.text(f'DROP ROLE "{role}"'))
        # Independent backup-reader capability: positive row access but no write.
        ro = "s6b_fixture_ro_" + uuid4().hex[:12]
        c.execute(sa.text(f'CREATE ROLE "{ro}" NOLOGIN'))
        c.execute(sa.text(f'GRANT USAGE ON SCHEMA public TO "{ro}"'))
        for table in ("public_projection_manifests", "public_generation_leases", "public_serving_workers"):
            c.execute(sa.text(f'GRANT SELECT ON "{table}" TO "{ro}"'))
            c.execute(sa.text(f'CREATE POLICY s6b_fixture_ro ON "{table}" FOR SELECT TO "{ro}" USING (true)'))
        c.execute(sa.text(f'SET LOCAL ROLE "{ro}"'))
        assert c.execute(sa.text("SELECT count(*) FROM public_projection_manifests")).scalar_one() == 1
        assert c.execute(sa.text("SELECT count(*) FROM public_generation_leases")).scalar_one() == 1
        assert c.execute(sa.text("SELECT count(*) FROM public_serving_workers")).scalar_one() == 0
        with pytest.raises(sa.exc.DBAPIError) as err, c.begin_nested():
            c.execute(sa.text("UPDATE public_generation_leases SET state='acked' WHERE false"))
        assert err.value.orig.sqlstate == "42501"
        c.execute(sa.text("RESET ROLE"))
        for table in ("public_projection_manifests", "public_generation_leases", "public_serving_workers"):
            c.execute(sa.text(f'DROP POLICY s6b_fixture_ro ON "{table}"'))
        c.execute(sa.text(f'DROP OWNED BY "{ro}"'))
        c.execute(sa.text(f'DROP ROLE "{ro}"'))


@pytest.mark.parametrize("isolation", ["AUTOCOMMIT", "REPEATABLE READ"])
def test_refuse_wrong_transaction_mode_without_partial_publication(db, isolation):
    engine, (one, _, _) = db
    wrong = PublicPublication(engine.execution_options(isolation_level=isolation), enabled=True)
    with pytest.raises(PublicationRefused):
        wrong.publish(one)
    actual = PublicPublication(engine, enabled=True)
    assert read(actual)[0] == PublicSnapshot(0)
    assert actual.publish(one).generation == 1


def test_bounded_dedicated_pool_exhaustion_refuses_without_blocking_private_write(db):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic
    from app.domains.documents.public_publication import create_publication_engine

    engine, (one, private, _) = db
    with pytest.raises(PublicationRefused, match="DISABLED"):
        create_publication_engine(engine.url)
    dedicated = create_publication_engine(engine.url, enabled=True)
    try:
        s = PublicPublication(dedicated, enabled=True)
        m = s.publish(one)
        _, store, _ = read(s)
        with dedicated.connect(), dedicated.connect(), ThreadPoolExecutor(max_workers=1) as executor:
            start = monotonic()
            pending = executor.submit(grant, s, m, tuple(store._chunks.values()))
            # Existing application-style DML on separate pool must remain available.
            with engine.begin() as c:
                assert c.execute(sa.text("UPDATE documents SET title='private-renamed.txt' WHERE id=:id"),
                                 {"id": private}).rowcount == 1
            assert pending.result(timeout=4) is None
            assert monotonic() - start < 4
        with engine.connect() as c:
            assert c.execute(sa.text("SELECT count(*) FROM public_generation_leases")).scalar_one() == 0
    finally:
        dedicated.dispose()


def test_refused_grant_incarnation_cannot_close_later_success(db):
    """S6B-PD-001: refuse stale reconciliation and preserve successful unit."""
    engine, (one, _, _) = db
    current = PublicPublication(engine, enabled=True)
    manifest = current.publish(one)
    _, store, _ = read(current)

    class RefusedCommit:
        fail = True

        @contextmanager
        def begin(self):
            with engine.begin() as conn:
                yield conn
                if self.fail:
                    raise OSError("synthetic rollback before commit")

    transport = RefusedCommit()
    original = PublicPublication(transport, enabled=True)
    holder, unit = uid(), uid()
    assert grant(original, manifest, store._chunks.values(), holder=holder, unit=unit) is None
    transport.fail = False
    # This instance must resolve its own never-returned attempt before retry.
    assert grant(original, manifest, store._chunks.values(), holder=holder, unit=unit) is None
    # An independent trusted instance can legitimately receive a distinct
    # grant for the caller unit after the earlier transaction rolled back.
    later = grant(current, manifest, store._chunks.values(), holder=holder, unit=unit)
    assert later and later.grant_id != later.unit_id
    current.begin_withdrawal(one)
    assert not original.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    with engine.connect() as conn:
        row = conn.execute(sa.text(
            "SELECT grant_id,state FROM public_generation_leases WHERE unit_id=:id"), {"id": unit}).one()
        assert (str(row[0]), row[1]) == (later.grant_id, "outstanding")
    assert current.finish_withdrawal(one) is None
    assert not current.record_boundary_receipt(replace(later, grant_id=uid()), holder=holder, kind="ended")
    assert current.finish_withdrawal(one) is None
    assert current.record_boundary_receipt(later, holder=holder, kind="ended")
    assert current.finish_withdrawal(one).generation == 3


def test_confirmed_absence_permits_fresh_attempt_but_not_stale_reconcile(db):
    engine, (one, _, _) = db
    current = PublicPublication(engine, enabled=True)
    manifest = current.publish(one)
    _, store, _ = read(current)

    class RefusedCommit:
        fail = True

        @contextmanager
        def begin(self):
            with engine.begin() as conn:
                yield conn
                if self.fail:
                    raise OSError("synthetic rollback before commit")

    transport = RefusedCommit()
    caller = PublicPublication(transport, enabled=True)
    holder, unit = uid(), uid()
    assert grant(caller, manifest, store._chunks.values(), holder=holder, unit=unit) is None
    transport.fail = False
    assert caller.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    new = grant(caller, manifest, store._chunks.values(), holder=holder, unit=unit)
    assert new is not None
    current.begin_withdrawal(one)
    assert not caller.reconcile_non_yieldable_grant(unit_id=unit, holder=holder)
    assert current.finish_withdrawal(one) is None
    assert caller.record_boundary_receipt(new, holder=holder, kind="acked")
    assert current.finish_withdrawal(one).generation == 3


def test_worker_acknowledgements_and_actual_outstanding_lease_both_gate_withdrawal(db):
    engine, (doc, other, _) = db
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    legacy = PublicPublication(engine, enabled=True)
    first = svc.publish(doc)
    _, store, _ = read(svc)
    rows = tuple(store._chunks.values())
    a, b, supervisor = uid(), uid(), uid()
    assert grant(svc, first, rows, holder=a) is None
    assert svc.register_worker(holder=a, supervisor=supervisor)
    assert svc.register_worker(holder=b, supervisor=supervisor)
    assert not svc.register_worker(holder=a, supervisor=supervisor)
    assert grant(legacy, first, rows, holder=a) is None
    assert not svc.acknowledge_generation(holder=a, supervisor=uid(), generation=first.generation,
                                          manifest_sha256=first.manifest_sha256)
    assert svc.acknowledge_generation(holder=a, supervisor=supervisor, generation=first.generation,
                                      manifest_sha256=first.manifest_sha256)
    assert grant(svc, first, rows, holder=b) is None
    lease = grant(svc, first, rows, holder=a)
    assert lease is not None
    marked = svc.begin_withdrawal(doc)
    assert marked.documents == ()
    assert not svc.acknowledge_generation(holder=a, supervisor=supervisor, generation=marked.generation,
                                          manifest_sha256=marked.manifest_sha256)
    assert svc.acknowledge_generation(holder=b, supervisor=supervisor, generation=marked.generation,
                                      manifest_sha256=marked.manifest_sha256)
    assert svc.finish_withdrawal(doc) is None
    assert not legacy.record_boundary_receipt(lease, holder=a, kind="acked")
    assert svc.record_boundary_receipt(lease, holder=a, kind="acked")
    # Closing a lease alone is NOT an acknowledgement of the new generation.
    assert svc.finish_withdrawal(doc) is None
    assert not svc.acknowledge_generation(holder=a, supervisor=supervisor, generation=first.generation,
                                          manifest_sha256=first.manifest_sha256)
    assert not svc.acknowledge_generation(holder=a, supervisor=supervisor, generation=marked.generation,
                                          manifest_sha256="0" * 64)
    assert svc.acknowledge_generation(holder=a, supervisor=supervisor, generation=marked.generation,
                                      manifest_sha256=marked.manifest_sha256)
    assert legacy.finish_withdrawal(doc) is None
    result = svc.finish_withdrawal(doc)
    assert result is not None and result.generation == marked.generation + 1


def test_reaped_incarnation_is_fenced_never_reused_or_inferred(db):
    engine, (doc, _, _) = db
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    manifest = svc.publish(doc)
    _, store, _ = read(svc)
    rows = tuple(store._chunks.values())
    old, new, sup1, sup2 = uid(), uid(), uid(), uid()
    assert svc.register_worker(holder=old, supervisor=sup1)
    assert svc.acknowledge_generation(holder=old, supervisor=sup1, generation=manifest.generation,
                                      manifest_sha256=manifest.manifest_sha256)
    lease = grant(svc, manifest, rows, holder=old)
    assert lease is not None
    marked = svc.begin_withdrawal(doc)
    assert not svc.record_reaped_worker(holder=old, supervisor=sup2)
    assert svc.finish_withdrawal(doc) is None
    assert svc.register_worker(holder=new, supervisor=sup2)
    assert svc.record_reaped_worker(holder=old, supervisor=sup1)
    assert not svc.record_reaped_worker(holder=old, supervisor=sup1)
    assert not svc.register_worker(holder=old, supervisor=sup1)
    assert not svc.record_boundary_receipt(lease, holder=old, kind="acked")
    with engine.begin() as c:
        assert c.execute(sa.text("SELECT DISTINCT state FROM public_generation_leases WHERE unit_id=:u"),
                         {"u": lease.unit_id}).scalars().all() == ["fenced"]
    assert svc.finish_withdrawal(doc) is None  # new incarnation has not acknowledged
    assert svc.acknowledge_generation(holder=new, supervisor=sup2, generation=marked.generation,
                                      manifest_sha256=marked.manifest_sha256)
    assert svc.finish_withdrawal(doc) is not None


def test_registration_refuses_untracked_outstanding_claim_and_registry_latches(db):
    engine, (doc, _, _) = db
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    legacy = PublicPublication(engine, enabled=True)
    manifest = legacy.publish(doc)
    _, store, _ = read(legacy)
    rows = tuple(store._chunks.values())
    lease = grant(legacy, manifest, rows)
    assert lease is not None
    holder, supervisor = uid(), uid()
    assert not svc.register_worker(holder=holder, supervisor=supervisor)
    assert legacy.record_boundary_receipt(lease, holder=lease.holder, kind="ended")
    assert svc.register_worker(holder=holder, supervisor=supervisor)
    assert svc.record_reaped_worker(holder=holder, supervisor=supervisor)
    assert grant(legacy, manifest, rows) is None
    assert grant(svc, manifest, rows, holder=holder) is None


def test_unused_boundary_migration_can_reverse_but_used_registry_cannot(db):
    engine, _ = db
    url = engine.url.render_as_string(hide_password=False).replace("postgresql+psycopg://", "postgresql://", 1)
    previous = "20261227_public_publication"
    result = _run_on(url, "alembic", "downgrade", previous)
    assert result.returncode == 0, result.stdout + result.stderr
    with engine.begin() as c:
        assert c.execute(sa.text("SELECT to_regclass('public.public_serving_workers')")).scalar_one() is None
    result = _run_on(url, "alembic", "upgrade", HEAD)
    assert result.returncode == 0, result.stdout + result.stderr
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    holder, supervisor = uid(), uid()
    assert svc.register_worker(holder=holder, supervisor=supervisor)
    assert svc.record_reaped_worker(holder=holder, supervisor=supervisor)
    refused = _run_on(url, "alembic", "downgrade", previous)
    assert refused.returncode != 0 and "public serving worker history downgrade refused" in refused.stderr
    with engine.begin() as c:
        assert c.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert c.execute(sa.text("SELECT count(*) FROM public_serving_workers")).scalar_one() == 1
