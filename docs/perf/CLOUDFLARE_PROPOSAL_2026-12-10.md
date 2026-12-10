# Cloudflare and cache headers: what was read, what is proposed (2026-12-10)

Nothing was changed in Cloudflare, Render or DNS. No rule was applied, no cache purged, no paid
feature enabled.

## Live headers read 2026-12-10 (production `bc67fb7`)

Read with plain GETs (`scratchpad/perfauth/headers.mjs`; the token is read from the saved test
session and never printed).

| Resource | Status | Cache-Control | CF-Cache-Status |
|---|---|---|---|
| HTML `/app/study/dashboard`, `/` | 200 | `public, max-age=0, s-maxage=300` | DYNAMIC |
| `/assets/index-CDSWGn8B.js`, 1st | 200 | `public, max-age=31536000, immutable` | MISS |
| same, 2nd | 200 | same | HIT |
| `/health` | 200 | `no-store` | DYNAMIC |
| `/auth/me`, `/api/library`, `/api/progress/overview`, `/api/review/queue`, `/api/notifications`, `/api/me/preferences` with token | 200 | `no-store` | DYNAMIC |
| same without token | 401 | `no-store` | DYNAMIC |

Zone settings as read in the audit the same day (Free plan, no Cache Rules ruleset, no active
Page Rules, no Worker routes, Browser Cache TTL 4 h, Brotli/HTTP2/HTTP3 on, Early Hints and
Rocket Loader off). They were not re-read through the Cloudflare API in this pass: the connector
needed re-authentication. Re-read them before applying anything below.

## Assessment

- Hashed assets: already long-lived and immutable, cached at the edge. Keep.
- HTML: `max-age=0` makes browsers revalidate on each load; Cloudflare does not cache it
  (DYNAMIC), so a release is picked up at once. Keep. The `s-maxage=300` is Render's default and
  only matters if a shared cache ever stores HTML; it does not today.
- Private API and auth: every sampled response, 200 and 401, is `no-store` and DYNAMIC. The
  protection is the origin header (`after_request` in Flask) plus Cloudflare not caching JSON by
  default. There is no explicit bypass rule.
- Browser Cache TTL 4 h does not override the origin headers above (it applies only when the
  origin sends none). No change.
- Early Hints, Rocket Loader, Auto Minify off: no measurement shows a gain; Rocket Loader would
  defer the module entry and is a risk. No change.

## Optional proposal (defence in depth, not required for speed)

One Cache Rule so that a future "Cache Everything" or zone default change can never store API
answers:

| Field | Value |
|---|---|
| Rule name | `api-bypass` |
| When | `(http.host eq "api.studymap.space")` |
| Then | Cache eligibility: **Bypass cache** |
| Scope | API hostname only. `studymap.space` (HTML, assets) untouched. |
| Plan | Free (Cache Rules are available on Free). |

Verification after applying: the API rows of the table above must still read `no-store` and
`DYNAMIC` (Bypass would show `BYPASS` or `DYNAMIC`), and asset rows must still go MISS then HIT.

Rollback: delete the rule (Caching > Cache Rules). No purge needed: the rule only stops storing.

Not proposed: Cache Everything on any hostname, longer HTML TTL, longer zone-wide TTLs. Faster
private data comes from the client cache and the backend profile, not from the CDN.
