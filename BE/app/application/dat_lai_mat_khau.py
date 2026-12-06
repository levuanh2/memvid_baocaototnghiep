"""One-time password reset for local accounts (V9.5 Phase I).

Replaces "the operator sets a password and emails it". The operator runs
`python -m scripts.tao_link_dat_lai_mat_khau --user-id <id>` after verifying the requester
(docs/release/v9.3/PRIVACY_REQUEST_PROCEDURE.md §2) and sends only the printed LINK to the
registered address. The user picks the new password; nobody else ever knows it.

The link token is signed with AUTH_SECRET under its own salt and binds:
  uid  the user
  tv   users.token_version at issue time (any logout-all or password change kills it)
  ph   a digest of the password hash at issue time (the first successful reset changes the
       hash, so the same link can never be used twice)
It expires after RESET_TTL_SEC (30 min). Nothing is stored server-side, so no migration.
The write is a compare-and-set on the old hash AND token_version in one UPDATE, which also bumps
token_version: two concurrent uses of one link cannot both succeed, and every existing session
is signed out.

NKS accounts are refused: their password belongs to NKS.
"""
from __future__ import annotations

import hashlib
from typing import Optional

from itsdangerous import BadData, URLSafeTimedSerializer

RESET_TTL_SEC = 30 * 60
_SALT = "studymap-password-reset-v1"


class LinkKhongDung(Exception):
    """Any problem with the link. One message for all causes: no user enumeration."""


class MatKhauYeu(Exception):
    pass


class TaiKhoanNgoai(Exception):
    """The account's password is managed by an external provider (NKS)."""


def _serializer() -> URLSafeTimedSerializer:
    from app.domains.auth import tokens
    return URLSafeTimedSerializer(tokens._get_secret(), salt=_SALT)


def _digest(password_hash: str) -> str:
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()[:32]


def _la_tai_khoan_ngoai(user_id: str) -> bool:
    from app.domains.auth import identities_store
    return identities_store.find_by_user("nks", user_id) is not None


def tao_token(user_id: str) -> str:
    from app.domains.auth import users_store
    user = users_store.get_by_id(user_id)
    if not user:
        raise LinkKhongDung("no such user")
    if _la_tai_khoan_ngoai(str(user["user_id"])):
        raise TaiKhoanNgoai("password is managed by NKS")
    return _serializer().dumps({"uid": str(user["user_id"]),
                                "tv": int(user.get("token_version", 1)),
                                "ph": _digest(user["password_hash"])})


def dat_lai(token: str, mat_khau_moi: str, max_age: Optional[int] = None) -> None:
    """Set the new password if the link is valid, unused and unexpired; raise otherwise."""
    from werkzeug.security import generate_password_hash

    from app.domains.auth import service, users_store
    try:
        data = _serializer().loads(token or "", max_age=RESET_TTL_SEC if max_age is None else max_age)
    except BadData:
        raise LinkKhongDung("bad or expired") from None
    if not isinstance(data, dict) or not {"uid", "tv", "ph"} <= set(data):
        raise LinkKhongDung("malformed")
    user = users_store.get_by_id(data["uid"])
    if (not user or int(user.get("token_version", 1)) != data["tv"]
            or _digest(user["password_hash"]) != data["ph"] or _la_tai_khoan_ngoai(data["uid"])):
        raise LinkKhongDung("used, superseded or unknown")
    if not service.valid_password(mat_khau_moi):
        raise MatKhauYeu("too short")
    if not users_store.replace_password_hash(data["uid"], user["password_hash"], data["tv"],
                                             generate_password_hash(mat_khau_moi)):
        raise LinkKhongDung("used concurrently")
