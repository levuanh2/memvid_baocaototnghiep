"""User-scoped settings shared by the profile and notification service."""
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import session_scope
from app.db.models import UserPreference

NOTIFY_COLUMNS = {"review_due": "notify_review_due", "ingest": "notify_ingest",
                  "jobs": "notify_jobs"}


def as_dict(row):
    if row is None:
        return {"major": None, "goal": None,
                "notify": {"review_due": True, "ingest": True, "jobs": True}}
    return {"major": row.major, "goal": row.goal,
            "notify": {key: getattr(row, column) for key, column in NOTIFY_COLUMNS.items()}}


def validate(body):
    if not isinstance(body, dict):
        raise ValueError("Dữ liệu tùy chọn phải là một đối tượng.")
    unknown = body.keys() - {"major", "goal", "notify"}
    if unknown:
        raise ValueError("Tùy chọn không được hỗ trợ: " + ", ".join(sorted(unknown)))
    changes = {}
    for key in ("major", "goal"):
        if key not in body:
            continue
        value = body[key]
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{key} phải là chuỗi hoặc null.")
        if value is not None and "\x00" in value:
            raise ValueError(f"{key} không được chứa ký tự NUL.")
        value = value.strip() if value is not None else None
        if value and len(value) > 120:
            raise ValueError(f"{key} không được quá 120 ký tự.")
        changes[key] = value or None
    if "notify" in body:
        notify = body["notify"]
        if not isinstance(notify, dict):
            raise ValueError("notify phải là một đối tượng.")
        unknown = notify.keys() - NOTIFY_COLUMNS.keys()
        if unknown:
            raise ValueError("Loại thông báo không được hỗ trợ: " + ", ".join(sorted(unknown)))
        for key, value in notify.items():
            if type(value) is not bool:
                raise ValueError(f"notify.{key} phải là true hoặc false.")
            changes[NOTIFY_COLUMNS[key]] = value
    return changes


def get(user_id):
    with session_scope() as s:
        return as_dict(s.get(UserPreference, user_id))


def put(user_id, body):
    changes = validate(body)
    if not changes:
        return get(user_id)
    with session_scope() as s:
        insert = sqlite_insert if s.get_bind().dialect.name == "sqlite" else pg_insert
        statement = insert(UserPreference).values(user_id=user_id, **changes)
        statement = statement.on_conflict_do_update(
            index_elements=(UserPreference.user_id,),
            set_={**changes, "updated_at": func.now()},
        )
        s.execute(statement)
        return as_dict(s.get(UserPreference, user_id))
