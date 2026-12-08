## V7 Cài đặt: stale GET overwrote a saved switch; tab switch lost the draft (fixed before merge, 2026-12-08)

Found by Codex cross-review of `feat/v7-redesign` (5-tab settings, `/app/profile?tab=`).

- **Stale GET.** The Thông báo tab drew its switches from `DEFAULT_PREFERENCES` while
  `GET /api/me/preferences` was still in flight (`loading && !prefs` was never true: the
  defaults object is truthy). A click sent a PUT; the older GET then landed and overwrote the
  saved value on screen.
  Root cause: the guard tested the placeholder object, not "has the server answered", and a
  write did not invalidate the pending read.
  Fix: wait on `prefsVersion` (bumped only by a real response), disable switches while
  loading, and bump the request id on every successful PUT so an older GET is dropped
  (`apply()` in `FE/src/pages/ProfilePage.jsx`).
- **Lost draft.** Each tab unmounts the others, so typed but unsaved Ngành/Mục tiêu vanished
  on a tab switch. Fix: the draft lives in a ref owned by `ProfilePage` (`draftRef`).

Regression: `FE/e2e-fixture/v7-gap-settings.spec.js` ("an unsaved goal survives switching
tabs", "notification switches wait for the saved preferences").

Same review also fixed: the mastery chart read only the newest 20 attempts before filtering
graded ones (now 200, the API cap), and "Lật thẻ" dropped keyboard focus (focus moves to the
back face; asserted in `v7-gap-review-progress.spec.js`).
