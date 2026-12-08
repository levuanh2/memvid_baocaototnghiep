"""V7 preferences, notification categories, and review rescheduling."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import User, UserPreference


USER_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ITEM_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
DEFAULT = {"major": None, "goal": None,
           "notify": {"review_due": True, "ingest": True, "jobs": True}}


@pytest.fixture()
def preference_db(monkeypatch):
    from app.domains.activity import preferences

    engine = create_engine("sqlite://")
    User.__table__.create(engine)
    UserPreference.__table__.create(engine)
    with Session(engine) as s:
        s.add(User(id=USER_ID, full_name="Học viên", email="v7@example.test",
                   password_hash="test"))
        s.commit()

    @contextmanager
    def scope():
        with Session(engine) as s:
            yield s
            s.commit()

    monkeypatch.setattr(preferences, "session_scope", scope)
    yield engine
    engine.dispose()


def test_preferences_require_login(client, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: None)
    assert client.get("/api/me/preferences").status_code == 401
    assert client.put("/api/me/preferences", json={"goal": "Qua môn"}).status_code == 401
    assert client.post(f"/api/review/items/{ITEM_ID}/reschedule",
                       json={"due_date": "2026-12-08"}).status_code == 401


def test_preferences_defaults_partial_update_and_clear(client, monkeypatch, preference_db):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: USER_ID)
    assert client.get("/api/me/preferences").json == DEFAULT
    updated = client.put("/api/me/preferences", json={
        "major": "  Khoa học máy tính  ", "goal": "   ", "notify": {"ingest": False}})
    assert updated.status_code == 200
    assert updated.json == {"major": "Khoa học máy tính", "goal": None,
                            "notify": {"review_due": True, "ingest": False, "jobs": True}}
    assert client.put("/api/me/preferences", json={"goal": "Qua môn"}).json == {
        "major": "Khoa học máy tính", "goal": "Qua môn",
        "notify": {"review_due": True, "ingest": False, "jobs": True}}
    assert client.put("/api/me/preferences", json={"major": None}).json["major"] is None
    assert client.get("/api/me/preferences").json["goal"] == "Qua môn"
    with Session(preference_db) as s:
        assert s.get(UserPreference, USER_ID).notify_ingest is False


@pytest.mark.parametrize("body", [
    {"other": True}, {"notify": {"other": True}}, {"notify": {"ingest": 1}},
    {"notify": None}, {"goal": 23}, {"major": "x" * 121}, ["goal"], None,
])
def test_preferences_reject_invalid_payload(client, monkeypatch, preference_db, body):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: USER_ID)
    response = client.put("/api/me/preferences", json=body)
    assert response.status_code == 400
    assert isinstance(response.json["error"], str)
    assert client.get("/api/me/preferences").json == DEFAULT


def test_notification_flags_skip_only_new_items_and_category(monkeypatch):
    from app.domains.activity import notifications
    from app.db.models import Document, Notification, ReviewPlanItem

    now = datetime.now(timezone.utc)
    pref = SimpleNamespace(notify_review_due=False, notify_ingest=True, notify_jobs=False)
    doc = SimpleNamespace(id="d", status="completed", title="Tài liệu", created_at=now)

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def scalars(self):
            return iter(self.rows)

    class FakeSession:
        def execute(self, query):
            entity = query.column_descriptions[0]["entity"]
            if entity is UserPreference:
                return Result([pref])
            if entity is Document:
                return Result([doc])
            if entity is ReviewPlanItem:
                raise AssertionError("Đã tắt nhắc lịch ôn")
            raise AssertionError(str(query))

    inserted = []
    monkeypatch.setattr(notifications, "_insert", lambda *args, **kwargs: inserted.append(args[3]))
    monkeypatch.setattr(notifications, "terminal_jobs", lambda *_: (_ for _ in ()).throw(
        AssertionError("Đã tắt thông báo công việc")))
    notifications.materialize(FakeSession(), USER_ID)
    assert inserted == ["ingest_completed"]
    assert notifications.as_dict(SimpleNamespace(
        id="n", kind="ingest_failed", title="T", body="B", link="/app",
        created_at=now, read_at=None))["category"] == "system"
    for kind in ("review_due", "mindmap_completed", "summary_failed"):
        assert notifications.as_dict(SimpleNamespace(
            id="n", kind=kind, title="T", body="B", link="/app",
            created_at=now, read_at=None))["category"] == "study"
    assert notifications.as_dict(SimpleNamespace(
        id="n", kind="ingest_failed", title="T", body="B", link="/app",
        created_at=now, read_at=None))["kind"] == "ingest_failed"


def test_disabling_all_notifications_keeps_existing_items(monkeypatch):
    from app.domains.activity import notifications
    from app.db.models import Notification

    now = datetime.now(timezone.utc)
    pref = SimpleNamespace(notify_review_due=False, notify_ingest=False, notify_jobs=False)
    existing = SimpleNamespace(id="old", kind="review_due", title="Đến hạn ôn",
                               body="Chủ đề", link="/app/study/review",
                               created_at=now, read_at=None)

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def scalars(self):
            return iter(self.rows)

    class FakeSession:
        def execute(self, query):
            entity = query.column_descriptions[0]["entity"]
            if entity is UserPreference:
                return Result([pref])
            if entity is Notification:
                return Result([existing])
            raise AssertionError(f"Đã tắt thông báo nhưng vẫn truy vấn {entity}")

    @contextmanager
    def scope():
        yield FakeSession()

    monkeypatch.setattr(notifications, "session_scope", scope)
    monkeypatch.setattr(notifications, "terminal_jobs", lambda *_: (_ for _ in ()).throw(
        AssertionError("Đã tắt thông báo công việc")))
    assert notifications.list_items(USER_ID)["items"] == [notifications.as_dict(existing)]


def test_reschedule_validates_local_day_and_ownership(client, monkeypatch):
    import app.main as main
    from app.domains.review import schedule

    monkeypatch.setattr(main, "_current_user_id", lambda: USER_ID)
    called = []
    monkeypatch.setattr(schedule, "reschedule", lambda uid, item, day, offset:
                        called.append((uid, item, day, offset)) or None)
    today = (datetime.now(timezone.utc) + timedelta(minutes=420)).date()
    for day in (today - timedelta(days=1), today + timedelta(days=366)):
        response = client.post(f"/api/review/items/{ITEM_ID}/reschedule?tz=420",
                               json={"due_date": day.isoformat()})
        assert response.status_code == 400
    for value in ("2026-2-1", "bad", None):
        response = client.post(f"/api/review/items/{ITEM_ID}/reschedule?tz=420",
                               json={"due_date": value})
        assert response.status_code == 400
    assert client.post(f"/api/review/items/{ITEM_ID}/reschedule?tz=9999",
                       json={"due_date": today.isoformat()}).status_code == 400
    response = client.post(f"/api/review/items/{ITEM_ID}/reschedule?tz=420",
                           json={"due_date": today.isoformat()})
    assert response.status_code == 404  # service refuses a foreign/archived/deleted item
    assert called == [(USER_ID, ITEM_ID, today, 420)]


def test_reschedule_updates_midnight_without_advancing_spacing(monkeypatch):
    from app.domains.review import schedule

    last = datetime(2026, 12, 1, 1, tzinfo=timezone.utc)
    item = SimpleNamespace(id=ITEM_ID, due_at=None, last_reviewed_at=last, spacing_step=2)
    queries = []

    class Result:
        def scalar_one_or_none(self):
            return item

    class FakeSession:
        def execute(self, query):
            queries.append(query)
            return Result()

    @contextmanager
    def scope():
        yield FakeSession()

    monkeypatch.setattr(schedule, "session_scope", scope)
    result = schedule.reschedule(USER_ID, ITEM_ID, datetime(2026, 12, 10).date(), 420)
    assert result == {"id": ITEM_ID, "due_at": "2026-12-09T17:00:00+00:00",
                      "last_reviewed_at": last.isoformat(), "spacing_step": 2}
    assert item.due_at.isoformat() == result["due_at"]
    sql = str(queries[0])
    assert "review_plans.user_id" in sql
    assert "review_plan_items.archived_at IS NULL" in sql
    assert "documents.status !=" in sql


def test_preferences_migration_upgrade_downgrade_on_postgres():
    import os
    import sqlalchemy as sa
    from tests._owner_db import owner_engine
    from tests.test_review_item_archive_migration import _fresh_database, _run_on

    if not (os.getenv("TEST_DATABASE_URL") or "").startswith(("postgres://", "postgresql://")):
        pytest.skip("TEST_DATABASE_URL must point to a disposable PostgreSQL database")
    with owner_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        with _fresh_database(conn) as url:
            result = _run_on(url, "scripts.run_migrations", "--moi-truong", "test")
            assert result.returncode == 0, result.stdout + result.stderr
            engine = sa.create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
            try:
                with engine.connect() as c:
                    assert sa.inspect(c).has_table("user_preferences")
                    assert c.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one() == "20261208_v7_preferences"
                result = _run_on(url, "alembic", "downgrade", "20261207_v7_notify")
                assert result.returncode == 0, result.stdout + result.stderr
                with engine.connect() as c:
                    assert not sa.inspect(c).has_table("user_preferences")
                result = _run_on(url, "scripts.run_migrations", "--moi-truong", "test")
                assert result.returncode == 0, result.stdout + result.stderr
                with engine.connect() as c:
                    assert sa.inspect(c).has_table("user_preferences")
            finally:
                engine.dispose()
