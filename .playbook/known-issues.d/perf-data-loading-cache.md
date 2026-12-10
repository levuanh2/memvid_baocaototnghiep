# Dashboard and Tiến độ waited for their slowest request; going back reloaded everything (fixed perf/data-loading-cache, 2026-12-10)

**Symptom (production bc67fb7, audit 2026-12-10 + nav-bench):** Tổng quan showed nothing but a
skeleton until `/api/library` answered (`StudyShell loading={thuVien.dangTai}` swapped the whole
page), although progress and activity had arrived. Tiến độ waited for one `Promise.all` of six
requests. Coming back to a menu repeated every request: Dashboard return 11.4 s median on
production (desktop, 5 samples). A full load ran `/auth/me`, then the lazy page chunk, then the
data, one after another.

**Root cause:** loading state was per page, not per block, and the only client-side sharing was
in-flight dedup in `v7Api.js` (gone as soon as the request settled). `ProtectedRoute` rendered
the lazy page only after the session restore, so its chunk and data could not start earlier.

**Fix:**
- `FE/src/utils/apiCache.js`: memory-only read cache scoped to the token. Token change (login,
  logout, other tab) empties it and drops in-flight reads; any `apiFetch` write marks entries
  stale before and after the request; DELETE and `/api/documents/bulk` drop them; a read that was
  in flight across a write or a token change is not stored. FRESH 15 s, max age 10 min, 60 entries.
- `FE/src/hooks/useCachedQuery.js`: draw cached answer first, revalidate in the background,
  keep old data on error, never abort a shared request on unmount.
- Dashboard / LearningProgress: one query per block, each with its own skeleton, error and retry.
  DocumentList starts from the cache and refreshes quietly (an answer older than a write is dropped).
- `FE/src/routePrefetch.js` + `ProtectedRoute`: chunk and data start during the session restore
  (memory only, drawn after the gate); framed pages show the empty app frame instead of a spinner.

**Regression:** `apiCache.test.js` (account switch, late answer, write/delete, LRU),
`Dashboard.sections.test.jsx`, `LearningProgress.sections.test.jsx`, `DocumentList.cache.test.jsx`,
`ProtectedRoute.prefetch.test.jsx`. Each was red against the bc67fb7 code (or with the guard removed).

**Not covered:** ReviewSchedule, Notifications, QuizSetup, the workspace still load as before
(they benefit only from shared in-flight requests).

## Follow-up fixes on PR #281 (2026-12-10)

- **Answer from account A drawn for account B (Codex review, major).** The cache refused to *store*
  a read that crossed an account switch or a write, but `useCachedQuery` still *drew* it. Root
  cause: the hook checked only its own run id, not the cache generation. Fix: capture
  `cacheGeneration()` per request; if it moved, drop the answer and read again (at most twice).
  Regression: `src/hooks/useCachedQuery.test.jsx` (A->B switch, write in flight); both red with the
  check removed. Prevention: any consumer of a shared cache must apply the same "late answer" rule
  the cache applies to itself, not only the store.
- **Library lost its scroll position on Back (fixture e2e, all browsers).** The restore effect set
  its "done" flag before the animation frame ran. With the list drawn from cache on the first
  render, StrictMode's effect re-run cancelled the frame and found the flag already set. Fix: set
  the flag inside the frame callback. Regression: `e2e-fixture/library-one-list.spec.js` scroll tests.
- Reader heading match removed every `_`, `*`, backtick, so "A_B" matched "AB"; now only emphasis
  wrapping the whole line is ignored (`readerHeading.test.js`).
- Prefetch skips its reads if the token is gone by the time the modules load.

## Round 2 (Codex re-review, 2026-12-10)

- **Account A's answer already on screen stayed after switching to B.** The hook did not know the
  token changed (args unchanged, no re-render). Fix: `tokenStore.onTokenChange` (setToken/
  clearToken in this tab, the "storage" event from others); `useCachedQuery` reads the token with
  `useSyncExternalStore`, tags its state with the token, and drops the data in the same render
  when they differ.
- **After two retries the hook accepted an outdated answer.** Now it never draws one: after two
  retries it shows `OutdatedAnswerError` with "Thử lại".
- **A burst of 401s signed out once per request; a late 401 of an earlier session could sign out
  the new one.** `apiFetch` now fires `auth:unauthorized` only if the token it used is still the
  current token.
- Regression: `useCachedQuery.test.jsx` (A shown then B, logout, other tab, crossed switch, crossed
  write, retry cap) and `api.unauthorizedOnce.test.js`; the new cases fail against round 1.
- Prevention: anything drawn from a per-account source carries the account it was loaded for and
  is compared with the current one at render time, not only when stored.

## Round 3 (Codex re-review, 2026-12-10)

- **Views with their own state (Library, review schedule, sidebar badge) kept account A's data
  after another tab switched to B, and could apply A's late answers.** Patching each view would
  leave the next one open. Fix at the auth boundary: `AuthContext` listens to the `storage` event
  for the token; on a change it drops the user and restores the session again. While it restores,
  `ProtectedRoute` unmounts every private view (state and pending answers go with it) and mounts
  them again for whoever `/auth/me` returns. Another tab signing out sends this tab to /login.
- Regression: `src/auth/AuthContext.otherTab.test.jsx` (A shown, A's refresh in flight, switch to
  B: A gone before /auth/me answers, A's late answer never shown, B's shown; sign-out elsewhere
  redirects). Both fail with the listener removed.
- Prevention: account isolation belongs at the auth boundary (unmount private trees when the
  account changes), with per-view checks as a second layer, not the only one.
- **Follow-up (same day): the round-3 fix remounted the page even when the same person signed in
  again in another tab (every login makes a new token), losing what was being typed.** Now
  `AuthContext` only covers the page (`kiemLai`, a neutral overlay; nothing unmounts) while
  `/auth/me` is asked again. Same user id: cover removed, page and input kept. Another user:
  `ProtectedRoute` keys the private tree by user id, so it remounts. No user: redirect to /login.
  Regression: `AuthContext.otherTab.test.jsx` (switch remounts, same-account relogin keeps the
  typed text, sign-out elsewhere redirects); the switch case fails without the key.

## Round 4 (Codex re-review, 2026-12-10)

- **Study selection/history (`StudyContextProvider`) sits above the auth gate**, so neither the
  gate remount nor logout cleared it: B could see A's selected document/question in Tutor, the
  command palette and the dashboard history. Fix: the provider tracks the signed-in user id and
  resets to `TRANG_THAI_RONG` during render when it changes away from someone (logout or another
  account); same id keeps it, ordinary route changes keep it.
- Regression: `src/study/StudyContextProvider.account.test.jsx` (other account empty, logout
  empty, same id kept); two fail without the reset.
- Prevention: any state mounted above `ProtectedRoute` (main.jsx / App.jsx) must be scoped to the
  user id. Only `AuthProvider` and `StudyContextProvider` live there today; `StorageNotice` holds
  no account data.

## Round 5 (Codex re-review + side-agent note, 2026-12-10): one boundary instead of patches

Each review round found another store that kept account A's data after a switch to B (query
cache, Library/review state, badge, study selection, then browser-stored sources and palette
history). Patching stores one by one kept missing the next one. Now:

- **A different person on this page means a full page load** (`src/auth/taiLaiTrang.js`):
  another tab switching to someone else or signing out, or this tab signing in as someone other
  than the last person seen here (`vao` in `AuthContext`; the token is stored first so the reload
  restores the new session, and the login promise never settles so nothing renders in the old
  page). Every in-memory store goes at once. Same person signing in again (new token) keeps the
  page and what was typed; the page is only covered while `/auth/me` is re-asked.
- **Browser-stored data has an owner** (`memvid.chu_du_lieu`, `nhanChuDuLieu` in
  `phienNguoiDung.js`): before a verified user is shown, a different stored owner drops the
  previous account's session data. Palette search history (`memvidx.palette.history.v1`) is now
  part of that session data.
- **`/auth/me` answers apply only to the token they were asked for**: the mount restore and
  `refreshUser` ignore answers for a replaced token, and `getCurrentUser` clears the token on 401
  only if it is still the one refused.
- Regression: `AuthContext.otherTab.test.jsx` (reload on switch, sign-out elsewhere, A-out-B-in
  here; none for same-person relogin or first sign-in; slow first `/auth/me` of A cannot replace
  B), `chuDuLieu.test.js`, `api.unauthorizedOnce.test.js` (late `/auth/me` 401). Each guard was
  removed once and the matching test failed.

## Round 6 (Codex re-review, 2026-12-10)

- **Unowned browser data was handed to the next account.** Data written before the owner key
  existed (or after a sign-out) had no owner, and `nhanChuDuLieu(B)` just recorded B. Now no
  recorded owner also drops it. One-time cost after deploy: signed-in users lose the local
  "sources being processed" hints, running-job pointers and palette history once.
- **The normal "sign out, sign back in as the same person" in another tab reloaded this tab at
  the sign-out and lost the typed input; a transient `/auth/me` error did the same.** Now a
  missing/refused token shows a cover ("signed out in another tab", button to sign in here)
  without unmounting; a later same-person token removes it. A network error shows a cover with
  "Thử lại". Only a verified different person reloads. `auth:unauthorized` is ignored while
  covered (the page is hidden; the identity is resolved by the storage event).
- Regression: `AuthContext.otherTab.test.jsx` (sign-out then same-person sign-in keeps the
  typing; sign-out then other person reloads; error then retry keeps the typing),
  `chuDuLieu.test.js` (no-owner data dropped). Each fix reverted once: matching tests failed.

## Round 7 (Codex re-review, 2026-12-10)

- **A stalled `/auth/me` left the page covered by a spinner with no way out.** The check now
  gives up after 10 s and shows the error cover ("Thử lại" and "Đăng nhập ở tab này").
- **A 401 while covered still cleared the token** (`authEvents` clears before the callback), and
  a late successful answer could then uncover a page with no token. `installUnauthorizedHandler`
  takes a `boQua` predicate (AuthContext passes "covered"), and the check re-runs when the token
  changed while it was waiting.
- Regression: `AuthContext.otherTab.test.jsx` (stalled check offers retry/sign-in and keeps the
  typing; 401 while covered keeps the token; stale success with a cleared token stays covered).
  Each fix reverted once: matching test failed.
