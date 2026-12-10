"""`provider` phải luôn là `"local"` ở mọi phản hồi auth, kể cả với tài khoản cũ từng có `identities.provider == "nks"`.

Gỡ bỏ NKS không xoá bảng `identities` trong database, nên regression test dưới đây
đảm bảo `/auth/me` và `/auth/refresh` không crash khi người dùng có row `"nks"` cũ
và luôn coi họ là tài khoản `"local"`.
"""

from __future__ import annotations

import pytest

from app.domains.auth import gioi_han, tokens

UID = "user-A"
EMAIL = "nguoi-dung@example.com"


class UsersGia:
    def __init__(self):
        self.row = {"user_id": UID, "email": EMAIL, "display_name": "A",
                    "role": "learner", "avatar_url": None, "token_version": 1}

    def get_by_id(self, user_id):
        return dict(self.row) if str(user_id) == UID else None


@pytest.fixture(autouse=True)
def _sach():
    gioi_han.reset_for_tests()
    yield
    gioi_han.reset_for_tests()


@pytest.fixture
def moi_truong(monkeypatch):
    from app.domains.auth import identities_store, service, users_store
    users = UsersGia()
    monkeypatch.setattr(service, "users_store", users)
    monkeypatch.setattr(users_store, "get_by_id", users.get_by_id)

    def cai_dat(co_nks_cu=False):
        if co_nks_cu:
            # Nếu đường /auth/me còn query bảng identities thì không được crash hay trả "nks".
            monkeypatch.setattr(
                identities_store,
                "find_by_user",
                lambda provider, user_id: {"identity_id": "i-1", "user_id": str(user_id),
                                           "provider": "nks", "provider_user_id": "128"},
            )
        else:
            monkeypatch.setattr(identities_store, "find_by_user", lambda p, uid: None)
        return users
    return cai_dat


def _bearer(users):
    return {"Authorization": f"Bearer {tokens.make_token(users.row)}"}


# ── /auth/me ────────────────────────────────────────────────────────────────
def test_auth_me_tra_local_cho_nguoi_dung(client, moi_truong):
    users = moi_truong(co_nks_cu=False)
    u = client.get("/auth/me", headers=_bearer(users)).get_json()["user"]
    assert u["provider"] == "local"


def test_auth_me_va_refresh_tra_local_cho_tai_khoan_co_identity_nks_cu(client, moi_truong):
    """Regression: tài khoản cũ có row identities.provider='nks' không crash và trả provider='local'."""
    users = moi_truong(co_nks_cu=True)
    r_me = client.get("/auth/me", headers=_bearer(users))
    assert r_me.status_code == 200
    assert r_me.get_json()["user"]["provider"] == "local"

    r_rf = client.post("/auth/refresh", headers=_bearer(users))
    assert r_rf.status_code == 200
    assert r_rf.get_json()["user"]["provider"] == "local"


def test_auth_me_van_giu_nguyen_cac_truong_cu(client, moi_truong):
    """Không đổi hay bỏ khoá nào — FE đang đọc đúng các tên này."""
    users = moi_truong()
    u = client.get("/auth/me", headers=_bearer(users)).get_json()["user"]
    assert set(u) == {"id", "email", "display_name", "role", "avatar", "provider"}
    assert u["id"] == UID and u["email"] == EMAIL
    assert u["role"] == "learner"
    assert u["provider"] == "local"


def test_auth_me_khong_lo_bi_mat(client, moi_truong):
    users = moi_truong()
    than = client.get("/auth/me", headers=_bearer(users)).get_data(as_text=True)
    for cam in ("password_hash", "token_version", "access_token"):
        assert cam not in than


def test_auth_me_van_401_khi_khong_co_token(client, moi_truong):
    moi_truong()
    assert client.get("/auth/me").status_code == 401


# ── /auth/login ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("provider", ["local", None])
def test_login_local_tra_provider_local_ngay_lap_tuc(client, monkeypatch, moi_truong, provider):
    from app.application import auth as app_auth
    users = moi_truong()
    monkeypatch.setattr(app_auth, "dang_nhap", lambda *a, **k: dict(users.row))

    than = {"email": EMAIL, "password": "mat-khau-du-dai"}
    if provider is not None:
        than["provider"] = provider

    r = client.post("/auth/login", json=than)
    assert r.status_code == 200
    assert r.get_json()["user"]["provider"] == "local"


@pytest.mark.parametrize("provider", ["nks", "NKS", "khong-co-that"])
def test_login_tu_choi_provider_ngoai_sau_khi_go_nks(client, moi_truong, provider):
    moi_truong()
    r = client.post("/auth/login",
                    json={"email": EMAIL, "password": "mat-khau-du-dai", "provider": provider})
    assert r.status_code == 400
    assert r.get_json()["error"] == "invalid_provider"


# ── /auth/register + /auth/refresh ─────────────────────────────────────────
def test_register_luon_la_local(client, monkeypatch, moi_truong):
    from app.domains.auth import users_store
    users = moi_truong()
    monkeypatch.setattr(users_store, "create_user", lambda *a, **k: dict(users.row))

    u = client.post("/auth/register",
                    json={"email": "b@example.com", "password": "mat-khau-du-dai"}
                    ).get_json()["user"]
    assert u["provider"] == "local"


def test_refresh_giu_nguyen_hinh_dang_voi_auth_me(client, moi_truong):
    users = moi_truong()
    r_me = client.get("/auth/me", headers=_bearer(users)).get_json()["user"]
    r_rf = client.post("/auth/refresh", headers=_bearer(users)).get_json()["user"]

    assert set(r_me) == set(r_rf)
    assert r_rf["provider"] == "local"
