## Every page preloaded the markdown chunk (fixed 2026-12-08)

**Symptom:** `dist/index.html` had `<link rel="modulepreload" href="/assets/markdown-*.js">`, so
Landing and Login downloaded react-markdown and its parsers (47.7 kB gzip) they never use.

**Root cause:** `manualChunks` (object form) named `react`, `react-dom` and `react-router-dom` but
not `react/jsx-runtime`. Both app components and react-markdown import it; Rollup put it in
`markdown`, and the entry imported `jsx` from there. Adding `'react/jsx-runtime'` to the object
form changed nothing (identical hashes).

**Fix:** `manualChunks(id)` by `node_modules` package path. Initial JS 146 → 98 kB gzip.
**Regression check:** after any `manualChunks` or dependency change, read `dist/index.html`: it
must modulepreload only `react-*.js` next to the entry. **Prevention:** a vendor chunk must
own every module the entry needs, including the JSX runtime.

## A tab from the previous release crashed on its next lazy route (fixed 2026-12-08)

**Symptom (by construction, not reported):** after a deploy, an open tab still holds the old
`index.html`; its next lazy route asks for a chunk URL the new release removed, gets 404, and
the root ErrorBoundary replaces the app.

**Fix:** `FE/src/utils/staleChunkReload.js` reloads once on `vite:preloadError`, at most once per
30 s (sessionStorage), so a broken new build cannot loop. **Regression:**
`staleChunkReload.test.js`. **Limit:** unsaved text in the page is lost on that reload, as it
already was when the ErrorBoundary took over.
