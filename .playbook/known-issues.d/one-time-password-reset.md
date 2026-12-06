## `_client_ip()` trusts a client-supplied X-Forwarded-For (pre-existing, found V9.5 #259)

**Status: fixed by #261 (V9.6), see the entry "Per-IP limits trusted the client-written X-Forwarded-For entry" below.**

`BE/app/main.py` `_client_ip()` returns the first `X-Forwarded-For` entry without checking that
the immediate peer is a trusted proxy. A caller can rotate that header on every request and get a
fresh per-IP limiter key. This affects every IP-keyed limiter, including `/auth/login` and
`/auth/password-reset` (Codex #259 P2).

**Not fixed in #259.** The correct fix needs the production proxy chain: Cloudflare and/or an ALB
in front of EC2, and how many hops append to XFF. Changing it blind could collapse all users onto
one proxy IP and lock everyone out. The per-identifier login key is unaffected.

The reset token is an HMAC; a rotated IP gives an attacker more guesses at a signature, not a
feasible forgery.

**Owner/ops action:** state the proxy chain, then derive the IP from the trusted hop (or
`CF-Connecting-IP` when the origin only accepts Cloudflare), and test that a changing XFF from an
untrusted peer keeps one key.

## Reset link: per-link limit and a real-database race test (V9.6, #259)

`/auth/password-reset` counted failures per client address only. With the address fix (#261)
that is sound, but one link could still be tried from many addresses. Now it also counts per
link (sha256 digest of the token, never the token): weak passwords and refusals both count, a
success clears it. `test_auth.py::test_reset_link_used_concurrently_succeeds_once` runs 4
threads on one link against the real `users` table (CI integration job): exactly one succeeds,
the old session is signed out, and a replay is refused. The faked-store tests cannot prove the
race, because the fake's compare-and-set is not atomic; only the SQL UPDATE is.
