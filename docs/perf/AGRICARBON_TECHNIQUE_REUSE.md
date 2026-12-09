# AgriCarbon techniques: what StudyMap reuses (2026-12-08)

Source read: `levuanh2/TEC2026` at `eac487a`, mainly `docs/PERF_WEB_CACHE_LAZY_REPORT.md`,
`web-dashboard/vite.config.ts` and `render.yaml`.

| AgriCarbon technique | StudyMap status | Decision |
|---|---|---|
| `<link rel="preconnect">` to API origin from build-time env (they measured TCP 0.33 s + TLS 0.33 s Vietnam → EC2 Sydney) | missing | **Reused** (this PR): `apiPreconnect` in `FE/vite.config.js` from `VITE_API_BASE` |
| Route code splitting with `React.lazy`, auth/shell in the first chunk | already done (24 lazy routes) | kept; fixed the vendor split that pulled markdown into the entry |
| `server.warmup` for lazy chunks in dev (fixed 17 Playwright timeouts) | not needed so far | not reused; revisit if fixture runs time out on first chunk compile |
| `@tanstack/react-query` in-memory cache, key `['u', userId, …]`, cleared on logout / user switch | not used; StudyMap fetches per page | candidate for the client-cache PR, needs its own audit (contexts already hold some state) |
| Per-source loading/error states on dashboards, stale data kept with "read at HH:MM" | partly (V7 StatRow shows "Chưa tải được" per stat) | audit with a logged-in profile |
| `IntersectionObserver` lazy table, 300 px rootMargin, nested scroll containers | none | candidate where a long list or heavy panel is below the fold |
| Hover/focus prefetch of route chunk + first queries, deduped | none | candidate; chunks only (never AI/mutation calls) |
| GET concurrency limit 4, timeout 30 s, retry only network/502/503/504 | not audited | audit in the API waterfall step |
| Cloudflare DNS-only for API (no cache) | StudyMap API is proxied (`server: cloudflare`, `cf-cache-status: DYNAMIC`) | keep proxied; backend now sends `no-store` explicitly (cache PR) |
| EC2 (Sydney) ↔ DB (Seoul) ~138 ms per round trip | StudyMap has the same layout (pooler `aws-0-ap-northeast-2`) | infrastructure decision, out of scope (no infra moves) |

Not copied: their security-header set in `render.yaml` (separate decision), and TypeScript-only
helpers.
