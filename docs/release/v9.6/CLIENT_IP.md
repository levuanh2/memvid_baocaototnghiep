# Client address for rate limits (V9.6, owner decision D15)

## What changed

`_client_ip()` used to return the **leftmost** `X-Forwarded-For` entry. That entry is the one the
client writes. Every proxy appends the address it saw to the end of the list, so the first item
is whatever the sender typed. Anyone could send `X-Forwarded-For: <random>` on each request and
get a fresh "IP" every time. That walked past every per-IP limit:

- `login:ip`
- `register:ip`
- `grant:ip`
- `pass:ip`
- the Redis limiter's `ip:` scope

The per-identifier login limit still held, so this was a bypass of the IP limits, not of every
limit.

From V9.6 the backend works out the client address like this:

1. The TCP peer is the client unless the peer is listed in `TRUSTED_PROXY_CIDRS`.
2. When the peer is a trusted proxy, `X-Forwarded-For` (all such headers, in order) is read
   **from the right**. Trusted proxies are skipped, and the first address that is not trusted
   is the client.
3. A malformed entry stops the walk, and the last trusted hop is used. That is conservative:
   the user shares a bucket with the proxy. A forged value is never used.
4. `TRUSTED_PROXY_CIDRS` empty or unset means trust nobody. A malformed value stops the process
   at boot, so a typo cannot silently fall back to trusting nobody.

The code is in `BE/app/domains/auth/client_ip.py`. The tests are in `BE/tests/test_client_ip.py`.
4 mutations of the rule were each caught by a failing test.

## What is known about production (2026-12-06, read-only checks)

- `https://api.studymap.space/health` answers with `Server: cloudflare` and a `CF-RAY` header,
  so the API host is proxied by Cloudflare.
- `docker-compose.prod.yml` publishes the backend on host port `8080` (`0.0.0.0`). It runs
  gunicorn directly, with no nginx in front inside the compose file.
- **Not known:** whether Cloudflare reaches the EC2 instance directly, through Cloudflare Tunnel
  (`cloudflared`), or through a host proxy. Also not known: whether port 8080 accepts
  connections from anywhere, or only from Cloudflare. The repository does not record this, and
  the agent has no access to the EC2 instance or to Cloudflare. **Nothing here assumes an
  answer.**

## What happens if the release ships with `TRUSTED_PROXY_CIDRS` empty

This is safe against spoofing. But every request behind Cloudflare then carries the address of
a Cloudflare edge, not the user's. The in-process limits count only **failures**:

- **5 failed logins in 10 minutes from one edge address lock that edge for everyone using it.**
  In Vietnam that is a small number of edges, so a single attacker (or a few users mistyping)
  can lock out other users for 10 minutes.
- The per-account limit is unchanged and still protects each account.

So production must set `TRUSTED_PROXY_CIDRS` before or together with this release.

## Owner checklist (one sitting)

Run these on the EC2 instance as read-only commands. They change nothing.

1. **Is a host proxy in front of the container?**
   - `sudo ss -ltnp | grep -E ':(80|443|8080)\b'` shows which processes listen.
   - `systemctl status cloudflared` shows whether a tunnel is running.
2. **Who connects to the backend?** While the site is in use, run
   `sudo ss -tn state established '( sport = :8080 )'` and look at the peer column. Gunicorn's
   access log is off in this compose file, so the logs will not show peers.
   - Cloudflare edges have addresses from https://www.cloudflare.com/ips/.
   - A tunnel or a host proxy shows `127.0.0.1` or the docker gateway (`172.17.0.1`).
3. **Can the origin be reached without Cloudflare?** In the EC2 Security Group, look at the
   inbound rule for 8080 (or 80/443).
   - If the source is `0.0.0.0/0`, the origin is reachable directly. Restrict it to the
     Cloudflare ranges, or move to a tunnel. That change is an owner-approved production
     change, and the agent does not make it.
4. **Set the variable** in `/opt/memvid/env/.env` to match what step 2 showed:
   - Cloudflare reaches gunicorn directly: the Cloudflare IPv4 and IPv6 ranges, comma-separated.
   - Tunnel or host proxy: its address (for example `127.0.0.1/32` or `172.17.0.1/32`), **plus**
     the Cloudflare ranges if that proxy forwards Cloudflare's header.
5. After deploy, sign in once from a phone on mobile data and once from Wi-Fi. Check that a
   failed login from one does not count against the other. The two should be separate
   `login:ip` buckets; the app logs no IPs, so check by behaviour.

## CORS (D18)

On 2026-12-06, production returned `Access-Control-Allow-Origin: https://studymap.space` for
that origin only. `https://www.studymap.space` and an unrelated origin got no header. That is
correct, and no change is needed.

`.env.example.aws` used to recommend `CORS_ORIGINS=*`. It now shows the exact origin. The
one-time reset-link tool (#259) refuses `*` or an unset value.
