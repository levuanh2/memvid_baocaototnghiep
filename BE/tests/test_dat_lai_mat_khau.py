"""One-time password reset (V9.5 Phase I). Store is faked: the logic under test is the link."""
from __future__ import annotations

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from app.application import dat_lai_mat_khau as dl

UID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def store(monkeypatch):
    from app.domains.auth import identities_store, users_store
    row = {"user_id": UID, "password_hash": generate_password_hash("old-password"), "token_version": 3}
    nks = set()

    def replace(uid, expected, expected_tv, new):
        if uid != UID or row["password_hash"] != expected or row["token_version"] != expected_tv:
            return False
        row.update(password_hash=new, token_version=row["token_version"] + 1)
        return True

    monkeypatch.setattr(users_store, "get_by_id", lambda uid: dict(row) if uid == UID else None)
    monkeypatch.setattr(users_store, "replace_password_hash", replace)
    monkeypatch.setattr(identities_store, "find_by_user",
                        lambda provider, uid: {"id": "x"} if uid in nks else None)
    row["nks"] = nks
    return row


def test_link_sets_the_password_and_signs_out_every_session(store):
    dl.dat_lai(dl.tao_token(UID), "new-password-1")
    assert check_password_hash(store["password_hash"], "new-password-1")
    assert store["token_version"] == 4


def test_link_works_only_once(store):
    t = dl.tao_token(UID)
    dl.dat_lai(t, "new-password-1")
    with pytest.raises(dl.LinkKhongDung):
        dl.dat_lai(t, "new-password-2")
    assert check_password_hash(store["password_hash"], "new-password-1")


def test_logout_all_or_password_change_kills_an_issued_link(store):
    t = dl.tao_token(UID)
    store["token_version"] += 1
    with pytest.raises(dl.LinkKhongDung):
        dl.dat_lai(t, "new-password-1")
    t = dl.tao_token(UID)
    store["password_hash"] = generate_password_hash("changed-elsewhere")
    with pytest.raises(dl.LinkKhongDung):
        dl.dat_lai(t, "new-password-1")


def test_expired_tampered_or_foreign_links_are_refused(store):
    t = dl.tao_token(UID)
    for bad in ("", "x", t[:-2] + "AA", t + "x"):
        with pytest.raises(dl.LinkKhongDung):
            dl.dat_lai(bad, "new-password-1")
    with pytest.raises(dl.LinkKhongDung):
        dl.dat_lai(t, "new-password-1", max_age=-1)
    from app.domains.auth import tokens
    login_token = tokens.make_token({"user_id": UID, "token_version": 3})
    with pytest.raises(dl.LinkKhongDung):  # a session token is not a reset link (other salt)
        dl.dat_lai(login_token, "new-password-1")


def test_weak_password_keeps_the_link_usable(store):
    t = dl.tao_token(UID)
    with pytest.raises(dl.MatKhauYeu):
        dl.dat_lai(t, "short")
    dl.dat_lai(t, "long-enough-1")


def test_legacy_nks_account_is_treated_as_local_and_can_reset_password(store, client, capsys, monkeypatch):
    """Existing accounts with an `identities.provider == 'nks'` row can obtain a reset link
    and set a password after NKS removal."""
    from scripts import tao_link_dat_lai_mat_khau as cli
    monkeypatch.setattr("shared.env_loader.load_project_env", lambda: None)
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example")
    store["nks"].add(UID)
    assert cli.main(["--user-id", UID, "--base-url", "https://app.example"]) == 0
    url = capsys.readouterr().out.strip()
    assert url.startswith("https://app.example/reset-password#")
    token = url.split("#", 1)[1]
    r = client.post("/auth/password-reset", json={"token": token, "password": "new-password-1"})
    assert r.status_code == 200
    assert check_password_hash(store["password_hash"], "new-password-1")


def test_unknown_user_gets_no_link(store):
    with pytest.raises(dl.LinkKhongDung):
        dl.tao_token("22222222-2222-2222-2222-222222222222")


def test_endpoint_answers_without_revealing_the_cause(store, client):
    r = client.post("/auth/password-reset", json={"token": "nope", "password": "new-password-1"})
    assert r.status_code == 400 and r.get_json() == {"error": "invalid_reset_link"}
    t = dl.tao_token(UID)
    r = client.post("/auth/password-reset", json={"token": t, "password": "short"})
    assert r.status_code == 400 and r.get_json() == {"error": "weak_password"}
    r = client.post("/auth/password-reset", json={"token": t, "password": "new-password-1"})
    assert r.status_code == 200
    r = client.post("/auth/password-reset", json={"token": t, "password": "new-password-2"})
    assert r.get_json() == {"error": "invalid_reset_link"}


def test_cli_prints_only_the_link(store, capsys, monkeypatch):
    from scripts import tao_link_dat_lai_mat_khau as cli
    monkeypatch.setattr("shared.env_loader.load_project_env", lambda: None)
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example, https://other.example")
    assert cli.main(["--user-id", UID, "--base-url", "https://app.example/"]) == 0
    out = capsys.readouterr().out.strip()
    assert out.startswith("https://app.example/reset-password#") and "\n" not in out
    with pytest.raises(SystemExit):
        cli.main(["--user-id", UID, "--base-url", "http://app.example"])


def test_logout_all_between_check_and_write_still_kills_the_link(store, monkeypatch):
    """Codex #259 P2: the link was checked, then a logout-all bumped token_version before the
    UPDATE. The write must lose."""
    from app.domains.auth import users_store
    t = dl.tao_token(UID)
    real_get = users_store.get_by_id

    def get_then_logout_all(uid):
        row = real_get(uid)
        store["token_version"] += 1  # lands after the read, before the write
        return row

    monkeypatch.setattr(users_store, "get_by_id", get_then_logout_all)
    with pytest.raises(dl.LinkKhongDung):
        dl.dat_lai(t, "new-password-1")
    assert check_password_hash(store["password_hash"], "old-password")


def test_cli_refuses_anything_but_a_bare_https_origin(store):
    from scripts import tao_link_dat_lai_mat_khau as cli
    for bad in ("https://studymap.example@attacker.example", "https://a.example/path",
                "https://a.example?x=1", "https://a.example#f", "https://", "ftp://a.example",
                "http://a.example", "https://user:pw@a.example"):
        with pytest.raises(SystemExit):
            cli.main(["--user-id", UID, "--base-url", bad])


def test_cli_only_links_to_a_frontend_origin_the_backend_trusts(store, capsys, monkeypatch):
    """Codex #259 round 4 P3: a bare https origin is not enough; it must be in CORS_ORIGINS."""
    from scripts import tao_link_dat_lai_mat_khau as cli
    monkeypatch.setattr("shared.env_loader.load_project_env", lambda: None)
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example")
    with pytest.raises(SystemExit):
        cli.main(["--user-id", UID, "--base-url", "https://attacker.example"])
    for unset in ("*", ""):
        monkeypatch.setenv("CORS_ORIGINS", unset)
        with pytest.raises(SystemExit):
            cli.main(["--user-id", UID, "--base-url", "https://app.example"])
    assert cli.main(["--user-id", UID, "--base-url", "http://localhost:5173"]) == 0
    assert capsys.readouterr().out.startswith("http://localhost:5173/reset-password#")


# ── Rate limits (V9.6) ──────────────────────────────────────────────────────────────────
@pytest.fixture
def _limits():
    from app.domains.auth import gioi_han
    gioi_han.reset_for_tests()
    yield gioi_han
    gioi_han.reset_for_tests()


def test_one_link_is_limited_even_from_many_addresses(store, client, _limits):
    t = dl.tao_token(UID)
    for i in range(_limits.SO_LAN_TOI_DA):
        r = client.post("/auth/password-reset", json={"token": t, "password": "short"},
                        environ_base={"REMOTE_ADDR": f"203.0.113.{i}"})
        assert r.get_json() == {"error": "weak_password"}
    r = client.post("/auth/password-reset", json={"token": t, "password": "new-password-1"},
                    environ_base={"REMOTE_ADDR": "198.51.100.99"})
    assert r.status_code == 429
    assert check_password_hash(store["password_hash"], "old-password")   # nothing changed


def test_a_spoofed_forwarded_header_does_not_reset_the_ip_limit(store, client, _limits, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "_TRUSTED_PROXIES", ())
    for i in range(_limits.SO_LAN_TOI_DA):
        client.post("/auth/password-reset", json={"token": f"forged-{i}", "password": "new-password-1"},
                    headers={"X-Forwarded-For": f"10.0.0.{i}"}, environ_base={"REMOTE_ADDR": "203.0.113.9"})
    r = client.post("/auth/password-reset", json={"token": "forged-new", "password": "new-password-1"},
                    headers={"X-Forwarded-For": "10.9.9.9"}, environ_base={"REMOTE_ADDR": "203.0.113.9"})
    assert r.status_code == 429


def test_success_clears_the_link_counter_but_the_link_is_dead(store, client, _limits):
    t = dl.tao_token(UID)
    client.post("/auth/password-reset", json={"token": t, "password": "short"})
    assert client.post("/auth/password-reset", json={"token": t, "password": "new-password-1"}).status_code == 200
    r = client.post("/auth/password-reset", json={"token": t, "password": "new-password-2"})
    assert r.get_json() == {"error": "invalid_reset_link"}     # replay refused
