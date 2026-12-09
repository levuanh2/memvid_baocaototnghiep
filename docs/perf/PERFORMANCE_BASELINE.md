# Performance baseline (2026-12-08)

Lab data only. No real-user (field) data exists yet: there is no RUM, and Cloudflare Web
Analytics was not read for this report. INP is **not measured** (it needs real interactions).

## What was measured

| Item | Value |
|---|---|
| Production SHA | `842da5174a55fb916d0a430410b36efb26619a8c` (frontend on Render and backend `/health` both report it) |
| Measured at | 2026-12-08, ~18:00 UTC |
| Client | Windows 11 laptop in Vietnam, Playwright 1.63.0 Chromium (headless) |
| Script | `FE/perf/measure.mjs`, summary `FE/perf/summarize.mjs` |
| Profiles | `slow4g`: 150 ms RTT, 1.6 Mbps down, 750 kbps up, CPU x4, 390x844 (Lighthouse mobile preset). `desktop`: no throttling, 1440x900 |
| Cold | fresh browser context (empty HTTP cache) |
| Warm | reload in the same context right after the cold load |
| Samples | 5 per route and profile; median (p50) and p75 |

Metrics come from the page itself: Navigation Timing (TTFB = `responseStart`), Paint Timing
(FCP), `largest-contentful-paint` and `layout-shift` observers, and Resource Timing
`transferSize` for bytes and request counts.

## Production, public routes

| path | profile | cache | n | TTFB ms | FCP ms (p50/p75) | LCP ms (p50/p75) | CLS | requests | transfer KB | JS KB |
|---|---|---|---|---|---|---|---|---|---|---|
| / | slow4g | cold | 5 | 186 | 1976 / 1984 | 1976 / 1984 | 0.001 | 22 | 429.8 | 146.1 |
| / | slow4g | warm | 5 | 71 | 480 / 480 | 480 / 480 | 0.000 | 22 | 1.4 | 0.0 |
| /login | slow4g | cold | 5 | 187 | 1972 / 1996 | 1972 / 1996 | 0.000 | 23 | 399.5 | 150.2 |
| /login | slow4g | warm | 5 | 68 | 640 / 656 | 640 / 656 | 0.000 | 23 | 1.4 | 0.0 |
| / | desktop | cold | 5 | 204 | 496 / 504 | 496 / 504 | 0.008 | 22 | 429.8 | 146.1 |
| / | desktop | warm | 5 | 66 | 116 / 124 | 116 / 124 | 0.000 | 22 | 1.4 | 0.0 |
| /login | desktop | cold | 5 | 174 | 712 / 748 | 712 / 748 | 0.003 | 23 | 399.5 | 150.2 |
| /login | desktop | warm | 5 | 66 | 424 / 424 | 424 / 424 | 0.000 | 23 | 1.4 | 0.0 |

Cold Landing on slow 4G, by size: JS 146 KB (entry 80, `markdown` 48, `react` 18), CSS 23 KB,
fonts ~250 KB (Be Vietnam Pro 5 weights x latin / latin-ext / vietnamese, plus IBM Plex Mono).

"Warm" here is a reload inside Render's `max-age=14400`, so every asset came from the browser
cache. A visitor returning after 4 h revalidates every asset instead (see
`CLOUDFLARE_CACHE_POLICY.md`); that case is not in this table.

## Response headers seen (production)

| URL | Cache-Control | cf-cache-status |
|---|---|---|
| `/`, `/app/library` (SPA HTML) | `public, max-age=0, s-maxage=300` | DYNAMIC |
| `/assets/index-*.js` (hashed) | `public, max-age=14400, s-maxage=300` | REVALIDATED |
| `/studymap-mark.svg` (unhashed) | `public, max-age=14400, s-maxage=300` | HIT |
| `api.studymap.space/health` | none | DYNAMIC |
| `api.studymap.space/api/me/preferences` (401) | none | DYNAMIC |
| missing `/assets/x.js` | `max-age=14400`, 404 text/plain | MISS |

Brotli on HTML and JS, HTTP/3 advertised (`alt-svc: h3`).

## Not measured yet (needs a logged-in session)

Dashboard, Library, Workspace, Chat/RAG, Reader, Summary, Mind Map, Quiz, Review, Notes,
Progress, Settings, Export Studio; API response times per route; two-account cache isolation.
The agent does not type passwords on studymap.space or create accounts there without the
owner's approval.
