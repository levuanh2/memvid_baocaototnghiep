# StudyShell pages jumped from one-line loading text to full content (fixed perf/studyshell-skeletons)

**Symptom:** 10 dynamic pages under `StudyShell` (`Dashboard`, `LearningProgress`, `ReviewSchedule`, `Notifications`, `QuizSetup`, `QuizTaking`, `QuizResult`, `Practice`, `ReviewGuide`, `StudyMapView`) omitted the `skeleton` prop and rendered the default single-line `<Spinner /> Đang tải…` placeholder (~104px height), then expanded to full multi-section height when data arrived (CLS/layout jump). Only `DocumentList` (`DocumentSkeleton`) supplied a shape-matched skeleton.

**Fix and prevention:**
- Extracted reusable token-based primitives (`SkeletonBar`, `SkeletonCircle`, `SkeletonCardList`, `SkeletonStatRow`) in `FE/src/components/study/StudySkeleton.jsx` reusing `DocumentSkeleton`'s `bg-surface-elevated` + `animate-pulse` pattern (`maxWidth: 100%` so narrow 320px/390px containers never overflow).
- Added shape-matched skeletons across all 10 loading `StudyShell` pages and refactored `DocumentSkeleton` onto `SkeletonCardList` (`Guide.jsx` is static and has no loading state).
- Updated `StudyShell.jsx` so any `skeleton` is wrapped in `<div role="status"><span className="sr-only">Đang tải…</span>{skeleton}</div>` inside `<main aria-busy="true">`, preserving assistive status announcements without fake metrics; added `.animate-pulse` explicitly to `@media (prefers-reduced-motion: reduce)` in `FE/src/index.css`.
- Regression: `FE/src/pages/study/StudyPages.skeleton.test.jsx` and `FE/src/components/study/StudyShell.v93Shell.test.jsx`.
