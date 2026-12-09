# Performance before / after (production)

Release: main `91a68a1` (PRs #272, #273, #274, #275 via #276, plus #277), deployed 2026-12-09
~15:12 UTC after a fresh backup and an owner-signed manifest (backup gate PASS).
Before: production `842da51`, measured the same day.

Method: synthetic account A (empty), fresh browser context per run (cold HTTP cache), 1440x900,
median of 3. "Ready" = time until no "Đang tải" text remains. Scripts: the logged-in harness
described in `API_WATERFALL_ANALYSIS.md`; cache check `scripts/perf/cache-audit.mjs`.

## Logged-in pages

| Page | Ready before | Ready after | LCP before | LCP after | API GETs before → after | Duplicates before → after |
|---|---|---|---|---|---|---|
| /app | 8075 | 5815 | 4728 | 3164 | 9 → 9 | 0 → 0 |
| /app/study | 3458 | 2834 | 12552 | 7700 | 4 → 4 | 0 → 0 |
| /app/study/dashboard | 20497 | 9110 | 3892 | 2476 | 10 → 9 | 1 → 0 |
| /app/study/review | 9732 | 4457 | 9740 | 4408 | 5 → 4 | 1 → 0 |
| /app/study/progress | 20137 | 7725 | 20144 | 7728 | 9 → 8 | 1 → 0 |
| /app/notifications | 6902 | 5840 | 6908 | 5844 | 4 → 4 | 0 → 0 |
| /app/profile | 3854 | 2490 | 3864 | 2496 | 4 → 4 | 0 → 0 |

DOMContentLoaded dropped on every page (598–939 ms → 389–559 ms): smaller entry bundle (#273).

## Why the dashboard went from 20 s to 9 s

Dashboard GETs, per-request completion (Playwright `request.timing()`):

- Before: answered one after another, last at **16.9 s** (one sync gunicorn worker).
- After: `gunicorn -w 1 -k gthread --threads 4`. All nine leave together after `/auth/me`; they
  finish between 1.5 and 4.9 s after start, in overlapping groups of four.

Each request still costs 1.5–2.5 s: the database pooler is in ap-northeast-2, the API in
ap-southeast-2 (~170 ms per round trip, several round trips per request). That is now the
floor. Not changed here (brief: no infrastructure change); fewer round trips per request
(`pool_pre_ping`, several `session_scope` per request) is the next lever and needs the pooler's
idle timeout confirmed first.

## Cache headers (after)

| Response | Cache-Control | Cloudflare |
|---|---|---|
| Every API response (84 sampled, 14 endpoints) | `no-store` | `DYNAMIC` |
| `/assets/*` (hashed) | `public, max-age=31536000, immutable` | `MISS` then `HIT` |
| HTML | `public, max-age=0, s-maxage=300` | `DYNAMIC` |

Two-account audit after deploy: A's marker reached B or anonymous **0 of 56** times. The
remaining `SAME-BODY-AS-A` flags are the empty-account payloads, as in the before run.

## Not measured

- Mobile / throttled network.
- Accounts with real data (many documents, attempts): payloads are larger, timings will be.
- Chat answer streaming: SSE is now capped at two concurrent streams (#277); a third falls back
  to polling. Not load-tested on production.
