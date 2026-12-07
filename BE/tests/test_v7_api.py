"""V7 route contracts without requiring a production or shared database."""
from datetime import datetime, timedelta, timezone

import pytest


ROUTES = [
    ("get", "/api/review/queue"),
    ("get", "/api/review/calendar?month=2026-12"),
    ("post", "/api/review/items/00000000-0000-0000-0000-000000000001/reviewed"),
    ("get", "/api/progress/weekly"),
    ("get", "/api/activity/recent"),
    ("get", "/api/notifications"),
    ("get", "/api/notifications/unread-count"),
    ("post", "/api/notifications/00000000-0000-0000-0000-000000000001/read"),
    ("post", "/api/notifications/read-all"),
]


@pytest.mark.parametrize("method,path", ROUTES)
def test_v7_routes_require_auth(client, monkeypatch, method, path):
    import app.main as main
    monkeypatch.setattr(main, "_current_user_id", lambda: None)
    assert getattr(client, method)(path).status_code == 401


def test_v7_routes_validate_queries(client, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "_current_user_id", lambda: "user-a")
    assert client.get("/api/review/calendar?month=2026-13").status_code == 400
    assert client.get("/api/review/calendar?month=2026-12&tz=9999").status_code == 400
    assert client.get("/api/progress/weekly?week_start=nope").status_code == 400
    assert client.get("/api/activity/recent?limit=0").status_code == 400
    assert client.get("/api/notifications?unread_only=maybe").status_code == 400


def test_v7_routes_pass_authenticated_user(client, monkeypatch):
    import app.main as main
    from app.domains.review import schedule
    from app.domains.activity import service, notifications
    monkeypatch.setattr(main, "_current_user_id", lambda: "user-a")
    called = []
    monkeypatch.setattr(schedule, "queue", lambda uid: called.append(("queue", uid)) or {"items": []})
    monkeypatch.setattr(schedule, "calendar", lambda uid, month, tz:
                        called.append(("calendar", uid, tz)) or {"days": []})
    monkeypatch.setattr(schedule, "reviewed", lambda uid, item, key:
                        called.append(("reviewed", uid)) or None)
    monkeypatch.setattr(service, "weekly", lambda uid, start, tz:
                        called.append(("weekly", uid)) or {"days": [], "basis": service.BASIS})
    monkeypatch.setattr(service, "recent", lambda uid, limit:
                        called.append(("recent", uid)) or {"items": []})
    monkeypatch.setattr(notifications, "list_items", lambda uid, unread=False:
                        called.append(("notifications", uid)) or {"items": []})
    monkeypatch.setattr(notifications, "unread_count", lambda uid:
                        called.append(("unread", uid)) or {"count": 0})
    monkeypatch.setattr(notifications, "mark_read", lambda uid, item:
                        called.append(("read", uid)) or None)
    monkeypatch.setattr(notifications, "mark_all_read", lambda uid:
                        called.append(("read_all", uid)) or {"updated": 0})
    for method, path in ROUTES:
        assert getattr(client, method)(path).status_code in (200, 404)
    assert len(called) == len(ROUTES)
    assert all(row[1] == "user-a" for row in called)


def test_v7_review_intervals_and_calendar_offset():
    from app.domains.review import schedule
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)
    assert schedule.initial_due("critical_gap", now) == now
    assert schedule.initial_due("review_needed", now) == now + timedelta(days=1)
    assert schedule.initial_due("light_review", now) == now + timedelta(days=3)
    assert schedule.INTERVALS == (1, 3, 7, 14, 30)
    step = 0
    for expected in schedule.INTERVALS:
        step, due = schedule.next_due(step, now)
        assert due == now + timedelta(days=expected)
    assert schedule.next_due(step, now) == (5, now + timedelta(days=30))
    edge = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)
    assert schedule._calendar_days([edge], 420) == [{"date": "2026-12-01", "count": 1}]
    assert schedule._calendar_days([edge], 0) == [{"date": "2026-11-30", "count": 1}]
    assert schedule.month_bounds(datetime(2026, 12, 1), 420) == (
        datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 31, 17, 0, tzinfo=timezone.utc))


def test_v7_empty_review_queries_are_user_scoped(monkeypatch):
    from contextlib import contextmanager
    from app.domains.review import schedule
    statements = []

    class EmptyResult:
        def all(self):
            return []

        def scalars(self):
            return []

    class Session:
        def execute(self, statement):
            statements.append(statement.compile())
            return EmptyResult()

    @contextmanager
    def fake_scope():
        yield Session()

    monkeypatch.setattr(schedule, "session_scope", fake_scope)
    assert schedule.queue("user-a") == {"items": []}
    assert schedule.calendar("user-a", datetime(2026, 12, 1), 420) == {"days": []}
    assert len(statements) == 2
    for statement in statements:
        sql = str(statement)
        assert "review_plans.user_id" in sql
        assert "user-a" in statement.params.values()
        assert "review_plan_items.archived_at IS NULL" in sql


def test_v7_queue_includes_attempt_id(monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from app.domains.review import schedule
    due = datetime(2026, 12, 7, tzinfo=timezone.utc)
    item = SimpleNamespace(id="item", topic="Chủ đề", status="critical_gap",
                           priority=1, due_at=due, review_tasks_json=["Đọc", "Làm bài"])
    plan = SimpleNamespace(id="plan", attempt_id="attempt")
    doc = SimpleNamespace(title="Tài liệu")

    class Result:
        def all(self):
            return [(item, plan, doc)]

    class Session:
        def execute(self, _query):
            return Result()

    @contextmanager
    def fake_scope():
        yield Session()

    monkeypatch.setattr(schedule, "session_scope", fake_scope)
    queued = schedule.queue("user-a")["items"][0]
    assert queued["attempt_id"] == "attempt"
    assert queued["est_minutes"] == 10


def test_v7_notification_insert_is_idempotent_per_user_and_event():
    from app.domains.activity import notifications
    statements = []

    class Session:
        def execute(self, statement):
            statements.append(statement.compile())

    notifications._insert(Session(), "user-a", "review:item:2026-12-07",
                          "review_due", "Đến hạn ôn", "Chủ đề", "/app/study/review")
    assert len(statements) == 1
    assert "ON CONFLICT ON CONSTRAINT uq_notifications_user_event DO NOTHING" in str(statements[0])
    assert "user-a" in statements[0].params.values()
    assert "review:item:2026-12-07" in statements[0].params.values()


def test_v7_weekly_counts_only_attempt_duration(monkeypatch):
    from contextlib import contextmanager
    from datetime import date
    from app.domains.activity import service

    @contextmanager
    def fake_scope():
        yield object()

    monkeypatch.setattr(service, "session_scope", fake_scope)
    monkeypatch.setattr(service, "_events", lambda _s, _uid, _start, _end: [
        (datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc), "attempt_submitted",
         "Hoàn thành bài kiểm tra", "Tài liệu", "/app/study/result/a", 125, "d"),
        (datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc), "document_opened",
         "Đã mở tài liệu", "Tài liệu", "/app/study/map/d", 0, "d"),
    ])
    data = service.weekly("user-a", date(2026, 12, 1), 420)
    assert len(data["days"]) == 7
    assert data["days"][0] == {"date": "2026-12-01", "minutes": 2, "events": 2}
    assert all(day["minutes"] == 0 and day["events"] == 0 for day in data["days"][1:])


def test_v7_migration_up_and_down(monkeypatch):
    import importlib.util
    from pathlib import Path
    migration = Path(__file__).resolve().parents[1] / "alembic/versions/20261207_v7_activity_notifications.py"
    spec = importlib.util.spec_from_file_location("v7_migration_test", migration)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    class Op:
        def __getattr__(self, name):
            def record(*args, **kwargs):
                calls.append((name, args, kwargs))
            return record

    monkeypatch.setattr(module, "op", Op())
    module.upgrade()
    assert module.down_revision == "20261119_review_item_guard"
    assert any(name == "create_table" and args[0] == "notifications"
               for name, args, _ in calls)
    assert any(name == "execute" and "WHERE archived_at IS NULL" in args[0]
               for name, args, _ in calls)
    calls.clear()
    module.downgrade()
    assert any(name == "drop_table" and args[0] == "notifications"
               for name, args, _ in calls)
    assert {args[1] for name, args, _ in calls if name == "drop_column"} == {
        "spacing_step", "last_reviewed_at", "due_at"}
