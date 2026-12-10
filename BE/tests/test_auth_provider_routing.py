"""`/auth/login` sau khi gỡ provider ngoài — chỉ hỗ trợ tài khoản local."""

from __future__ import annotations

import os
import uuid

import pytest

TEST_EMAIL_SUFFIX = "@example.com"


@pytest.fixture(scope="module", autouse=True)
def _cleanup_test_users():
    from shared.env_loader import load_project_env
    load_project_env()
    if not (os.getenv("TEST_DATABASE_URL") or "").strip():
        pytest.skip("cần TEST_DATABASE_URL — xem `python -m scripts.setup_test_db --help`")
    yield
    from sqlalchemy import text

    from tests._owner_db import owner_engine  # the app role may not delete users
    with owner_engine().begin() as c:
        c.execute(text("DELETE FROM users WHERE email LIKE :pat"),
                  {"pat": "%" + TEST_EMAIL_SUFFIX})


def _tao_user(client, password="password123"):
    email = f"u{uuid.uuid4().hex[:12]}@example.com"
    client.post("/auth/register", json={"email": email, "password": password,
                                        "display_name": "Tester"})
    return email, password


# ── Tương thích ngược ────────────────────────────────────────────────────────
def test_khong_co_provider_van_dang_nhap_nhu_cu(client):
    """Đúng payload frontend gửi cho tài khoản local."""
    email, pw = _tao_user(client)
    r = client.post("/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200
    body = r.get_json()
    assert body["token"]
    assert set(body["user"].keys()) == {"id", "email", "display_name", "role", "avatar", "provider"}
    assert body["user"]["email"] == email
    assert body["user"]["provider"] == "local"


def test_sai_mat_khau_van_la_401_invalid_credentials(client):
    """Mã lỗi này là hợp đồng với frontend (AuthContext.friendlyError)."""
    email, _ = _tao_user(client)
    r = client.post("/auth/login", json={"email": email, "password": "sai-het-roi"})
    assert r.status_code == 401
    assert r.get_json()["error"] == "invalid_credentials"


def test_email_khong_ton_tai_van_401_khong_lo_su_ton_tai(client):
    r = client.post("/auth/login",
                    json={"email": f"khong-co-{uuid.uuid4().hex[:8]}@example.com",
                          "password": "password123"})
    assert r.status_code == 401
    assert r.get_json()["error"] == "invalid_credentials"


def test_token_phat_ra_dung_duoc_voi_middleware_cu(client):
    """Token vẫn do `tokens.make_token` phát và `/auth/me` vẫn đọc được."""
    email, pw = _tao_user(client)
    tok = client.post("/auth/login", json={"email": email, "password": pw}).get_json()["token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200
    assert me.get_json()["user"]["email"] == email


def test_provider_local_tuong_minh_giong_het_khong_ghi_provider(client):
    email, pw = _tao_user(client)
    a = client.post("/auth/login", json={"email": email, "password": pw})
    b = client.post("/auth/login", json={"email": email, "password": pw, "provider": "local"})
    assert a.status_code == b.status_code == 200
    assert a.get_json()["user"] == b.get_json()["user"]


# ── Từ chối mọi provider ngoài ───────────────────────────────────────────────
@pytest.mark.parametrize("bad_provider", ["nks", "NKS", "khong-co-that"])
def test_provider_ngoai_va_provider_la_bi_400_invalid_provider(client, bad_provider):
    email, pw = _tao_user(client)
    r = client.post("/auth/login",
                    json={"email": email, "password": pw, "provider": bad_provider})
    assert r.status_code == 400
    assert r.get_json()["error"] == "invalid_provider"
    assert "token" not in r.get_json()


def test_loi_invalid_provider_khong_chan_dang_nhap_local(client):
    email, pw = _tao_user(client)
    for _ in range(3):
        r_bad = client.post("/auth/login",
                            json={"email": email, "password": pw, "provider": "nks"})
        assert r_bad.status_code == 400
    r_local = client.post("/auth/login", json={"email": email, "password": pw})
    assert r_local.status_code == 200
    assert r_local.get_json()["token"]
