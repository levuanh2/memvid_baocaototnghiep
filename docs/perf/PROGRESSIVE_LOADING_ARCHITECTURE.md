# Progressive loading architecture (Phases C, D, F)

Base: `origin/main` 66d15cdd. Date 2026-12-09. What the app does today, read from the code, and
what is left.

## Already in place

- **Auth gate first.** `ProtectedRoute` waits for `/auth/me`; no private request or private data
  renders before the session is verified. Kept as is (brief, Phase C).
- **Route splitting.** 24 route components behind `React.lazy`; Landing and NotFound eager (Landing
  is the `/` LCP route). See `BUNDLE_ANALYSIS.md` (PR #273) for the entry chunk fix.
- **Dashboard renders by section.** `Dashboard.jsx` keeps three independent states (library,
  progress, rhythm), each loaded with `Promise.allSettled`; one failing request marks only its
  own section. The library section has its own loading and retry.
- **Library skeleton.** `DocumentList.jsx` passes `DocumentSkeleton` to `StudyShell`, so the list
  keeps its height while loading (no layout jump).
- **Workspace.** The frame (sidebar, header, chat composer) renders at once; the source list, the
  mind map engine and the reader load inside their own panels.

## Changed in this branch

- **Progress page: one parallel batch** instead of two sequential ones (see
  `API_WATERFALL_ANALYSIS.md`).
- **V7 API in-flight dedup**: the sidebar badge and the page no longer fetch the review queue twice.

## Open (next PRs)

| item | where | why it matters | note |
|---|---|---|---|
| Skeletons for `StudyShell` pages | 11 pages use the default one-line "Đang tải…": every `StudyShell` page except Library, including Dashboard while its library section loads (Progress, Review, Notifications, Quiz setup/taking/result, Practice, Guide, Review guide, StudyMap view) | the page is one line tall, then jumps to full height: a CLS source | `StudyShell` already takes a `skeleton` prop; each page needs a static block of its real layout. No shimmer; respect `prefers-reduced-motion`. No fake numbers. |
| Progress page by section | `LearningProgress.jsx` | the whole page waits for the slowest of four requests | split like Dashboard if measurement shows a slow endpoint; today all four are one batch |
| Cancel on unmount | pages using `studyApi` | requests for a page the user left keep running | `apiFetch` accepts `signal`; add per page with a test |
| Client cache across navigations | Library, Workspace | returning to a page refetches | needs a per-user key and invalidation on logout and after mutations (Phase J); not started |
| Logged-in production measurement | all signed-in routes | lab numbers only so far | waits for the two synthetic accounts (owner registers them) |

## Rules kept

No prefetch of AI endpoints; this branch stores nothing in localStorage or IndexedDB (the dedup map
lives in memory only and empties as requests settle); HITL untouched; no business logic changed.
