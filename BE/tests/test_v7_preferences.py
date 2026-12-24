"""V7 preferences, notification categories, and review rescheduling."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.db.models import User, UserPreference


USER_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER_USER_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ITEM_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
DEFAULT = {"major": None, "goal": None,
           "notify": {"review_due": True, "ingest": True, "jobs": True}}


@pytest.fixture()
def preference_db(monkeypatch):
    from app.domains.activity import preferences

    engine = create_engine("sqlite://")
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")
    User.__table__.create(engine)
    UserPreference.__table__.create(engine)
    with Session(engine) as s:
        s.add(User(id=USER_ID, full_name="Học viên", email="v7@example.test",
                   password_hash="test"))
        s.add(User(id=OTHER_USER_ID, full_name="Học viên B", email="v7-b@example.test",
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


def test_preferences_keep_users_separate(client, monkeypatch, preference_db):
    import app.main as main

    current = [USER_ID]
    monkeypatch.setattr(main, "_current_user_id", lambda: current[0])
    assert client.put("/api/me/preferences", json={
        "major": "Toán", "notify": {"jobs": False}}).status_code == 200
    current[0] = OTHER_USER_ID
    assert client.get("/api/me/preferences").json == DEFAULT
    assert client.put("/api/me/preferences", json={"goal": "Thi cuối kỳ"}).status_code == 200
    current[0] = USER_ID
    assert client.get("/api/me/preferences").json == {
        "major": "Toán", "goal": None,
        "notify": {"review_due": True, "ingest": True, "jobs": False},
    }


def test_preferences_accept_trimmed_120_characters(client, monkeypatch, preference_db):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: USER_ID)
    response = client.put("/api/me/preferences", json={"major": "  " + "x" * 120 + "  "})
    assert response.status_code == 200
    assert response.json["major"] == "x" * 120


def test_preferences_missing_user_returns_401(client, monkeypatch, preference_db):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: "dddddddd-dddd-dddd-dddd-dddddddddddd")
    response = client.put("/api/me/preferences", json={"goal": "Học"})
    assert response.status_code == 401
    assert isinstance(response.json["error"], str)


def test_preferences_empty_update_only_reads(client, monkeypatch, preference_db):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: USER_ID)
    assert client.put("/api/me/preferences", json={}).json == DEFAULT
    with Session(preference_db) as s:
        assert s.get(UserPreference, USER_ID) is None


@pytest.mark.parametrize("body", [
    {"other": True}, {"notify": {"other": True}}, {"notify": {"ingest": 1}},
    {"notify": None}, {"notify": {"ingest": "true"}}, {"goal": 23},
    {"major": "x" * 121}, {"major": "x\x00y"}, {"goal": "\x00"}, ["goal"], None,
])
def test_preferences_reject_invalid_payload(client, monkeypatch, preference_db, body):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: USER_ID)
    response = client.put("/api/me/preferences", json=body)
    assert response.status_code == 400
    assert isinstance(response.json["error"], str)
    assert client.get("/api/me/preferences").json == DEFAULT


def test_preferences_reject_non_json_body(client, monkeypatch, preference_db):
    import app.main as main

    monkeypatch.setattr(main, "_current_user_id", lambda: USER_ID)
    response = client.put("/api/me/preferences", data="goal=Học",
                          content_type="application/x-www-form-urlencoded")
    assert response.status_code == 400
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
                    assert c.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one() == "20261224_document_visibility"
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


@pytest.fixture()
def postgres_review_rows(can_db_test):
    """Five independent plans on a disposable PostgreSQL database."""
    import os
    import uuid
    import sqlalchemy as sa
    from tests._owner_db import owner_engine

    if not (os.getenv("TEST_DATABASE_URL") or "").startswith(("postgres://", "postgresql://")):
        pytest.skip("TEST_DATABASE_URL must point to a disposable PostgreSQL database")
    ids = {key: str(uuid.uuid4()) for key in ("owner", "other")}
    for label in ("foreign", "archived", "deleted", "today", "future"):
        for suffix in ("doc", "quiz", "attempt", "plan", "item"):
            ids[f"{label}_{suffix}"] = str(uuid.uuid4())
    with owner_engine().begin() as conn:
        for who in ("owner", "other"):
            conn.execute(sa.text(
                "INSERT INTO users (id, full_name, email, password_hash) "
                "VALUES (:id, 'Review test', :email, 'test')"),
                {"id": ids[who], "email": f"v7-review-{ids[who]}@example.test"})
        for label in ("foreign", "archived", "deleted", "today", "future"):
            who = ids["other" if label == "foreign" else "owner"]
            conn.execute(sa.text(
                "INSERT INTO documents (id, user_id, title, file_type, file_path, status) "
                "VALUES (:doc, :user, 'Review source', 'md', 'review.md', :status)"),
                {"doc": ids[f"{label}_doc"], "user": who,
                 "status": "deleted" if label == "deleted" else "completed"})
            conn.execute(sa.text(
                "INSERT INTO quizzes (id, user_id, document_id, title, quiz_type, "
                "question_count, difficulty, status) "
                "VALUES (:quiz, :user, :doc, 'Review quiz', 'diagnostic', 1, 'easy', 'ready')"),
                {"quiz": ids[f"{label}_quiz"], "user": who, "doc": ids[f"{label}_doc"]})
            conn.execute(sa.text(
                "INSERT INTO quiz_attempts (id, quiz_id, user_id, total_questions, max_score, status) "
                "VALUES (:attempt, :quiz, :user, 1, 1, 'graded')"),
                {"attempt": ids[f"{label}_attempt"], "quiz": ids[f"{label}_quiz"], "user": who})
            conn.execute(sa.text(
                "INSERT INTO review_plans (id, attempt_id, user_id, document_id, summary) "
                "VALUES (:plan, :attempt, :user, :doc, 'Review plan')"),
                {"plan": ids[f"{label}_plan"], "attempt": ids[f"{label}_attempt"],
                 "user": who, "doc": ids[f"{label}_doc"]})
            conn.execute(sa.text(
                "INSERT INTO review_plan_items (id, review_plan_id, topic, priority, reason, "
                "status, mastery_score, review_tasks_json, archived_at, due_at) "
                "VALUES (:item, :plan, 'Topic', 1, 'Review', 'review_needed', 0, "
                "'[]'::jsonb, :archived, now() - interval '1 day')"),
                {"item": ids[f"{label}_item"], "plan": ids[f"{label}_plan"],
                 "archived": datetime.now(timezone.utc) if label == "archived" else None})
    try:
        yield ids
    finally:
        with owner_engine().begin() as conn:
            conn.execute(sa.text("DELETE FROM users WHERE id IN (:owner, :other)"), ids)


def test_reschedule_real_postgres_rejects_inactive_and_preserves_local_midnight(
        client, monkeypatch, postgres_review_rows):
    import app.main as main
    import sqlalchemy as sa
    from tests._owner_db import owner_engine

    ids = postgres_review_rows
    monkeypatch.setattr(main, "_current_user_id", lambda: ids["owner"])
    local_today = (datetime.now(timezone.utc) - timedelta(minutes=480)).date()
    for label in ("foreign", "archived", "deleted"):
        response = client.post(
            f"/api/review/items/{ids[f'{label}_item']}/reschedule?tz=-480",
            json={"due_date": local_today.isoformat()})
        assert response.status_code == 404, (label, response.json)
    for label, day in (("today", local_today),
                       ("future", local_today + timedelta(days=365))):
        response = client.post(
            f"/api/review/items/{ids[f'{label}_item']}/reschedule?tz=-480",
            json={"due_date": day.isoformat()})
        expected = datetime(day.year, day.month, day.day, 8, tzinfo=timezone.utc)
        assert response.status_code == 200, (label, response.json)
        assert datetime.fromisoformat(response.json["due_at"]) == expected
        with owner_engine().connect() as conn:
            stored = conn.execute(sa.text(
                "SELECT due_at FROM review_plan_items WHERE id = :item"),
                {"item": ids[f"{label}_item"]}).scalar_one()
            assert stored == expected


def test_two_concurrent_first_preference_puts_on_postgres(postgres_review_rows, monkeypatch):
    import concurrent.futures
    import threading
    import app.main as main
    from app.domains.activity import preferences

    user = postgres_review_rows["owner"]
    monkeypatch.setattr(main, "_current_user_id", lambda: user)
    barrier = threading.Barrier(2)

    def write(body):
        barrier.wait(timeout=10)
        with main.app.test_client() as client:
            response = client.put("/api/me/preferences", json=body)
            return response.status_code, response.json

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(write, body) for body in
                   ({"major": "Vật lý"}, {"notify": {"ingest": False}})]
        results = [future.result(timeout=15) for future in futures]
    assert [status for status, _ in results] == [200, 200], results
    assert preferences.get(user) == {
        "major": "Vật lý", "goal": None,
        "notify": {"review_due": True, "ingest": False, "jobs": True},
    }
