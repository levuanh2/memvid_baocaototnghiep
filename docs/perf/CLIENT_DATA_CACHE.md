# Client data cache, per-section loading and route prefetch (2026-12-10)

Branch `perf/data-loading-cache`, from production `bc67fb7`. Input: `docs/StudyMap-audit-tat-ca-tab.md`.

## What changed for the user

| Where | Before (bc67fb7) | After |
|---|---|---|
| Tổng quan | Skeleton for the whole page until `/api/library` answered; library error replaced the page | Heading and every block appear on their own; library slow or failed affects only the top blocks |
| Tiến độ | One `Promise.all` of six requests, nothing drawn before the slowest | Stats, summary + concepts, chart + attempts each appear with their own data; a failed part shows its own error and retry |
| Thư viện | Skeleton on every visit | Last list of this account drawn at once, refreshed quietly |
| Coming back to Tổng quan / Tiến độ / Thư viện | Every request again, skeleton again | Last answer drawn at once, refreshed in the background |
| Full load of a signed-in page | `/auth/me`, then the page chunk, then the data, one after another; full-screen spinner | Chunk and data start during `/auth/me`; the empty app frame is shown instead of the spinner |
| Hover / focus on a sidebar item | nothing | that page's chunk is preloaded (no API call) |
| Đọc nguồn | Section heading, then the same heading again from the extracted text | One heading when they say the same thing |
| Bản đồ kiến thức (empty) | "Chưa dựng sơ đồ…", "Dựng sơ đồ kiến thức" | "Tài liệu này chưa có bản đồ kiến thức", "Dựng bản đồ kiến thức", one line on how it differs from the mind map |

## Cache policy (`FE/src/utils/apiCache.js`)

| Rule | Value |
|---|---|
| Storage | Memory of the tab only. Nothing in localStorage, IndexedDB, Service Worker or a CDN. A reload starts empty. |
| Key | Request path with its query (`/api/progress/attempts?limit=200`). The token is never part of a key, a log or a report. |
| Scope | The token in use. Every access compares it with the token the cache was filled under; a different one (login, logout, switch, another tab) empties the cache and drops reads in flight. |
| Fresh | 15 s: a page mounted within 15 s of the last answer does not ask again. |
| Stale | 15 s to 10 min: drawn at once, asked again in the background, replaced when the answer comes. |
| Expired | Older than 10 min: not drawn; the page shows its skeleton. |
| Size | 60 entries, least recently stored dropped first. |
| Writes | Any `apiFetch` with POST/PUT/PATCH/DELETE marks every entry stale before and after the request and stops reads in flight from storing. |
| Deletes | DELETE and `POST /api/documents/bulk` forget every entry (a removed document must not flash back). |
| Late answers | An answer for a previous token, or one that was in flight across a write, is returned to its caller but never stored. |
| Shared requests | Identical reads in flight share one request. Unmounting a page does not abort it; its answer is just not applied. |
| Errors | No automatic retry. A failed refresh keeps the last data on screen and offers "Thử lại" for that block. 401 keeps the existing session-expired handling. |
| Cached reads | `/api/library`, `/api/documents`, `/api/collections`, `/api/progress/{overview,concepts,attempts,weekly}`, `/api/activity/recent`, `/api/review/{queue,calendar}`, `/api/notifications`, `/api/notifications/unread-count`. Quiz, attempt, job, chunk and document-detail reads are not cached. |

Calling a read function still always asks the network; only `fn.peek()` reads the cache. Pages
use `useCachedQuery(fn, ...args)` to get `{ data, loading, refreshing, error, reload }`.

## Account isolation, checked by tests

- `apiCache.test.js`: another token never sees the first token's answers; an answer for the
  previous token that arrives after the switch is not stored; no token empties the cache; an edit
  marks stale; a delete forgets; a read in flight during a write is not stored; LRU bound.
- `ProtectedRoute.prefetch.test.jsx`: during the restore the frame shows nothing about the
  account and nothing of the page; prefetch only with a token.
- `DocumentList.cache.test.jsx`: a refresh that started before a write does not put old rows back.

## Prefetch rules (`FE/src/routePrefetch.js`)

- During the session restore, only for the route being opened, only with a token: the page chunk
  plus the same reads the page makes (it joins them instead of repeating them). Data goes to the
  memory cache; the page draws it only after `/auth/me` succeeded. If the token is refused, the
  cache is emptied by the scope check.
- Hover or focus on a sidebar item: the chunk only. No data, so a pointer passing over the menu
  never adds API load.
- Each route at most once per page load.

## Below-the-fold deferral (brief item 8): not shipped

Considered deferring the Dashboard's lower blocks (recent activity, weak concepts, recent attempts)
behind an IntersectionObserver. Not shipped, because:
- After this change those requests no longer hold anything back: each block renders on its own,
  and the top blocks do not wait for them.
- At 1440x900 the "Nhìn lại nhịp học" block starts near the fold, so deferral would mostly add a
  visible pop-in on a normal first scroll.
- The real cost they add is server concurrency (gthread x4, one DB ~170 ms away). That is the
  backend profile's subject (branch `perf/api-library-profile`), not something a rootMargin fixes.
No 150/300/500 px experiment was run; revisit only if the backend profile shows those requests
delaying `/api/library` in production.

## Not covered

- ReviewSchedule, Notifications, QuizSetup and the workspace still load as before (they benefit
  from shared in-flight reads only).
- No change to Cloudflare or Render headers. See `CLOUDFLARE_PROPOSAL_2026-12-10.md`.

## Before / after (lab, same build conditions)

`scripts/perf/nav-bench.mjs lab`: production build of each SHA (`VITE_API_BASE=http://localhost:8080`,
`vite preview`), API answered by Playwright fixtures with fixed latencies (`/auth/me` 700 ms,
`/api/library` 2600 ms, `/api/progress/overview` 1700 ms, …; see the file). Chromium 153.
Desktop 1440x900 unthrottled, median of 5. Mobile 390x844, 150 ms RTT, 1.6/0.75 Mbps, CPU 4x,
median of 3 (too few for a p95; none is claimed). Before = `bc67fb7`, after = `b4dd7df`.
`first` = first data block drawn, `ready` = every block drawn (these are content marks, not LCP).
"cold" = new browser context; "return" = SPA navigation back after visiting the other page.

| Scenario | Desktop first | Desktop ready | Mobile first | Mobile ready | CLS mobile |
|---|---|---|---|---|---|
| Tổng quan cold | 3747 -> **1232** | 3747 -> **2732** | 5564 -> **2885** | 5564 -> **4383** | 0 -> 0 |
| Tiến độ cold | 3756 -> **1428** | 3756 -> **1821** | 5703 -> **3125** | 5703 -> **3455** | 0 -> 0.021 |
| Thư viện cold | 3754 -> **2696** | 3754 -> **2696** | 5650 -> **4413** | 5650 -> **4413** | 0.037 -> 0.037 |
| Ôn tập cold | 2045 -> 2017 | 2061 -> 2026 | 4066 -> 3303 | 4066 -> 3303 | 0 -> 0 |
| Thông báo cold | 2150 -> 2122 | 2150 -> 2122 | 3943 -> 3339 | 3943 -> 3339 | 0 -> 0 |
| Return to Tổng quan | 2637 -> **29** | 2943 -> 340 | 2856 -> **140** | 3226 -> 493 | 0 -> 0 |
| Return to Tiến độ | 2636 -> **21** | 2939 -> 332 | 2771 -> **3** | 3085 -> 3 | 0 -> 0 |
| Return to Thư viện | 2640 -> **0** | 2941 -> 344 | 2778 -> **3** | 3133 -> 3 | |

FCP (first paint of the frame) desktop 1144 -> ~400 ms, mobile ~2870 -> ~2400 ms: the frame is
drawn while `/auth/me` runs. API calls per cold Tổng quan: 9 -> 9, duplicates 0 -> 0; on a
return 12 (2 duplicates) -> 0-1.

## Production baseline (bc67fb7, before this branch)

`nav-bench prod`, test account A (empty library), desktop median of 5, mobile median of 3.
Desktop: Tổng quan cold first 9160 / ready 9243 ms; Tiến độ 9799; Thư viện 9543; return to
Tổng quan 11412, to Tiến độ 19093. Mobile: Tổng quan 10047 / 11083; return to Tiến độ 20282.
Almost all of it is API time (one DB round trip ~170 ms, sequential statements). The client cache
removes it from **returns** only. A first open or a reload (F5, new tab, new login) still pays it:
this branch only draws each block as soon as its own answer arrives and starts the requests
during `/auth/me`. The server side is in the backend PR (#280); the first open will stay slow
until that and further server work land. After deploy, re-run `nav-bench prod` to measure.
