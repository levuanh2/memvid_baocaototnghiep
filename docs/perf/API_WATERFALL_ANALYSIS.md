# API waterfall analysis (Phase I)

Base: `origin/main` 66d15cdd. Branch `perf/progressive-audit`. Date 2026-12-09.

## Method

Fixture harness (Vite dev server, `playwright.fixture.config.js`), API mocked with a fixed
150 ms delay per request so sequential chains show up as steps in start time. Chromium,
1440x900, signed-in fixture user, one document. Each route loaded once; every request to the API
origin logged with its start time. The temporary spec is not committed; the method is the
route handler shown below.

```js
await page.route(/localhost:8080\//, async (r) => { log.push([Date.now() - t0, r.request().method(), pathname]);
  await sleep(150); return r.fulfill(json(...)); });
```

The dev server runs React StrictMode, which mounts every effect twice, so every request appeared
twice. Counts below are halved; that is an inference, not a production measurement. The
review-queue duplicate is real either way: it showed 4 times in dev (two callers x StrictMode).
Confirming on a production build is open.

## Findings

| route | requests (production) | shape | issue |
|---|---|---|---|
| all signed-in routes | `/auth/me`, then everything else | auth gate, then one parallel batch | expected: private data must not load before the session is verified |
| all signed-in routes | `/api/notifications/unread-count`, `/api/review/queue` | sidebar badge counts (AppFrame) | **`/api/review/queue` also requested by Dashboard, Progress and Review: 2 identical requests per load** |
| `/app/study/progress` | overview, concepts, attempts, library, then weekly + review queue | **two sequential batches** | weekly and queue waited for the four main requests though they depend on nothing |
| `/app/study/dashboard` | library, overview, concepts, attempts, queue, weekly, recent | one parallel batch, `Promise.allSettled` per section | none |
| `/app/study` (Library) | library | single request | none |
| `/app` (workspace) | usage, list-indexed, vision status, mindmap capability, mindmaps, summaries | one parallel batch | none |
| `/app/study/review` | queue, calendar | parallel | duplicate queue (badge), see above |
| `/app/notifications`, `/app/study/quiz/new`, `/app/profile` | one page request each | parallel with badge counts | none |

## Changes in this branch

1. **Progress page, one batch.** `LearningProgress.jsx`: the six requests start together. Error
   handling unchanged: a failure of the four main requests shows the page error, weekly or queue
   failing shows "Chưa tải được" on that stat only. Test: `LearningProgress.parallel.test.jsx`.
2. **In-flight dedup for the V7 API.** `utils/v7Api.js`: overlapping identical GETs share one
   request. Not a cache: the entry leaves when the request settles. The key includes the bearer
   token, so a request made for one account is never handed to another; a finished mutation
   (`markReviewed`, `rescheduleReview`, notification read) drops every entry. Test:
   `v7Api.dedup.test.js` (shared, per-account, no reuse after settle, mutation ordering).

Measured after (same harness, dev): every duplicate of `/api/review/queue`,
`/api/notifications/unread-count`, `/api/progress/weekly`, `/api/activity/recent` and
`/api/review/calendar` is gone, including StrictMode's.

## Not changed

- The `/auth/me` gate stays first (brief: no private data before the session is verified).
- No client cache across navigations: returning to a page refetches. A cross-page cache needs a
  per-user invalidation design (brief, Phase J); not started.
- `studyApi` calls are not deduped: no production duplicate was found among them.
- AbortController on unmount: pages do not cancel their requests. Not audited page by page.
  React 18 drops a `setState` after unmount silently, so the cost is bandwidth and server work for
  a page the user left, not wrong data. Candidate for a later PR.
