"""Vai trò và resolver cho tài khoản local sau khi gỡ provider ngoài."""

from __future__ import annotations

import pytest

from app.application import auth as app_auth
from app.domains.auth import users_store
from shared.interfaces.auth import InternalIdentity

USER_ID = "user-1"


class UsersGia:
    """Thay `domains.auth.users_store` không chạm database."""

    VAI_TRO_HOP_LE = users_store.VAI_TRO_HOP_LE

    def __init__(self, role="learner"):
        self.rows = {
            USER_ID: {
                "user_id": USER_ID,
                "email": "a@example.com",
                "display_name": "Người dùng",
                "role": role,
                "token_version": 1,
            }
        }
        self.set_role_calls = []

    def get_by_id(self, user_id):
        row = self.rows.get(str(user_id))
        return dict(row) if row else None

    def set_role(self, user_id, role):
        if role not in self.VAI_TRO_HOP_LE:
            raise ValueError(role)
        self.set_role_calls.append((str(user_id), role))
        self.rows[str(user_id)]["role"] = role


def test_local_khong_bao_gio_goi_set_role():
    """Nhánh local trả thẳng hàng `users` và không ghi đè vai trò từ identity."""
    users = UsersGia(role="learner")
    user = app_auth.giai_quyet_user(
        InternalIdentity(
            provider=app_auth.LOCAL,
            provider_user_id=USER_ID,
            email="a@example.com",
            display_name="A",
            role="admin",
        ),
        deps={"users_store": users},
    )

    assert user["role"] == "learner"
    assert users.set_role_calls == []


@pytest.mark.parametrize("bad_provider", ["nks", "oauth", "unknown"])
def test_giai_quyet_user_tu_choi_provider_ngoai(bad_provider):
    users = UsersGia(role="learner")
    with pytest.raises(app_auth.InvalidProvider):
        app_auth.giai_quyet_user(
            InternalIdentity(
                provider=bad_provider,
                provider_user_id="ext-1",
                email="a@example.com",
                display_name="A",
            ),
            deps={"users_store": users},
        )


def test_giai_quyet_user_thieu_user_nem_invalid_credentials():
    users = UsersGia(role="learner")
    with pytest.raises(app_auth.InvalidCredentials):
        app_auth.giai_quyet_user(
            InternalIdentity(provider=app_auth.LOCAL, provider_user_id="khong-ton-tai"),
            deps={"users_store": users},
        )


def test_request_ke_tiep_thay_vai_tro_moi_khong_can_token_moi():
    """`users_store.set_role` đổi vai trò mà không bump `token_version`."""
    from app.domains.auth.service import public_user

    users = UsersGia(role="learner")
    users.set_role(USER_ID, "admin")

    lan_sau = users.get_by_id(USER_ID)
    assert lan_sau["role"] == "admin"
    assert public_user(lan_sau)["role"] == "admin"
    assert lan_sau["token_version"] == 1


def test_set_role_tu_choi_gia_tri_ngoai_rang_buoc_db():
    """`ck_users_role` chỉ nhận learner/teacher/admin."""
    for xau in ["", None, "root", "ADMIN", "Manager", "admin ", 1]:
        with pytest.raises(ValueError):
            users_store.set_role(USER_ID, xau)


def test_set_role_co_mat_va_khai_bao_dung_tap_hop():
    assert callable(users_store.set_role)
    assert users_store.VAI_TRO_HOP_LE == ("learner", "teacher", "admin")
