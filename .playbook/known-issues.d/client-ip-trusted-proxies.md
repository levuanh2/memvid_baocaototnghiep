## Per-IP limits trusted the client-written X-Forwarded-For entry (fixed V9.6, D15)

**Symptom:** found in review of #259 (V9.5): `_client_ip()` returned `X-Forwarded-For`'s FIRST
entry. Any client could send a new value per request and get a fresh bucket in every per-IP
limit (`login:ip`, `register:ip`, `grant:ip`, `pass:ip`, Redis `ip:` scope). The tests in
`test_auth_hardening.py` even simulated "another IP" by sending that header.

**Root cause:** proxies APPEND the address they saw, so only right-hand entries added by
proxies we control mean anything; the left end is client input. Production's API is behind
Cloudflare (`Server: cloudflare`), which appends; the client-written part stays on the left.

**Fix:** `app/domains/auth/client_ip.py`. Forwarded headers are read only when the TCP peer is
in `TRUSTED_PROXY_CIDRS`, walked right to left skipping trusted hops; malformed entry => last
trusted hop. Empty list = trust nobody. `test_auth_hardening.py` now varies `REMOTE_ADDR`.
`test_client_ip.py`: spoofing, multiple headers, multi-hop, malformed v4/v6, v4-mapped peer,
bad CIDR; 4 mutations of the rule all caught.

**Regression risk:** with the variable unset behind Cloudflare, every user shares the edge
address in the per-IP failure limits (5 failures / 10 min locks that edge). Production must set
`TRUSTED_PROXY_CIDRS` from the verified chain (`docs/release/v9.6/CLIENT_IP.md`).

**Prevention:** never read a client address from a header without first checking the peer is a
proxy we trust; tests vary the peer, never a header the client writes.

**V9.6 follow-up (Codex #261 P2):** `parse_trusted` accepted `0.0.0.0/0` and `::/0`, which
would make every direct client a trusted proxy and restore header-controlled identities. It now
refuses any network wider than /8 (IPv4) or /16 (IPv6) at startup. Regression:
`test_an_all_address_or_huge_network_is_refused`.
