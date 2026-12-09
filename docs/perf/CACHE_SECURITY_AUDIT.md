# Cache security audit (two synthetic accounts)

Date: 2026-12-09. Target: production, `api.studymap.space` and `studymap.space`, still on
release 842da51 (before #272 is deployed). Script: `scripts/perf/cache-audit.mjs`.

## Setup

- Two fresh accounts, A and B, registered through the normal sign-up page. The owner typed
  the passwords; the script only reads the saved browser session (`session-a.json`,
  `session-b.json`, git-ignored, never committed).
- A gets a unique marker: `PUT /api/me/preferences {"goal": "perf-audit-A-<timestamp>"}` on
  account A only. Without it both empty accounts return identical bodies and a leak would be
  invisible.
- 14 GET endpoints the app calls on load. Each is requested in the order
  A, B, anonymous, A, B, anonymous, so a response cached for A would be served to the next
  caller.

## Result

| Check | Result |
|---|---|
| A's marker appears in any B or anonymous response | **0 of 56** |
| `/api/me/preferences` returns the marker to A | yes, every time |
| `/auth/me` body differs between A and B | yes |
| Any API response with `CF-Cache-Status: HIT` or `Age > 0` | **0 of 84** — every API response is `DYNAMIC` |
| Anonymous request to a user endpoint | `401` on all except `/api/vision/status` (public by design) |
| API responses carrying `Cache-Control: no-store` | **0 of 84** on 842da51 — the gap #272 closes |

Other identical A/B bodies (`/usage/me`, `/mindmaps`, `/summaries`, review, notifications, …) are
the empty-account payloads (`[]`, zero counts). They are the same JSON, not the same user's data:
the marker test above is the one that discriminates.

## Reading

- **No cross-user leak today.** Cloudflare does not cache the API (`DYNAMIC`), so every request
  reaches Flask, which answers per bearer token.
- **The protection is implicit.** It relies on Cloudflare's default of not caching extension-less
  paths. Production sends no `Cache-Control` on the API, so one "Cache Everything" rule, or any
  shared proxy in between, could store a user's response. #272 makes the origin say `no-store`
  on every API response (and overwrites the `no-cache` that SSE and `send_file` set), so the
  safety no longer depends on a dashboard setting.
- Static site: HTML is `public, max-age=0, s-maxage=300`, `DYNAMIC`. Hashed `/assets/*.js` is
  `public, max-age=14400` and Cloudflare serves it as `HIT` on the second request. #272 raises
  hashed assets to one year `immutable`.

## Re-run after deploy

```bash
PERF_SESSION_DIR=<folder with session-a.json, session-b.json> node scripts/perf/cache-audit.mjs
```

Pass = `FAILURES: 0  LEAKS of A marker to B/anon: 0`. On 842da51 it reports FAILURES because no
response says `no-store` and the empty accounts share bodies; after #272 the `NOT-NO-STORE`
failures must disappear. The `SAME-BODY-AS-A` flags on empty-list endpoints are expected for
fresh accounts; the marker count is the leak verdict.
