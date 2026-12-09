# Accessible skeletons in StudyShell without losing layout stability or breaking ESLint

- Centralize the loading status announcement (`role="status"` + `<span className="sr-only">Đang tải…</span>` when `loading` is true) in the shared shell (`StudyShell.jsx`), and keep visual skeleton primitives `aria-hidden="true"` without placeholder copy or fake numbers so screen readers, loading-text checks, and no-fake-data tests stay green.
- Enforce `maxWidth: "100%"` on bar primitives and responsive `flex-1` / `flex-wrap` inside toolbar/navigation skeletons so shapes derived from desktop grids never push past 320px/390px viewports.
- Export only React components from shared `.jsx` modules (`StudySkeleton.jsx`) to satisfy Vite's `react-refresh/only-export-components` lint rule cleanly.
- Skeleton rows inside responsive CSS grids (`lp-concept`, `lp-attempt`) must carry the same grid-area child classes (`.lp-track`, `.lp-concept__action`, `.lp-attempt__*`) as loaded rows so mobile `@media` row-placement rules do not collapse `auto` tracks or shift action buttons; similarly, never reuse utility spacer classes like `.flex-1` that mobile rules hide (`display: none`).
