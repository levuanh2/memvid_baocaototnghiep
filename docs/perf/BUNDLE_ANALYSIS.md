# Bundle analysis (2026-12-08)

Build: `VITE_API_BASE=https://api.studymap.space npx vite build`, Vite 7, from `main`
(`66d15cdd`) and from this branch. Sizes are Vite's reported raw / gzip.

## Finding: the entry preloaded all of markdown on every page

`index.html` modulepreloaded `markdown-*.js` (157 kB, 47.7 kB gzip), so Landing and Login paid
for react-markdown, remark and micromark that only the workspace uses.

**Cause:** `manualChunks` (object form) listed `react`, `react-dom` and `react-router-dom` but
not `react/jsx-runtime`. Every component imports the JSX runtime, and so does react-markdown;
Rollup placed it in `markdown`, and the entry then imported `j` (`jsx`) from that chunk.
Adding `'react/jsx-runtime'` to the object form did not move it (same hashes). The function form
by `node_modules` path does.

| Initial JS (gzip) | main | this branch |
|---|---|---|
| entry `index-*.js` | 80.27 kB | 25.57 kB |
| `react-*.js` (vendor) | 18.04 kB | 72.66 kB |
| `markdown-*.js` | 47.66 kB (preloaded) | not loaded |
| **total on first paint** | **145.97 kB** | **98.23 kB** |

Chunk count is unchanged (47). `react-dom` now sits in the vendor chunk instead of the entry, so
an app-only release no longer invalidates it.

## Largest chunks after the change (gzip)

| chunk | gzip | loaded when |
|---|---|---|
| Workspace | 102.0 kB | `/app` route |
| react (vendor) | 72.7 kB | every page |
| mindmap (mind-elixir, snapdom) | 70.6 kB | mind map opened |
| markdown | 47.5 kB | workspace / reader / summary |
| StudyMapView | 38.1 kB | study map route |
| DocumentList | 24.9 kB | library route |
| entry index | 25.6 kB | every page |
| index CSS | 22.6 kB | every page |

Already in place before this work: 24 route components behind `React.lazy`, Landing and
NotFound eager (Landing is the `/` LCP route), mind map in its own lazy chunk.

## Lab A/B (same machine, same server)

`FE/perf/serve.mjs` served each `dist/` with gzip and `max-age=14400`, slow 4G + CPU x4,
390x844, 7 cold + 7 warm samples per route.

| route, cold | LCP p50 main → branch | LCP p75 | JS KB | requests |
|---|---|---|---|---|
| `/` | 1784 → 1520 ms | 1844 → 1540 | 143.4 → 96.7 | 20 → 17 |
| `/login` | 1792 → 1532 ms | 1820 → 1580 | 147.5 → 100.8 | 23 → 22 |

Warm lab numbers withdrawn: that run served `index.html` with `max-age=14400`, which production
does not (HTML revalidates), so they did not model a returning visit (Codex review, 2026-12-09).
`serve.mjs` now sends `max-age=0` for HTML. Cold numbers are unaffected (fresh context each sample).
Lab numbers on localhost (TTFB ~4 ms);
production adds ~180 ms TTFB and the real CDN. Production after-numbers come after deploy.

## Candidates not done here

- **Fonts, ~80 kB:** `latin-ext` faces load on every Vietnamese page because their
  `unicode-range` overlaps the `vietnamese` subset (ă đ ĩ ũ ơ ư). @fontsource's per-subset CSS
  files carry no `unicode-range`, so importing `latin-*.css` + `vietnamese-*.css` breaks glyph
  selection (caught by `e2e-fixture/font-loading.spec.js`). Doing it needs 16 hand-written
  `@font-face` rules with ranges. Fonts use `font-display: swap`, so this costs bandwidth, not LCP.
- **Workspace 102 kB gzip:** largest route chunk; split candidates need a logged-in profile first.
