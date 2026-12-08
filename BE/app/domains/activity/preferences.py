"""User-scoped settings shared by the profile and notification service."""
from sqlalchemy import select

from app.db import session_scope
from app.db.models import User, UserPreference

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
    with session_scope() as s:
        # Serialize two first writes on the existing owner row.
        s.execute(select(User.id).where(User.id == user_id).with_for_update()).scalar_one()
        row = s.get(UserPreference, user_id)
        if row is None:
            row = UserPreference(user_id=user_id)
            s.add(row)
        for key, value in changes.items():
            setattr(row, key, value)
        s.flush()
        return as_dict(row)
