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
    assert client.get("/api/review/calendar?month=").status_code == 400
    assert client.get("/api/progress/weekly?week_start=").status_code == 400
    for value in ("9999-12", "0001-01&tz=60"):
        assert client.get(f"/api/review/calendar?month={value}").status_code == 400
    for value in ("9999-12-28&tz=-60", "0001-01-01&tz=60"):
        assert client.get(f"/api/progress/weekly?week_start={value}").status_code == 400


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
        assert "documents.status !=" in sql


def test_v7_job_time_normalization():
    from app.domains.activity.job_events import utc
    naive = datetime(2026, 12, 7, 12, 0)
    assert utc(naive).isoformat() == "2026-12-07T12:00:00+00:00"
    assert utc("2026-12-07T12:00:00Z").isoformat() == "2026-12-07T12:00:00+00:00"


def test_v7_queue_includes_attempt_id(monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from app.domains.review import schedule
    due = datetime(2026, 12, 7, tzinfo=timezone.utc)
    item = SimpleNamespace(id="item", topic="Chủ đề", reason="Cần ôn", status="critical_gap",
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


@pytest.mark.parametrize("tasks,expected", [
    (["Việc 1", "Việc 2", "Việc 3", "Việc 4", "Việc 5", "Việc 6"],
     ["Việc 1", "Việc 2", "Việc 3", "Việc 4", "Việc 5"]),
    (None, []),
])
def test_v7_queue_includes_reason_and_at_most_five_review_tasks(monkeypatch, tasks, expected):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from app.domains.review import schedule

    item = SimpleNamespace(id="item", topic="Chủ đề", reason="Cần ôn khái niệm",
                           status="review_needed", priority=1,
                           due_at=datetime(2026, 12, 7, tzinfo=timezone.utc),
                           review_tasks_json=tasks)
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
    assert queued["reason"] == "Cần ôn khái niệm"
    assert queued["review_tasks"] == expected
    assert queued["attempt_id"] == "attempt"
    assert queued["document_title"] == "Tài liệu"


def test_v7_notification_insert_is_idempotent_per_user_and_event():
    from app.domains.activity import notifications
    from sqlalchemy import create_engine
    from sqlalchemy.dialects.sqlite import dialect as sqlite_dialect
    statements = []

    class Session:
        def get_bind(self):
            return create_engine("postgresql://")

        def execute(self, statement):
            statements.append(statement.compile())

    notifications._insert(Session(), "user-a", "review:item:2026-12-07",
                          "review_due", "Đến hạn ôn", "Chủ đề", "/app/study/review")
    assert len(statements) == 1
    assert "ON CONFLICT ON CONSTRAINT uq_notifications_user_event DO NOTHING" in str(statements[0])
    assert "user-a" in statements[0].params.values()
    assert "review:item:2026-12-07" in statements[0].params.values()

    class SQLiteSession:
        def get_bind(self):
            return create_engine("sqlite://")

        def execute(self, statement):
            statements.append(statement.compile(dialect=sqlite_dialect()))

    notifications._insert(SQLiteSession(), "user-a", "event-1", "review_due",
                          "Đến hạn ôn", "Chủ đề", "/app/study/review")
    assert "ON CONFLICT (user_id, event_key) DO NOTHING" in str(statements[-1])


def test_v7_notification_insert_executes_on_sqlite():
    from sqlalchemy import create_engine, select, func
    from app.db.models import Notification
    from app.domains.activity import notifications

    engine = create_engine("sqlite://")
    Notification.__table__.create(engine)

    class Session:
        def __init__(self, connection):
            self.connection = connection

        def get_bind(self):
            return self.connection

        def execute(self, statement):
            return self.connection.execute(statement)

    with engine.begin() as conn:
        session = Session(conn)
        for _ in range(2):
            notifications._insert(session, "00000000-0000-0000-0000-000000000001",
                                  "review:item:2026-12-07", "review_due", "Đến hạn ôn",
                                  "Chủ đề", "/app/study/review")
        assert conn.execute(select(func.count()).select_from(Notification)).scalar_one() == 1


def test_v7_notifications_skip_old_history_and_keep_event_time(monkeypatch):
    """Restored-prod smoke 2026-12-08: the first poll turned every old upload into an unread
    notification stamped 'now'. Only recent events count, at their own time."""
    from types import SimpleNamespace
    from app.domains.activity import notifications

    now = datetime.now(timezone.utc)
    fresh, stale = now - timedelta(days=1), now - timedelta(days=30)
    docs = [SimpleNamespace(id="d-new", status="completed", title="Mới", created_at=fresh),
            SimpleNamespace(id="d-old", status="failed", title="Cũ", created_at=stale)]
    seen_where = []

    class Session:
        def execute(self, statement):
            entity = statement.column_descriptions[0]["entity"].__name__
            if entity == "Document":
                seen_where.append(str(statement.whereclause))
                since = statement.whereclause.clauses[-1].right.value
                rows = [d for d in docs if d.created_at >= since]
            else:
                rows = []
            return SimpleNamespace(scalars=lambda: rows)

    monkeypatch.setattr(notifications, "terminal_jobs", lambda s, uid: [
        ("j-new", "summary", "completed", fresh, "d-new"),
        ("j-old", "mindmap", "failed", stale, "d-old"),
        ("j-none", "summary", "failed", None, None)])
    inserted = []
    monkeypatch.setattr(notifications, "_insert",
                        lambda s, uid, key, kind, title, body, link, at=None: inserted.append((key, at)))
    notifications.materialize(Session(), "user-a")
    assert "documents.created_at >=" in seen_where[0]
    assert inserted == [("ingest_completed:d-new", fresh), ("job:j-new:completed", fresh)]


def test_v7_reviewed_canonicalizes_uuid(client, monkeypatch):
    import app.main as main
    from app.domains.review import schedule
    monkeypatch.setattr(main, "_current_user_id", lambda: "user-a")
    received = []
    monkeypatch.setattr(schedule, "reviewed", lambda uid, item, key:
                        received.append((uid, item, key)) or {"id": item})
    response = client.post("/api/review/items/AAAAAAAA-AAAA-AAAA-AAAA-AAAAAAAAAAAA/reviewed",
                           headers={"Idempotency-Key": "canonical-uuid-1234"})
    assert response.status_code == 200
    assert received == [("user-a", "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "canonical-uuid-1234")]


def test_v7_column_decisions_cover_notifications_and_review_actions():
    from shared.db_roles import APP_TABLE_PRIVILEGES, READ_ONLY_BY_DESIGN
    assert APP_TABLE_PRIVILEGES["notifications"][-1] == "UPDATE(read_at)"
    assert set(READ_ONLY_BY_DESIGN["notifications"]) == {"kind", "title", "body", "link", "event_key"}
    assert "UPDATE" not in " ".join(APP_TABLE_PRIVILEGES["review_actions"])
    assert set(READ_ONLY_BY_DESIGN["review_actions"]) == {
        "idempotency_key", "last_reviewed_at", "due_at", "spacing_step"}


def test_v7_job_events_read_guided_and_study_map_stores(tmp_path, monkeypatch):
    import sqlite3
    from pathlib import Path
    from types import SimpleNamespace
    from app.domains.activity import job_events
    from app.domains.jobs import jobs_store

    path = tmp_path / "jobs.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE jobs (job_id TEXT, user_id TEXT, job_type TEXT, status TEXT, "
                     "updated_at TEXT, result_json TEXT, source_ids_json TEXT, map_id TEXT, result_map_id TEXT)")
        conn.execute("INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     ("study-1", "user-a", "study_map_generation", "done",
                      "2026-12-07T12:00:00", '{}', '["doc-1"]', None, None))
    monkeypatch.setattr(jobs_store, "db_path", lambda: Path(path))
    monkeypatch.setattr(jobs_store, "get_conn", lambda: sqlite3.connect(path))

    doc = SimpleNamespace(id="doc-1", metadata_json={"source_stem": "source-1"})
    guided = SimpleNamespace(job_id="guided-1", status="failed", completed_at=None,
                             updated_at=datetime(2026, 12, 7, 13, 0),
                             source_ids_json=["source-1"])

    class Result:
        def __init__(self, values):
            self.values = values

        def scalars(self):
            return self

        def all(self):
            return self.values

        def __iter__(self):
            return iter(self.values)

    class Session:
        def execute(self, statement):
            sql = str(statement)
            if "FROM guided_mindmap_jobs" in sql:
                return Result([guided])
            if "FROM jobs" in sql:
                return Result([])
            if "FROM documents" in sql:
                return Result([doc])
            raise AssertionError(sql)

    rows = job_events.terminal_jobs(Session(), "user-a")
    assert {(row[0], row[1], row[2], row[4]) for row in rows} == {
        ("study-1", "mindmap", "completed", "doc-1"),
        ("guided-1", "mindmap", "failed", "doc-1")}
    assert all(row[3].tzinfo is not None for row in rows)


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
    assert all("IF NOT EXISTS" in args[0] for name, args, _ in calls
               if name == "execute" and "ADD COLUMN" in args[0])
    assert all(kwargs.get("if_not_exists") is True for name, _, kwargs in calls
               if name in ("create_table", "create_index"))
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


def test_v7_new_review_plan_sets_initial_due(monkeypatch):
    """The first plan has no archived predecessor but still needs a due timestamp."""
    from contextlib import contextmanager
    from types import SimpleNamespace
    from app.db.models import Quiz, QuizAttempt, ReviewPlanItem
    from app.domains.review import service
    from app.domains.attempts import repository as attempts_repo

    added = []

    class EmptyResult:
        def scalar_one_or_none(self):
            return None

    class Session:
        def get(self, model, _id, **_kwargs):
            if model is QuizAttempt:
                return SimpleNamespace(graded_at=None, user_id="user-a")
            if model is Quiz:
                return SimpleNamespace(document_id="doc-a")
            raise AssertionError(model)

        def execute(self, _statement):
            return EmptyResult()

        def add(self, row):
            added.append(row)

        def flush(self):
            pass

    @contextmanager
    def fake_scope():
        yield Session()

    monkeypatch.setattr(service, "session_scope", fake_scope)
    monkeypatch.setattr(attempts_repo, "claim_is_live", lambda _attempt: False)
    result = service._persist("attempt-a", "quiz-a", [{
        "concept_name": "Khái niệm", "priority": 1, "status": "review_needed",
        "mastery_score": 0.4,
    }], {}, None)
    item = next(row for row in added if isinstance(row, ReviewPlanItem))
    assert result is not None
    assert item.due_at.tzinfo is not None
    assert item.due_at > datetime.now(timezone.utc)
