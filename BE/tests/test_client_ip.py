"""Client address for rate limits: forwarded headers only from trusted proxies (V9.6, D15)."""
from __future__ import annotations

import pytest

from app.domains.auth import gioi_han
from app.domains.auth.client_ip import client_ip, parse_trusted

CF = parse_trusted("173.245.48.0/20, 2400:cb00::/32")     # two real Cloudflare ranges
CF_EDGE, CF_EDGE6 = "173.245.48.10", "2400:cb00::1"
LOCAL = parse_trusted("127.0.0.1/32, 173.245.48.0/20")     # host proxy in front of the app, then Cloudflare


def test_untrusted_peer_ignores_forwarded_headers():
    assert client_ip("203.0.113.9", ["1.2.3.4"], CF) == "203.0.113.9"
    assert client_ip("203.0.113.9", ["1.2.3.4"], ()) == "203.0.113.9"


def test_nothing_trusted_by_default_even_from_a_proxy_address():
    assert client_ip(CF_EDGE, ["198.51.100.7"], parse_trusted("")) == CF_EDGE


def test_trusted_proxy_gives_the_address_it_saw_not_what_the_client_wrote():
    # The client wrote "1.1.1.1"; Cloudflare appended the real address 198.51.100.7.
    assert client_ip(CF_EDGE, ["1.1.1.1, 198.51.100.7"], CF) == "198.51.100.7"


def test_multiple_forwarded_headers_are_one_list_in_order():
    assert client_ip(CF_EDGE, ["1.1.1.1", "198.51.100.7"], CF) == "198.51.100.7"


def test_multi_hop_skips_every_trusted_proxy():
    # client -> Cloudflare -> host proxy on 127.0.0.1 -> app
    assert client_ip("127.0.0.1", ["6.6.6.6, 198.51.100.7, " + CF_EDGE], LOCAL) == "198.51.100.7"


def test_a_spoofed_trusted_looking_entry_is_not_skipped_past_the_real_client():
    # The client wrote a Cloudflare address; it sits LEFT of the real one, so it is never reached.
    assert client_ip(CF_EDGE, [CF_EDGE + ", 198.51.100.7"], CF) == "198.51.100.7"


@pytest.mark.parametrize("bad", ["not-an-ip", "999.1.1.1", "1.2.3", "", "::g", "1.2.3.4:80", "<script>"])
def test_malformed_entry_falls_back_to_the_last_trusted_hop(bad):
    assert client_ip(CF_EDGE, [f"198.51.100.7, {bad}"], CF) == CF_EDGE


def test_ipv6_client_and_proxy():
    assert client_ip(CF_EDGE6, ["2001:db8::5"], CF) == "2001:db8::5"
    assert client_ip(CF_EDGE6, ["2001:DB8:0::5"], CF) == "2001:db8::5"      # canonical form


def test_ipv4_mapped_peer_is_matched_as_ipv4():
    assert client_ip("::ffff:" + CF_EDGE, ["198.51.100.7"], CF) == "198.51.100.7"


def test_all_hops_trusted_returns_the_leftmost_trusted_hop():
    assert client_ip("127.0.0.1", [CF_EDGE], LOCAL) == CF_EDGE


def test_missing_peer():
    assert client_ip(None, ["1.2.3.4"], CF) == "unknown"


def test_bad_cidr_raises_instead_of_trusting_nobody_silently():
    with pytest.raises(ValueError):
        parse_trusted("173.245.48.0/20, cloudflare")


# ── Through the app: the login IP limit can no longer be dodged with a header ─────────────
@pytest.fixture(autouse=True)
def _clean():
    gioi_han.reset_for_tests()
    yield
    gioi_han.reset_for_tests()


def _fail_logins(monkeypatch):
    from app.application import auth as app_auth

    def _hong(*a, **k):
        raise app_auth.InvalidCredentials("sai")
    monkeypatch.setattr(app_auth, "dang_nhap", _hong)


def test_spoofed_xff_from_an_untrusted_peer_shares_one_ip_bucket(client, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "_TRUSTED_PROXIES", ())
    _fail_logins(monkeypatch)
    for i in range(gioi_han.SO_LAN_TOI_DA):
        client.post("/auth/login", json={"email": f"u{i}@example.test", "password": "x"},
                    headers={"X-Forwarded-For": f"10.0.0.{i}"}, environ_base={"REMOTE_ADDR": "203.0.113.9"})
    r = client.post("/auth/login", json={"email": "fresh@example.test", "password": "x"},
                    headers={"X-Forwarded-For": "10.0.0.250"}, environ_base={"REMOTE_ADDR": "203.0.113.9"})
    assert r.status_code == 429      # before V9.6: 401, a new "IP" per request


def test_trusted_proxy_keeps_users_behind_one_edge_apart(client, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "_TRUSTED_PROXIES", CF)
    _fail_logins(monkeypatch)
    for i in range(gioi_han.SO_LAN_TOI_DA):
        client.post("/auth/login", json={"email": f"u{i}@example.test", "password": "x"},
                    headers={"X-Forwarded-For": "198.51.100.7"}, environ_base={"REMOTE_ADDR": CF_EDGE})
    blocked = client.post("/auth/login", json={"email": "fresh@example.test", "password": "x"},
                          headers={"X-Forwarded-For": "198.51.100.7"}, environ_base={"REMOTE_ADDR": CF_EDGE})
    other = client.post("/auth/login", json={"email": "fresh2@example.test", "password": "x"},
                        headers={"X-Forwarded-For": "198.51.100.8"}, environ_base={"REMOTE_ADDR": CF_EDGE})
    assert blocked.status_code == 429
    assert other.status_code == 401   # a different user on the same edge is not locked out


@pytest.mark.parametrize("wide", ["0.0.0.0/0", "::/0", "128.0.0.0/1", "10.0.0.0/7", "2000::/3",
                                  "173.245.48.0/20, 0.0.0.0/0"])
def test_an_all_address_or_huge_network_is_refused(wide):
    with pytest.raises(ValueError, match="too wide"):
        parse_trusted(wide)


def test_the_widest_accepted_networks_still_parse():
    assert len(parse_trusted("10.0.0.0/8, 2400::/16")) == 2
