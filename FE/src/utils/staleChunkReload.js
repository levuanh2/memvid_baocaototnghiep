// After a deploy, a tab still running the previous build asks for chunk URLs that no longer
// exist (404). Vite reports that as `vite:preloadError`. Reload once to pick up the new
// index.html. The timestamp guard stops a reload loop if the new build fails the same way:
// the second error inside the window is left to the ErrorBoundary.
const KEY = "studymap:stale-chunk-reload-at";
const WINDOW_MS = 30_000;

export function shouldReloadForStaleChunk(storage, now = Date.now()) {
  let last = 0;
  try { last = Number(storage.getItem(KEY)) || 0; } catch { return false; }
  if (now - last < WINDOW_MS) return false;
  try { storage.setItem(KEY, String(now)); } catch { return false; }
  return true;
}

export function installStaleChunkReload(win = window) {
  win.addEventListener("vite:preloadError", (event) => {
    if (shouldReloadForStaleChunk(win.sessionStorage)) {
      event.preventDefault();
      win.location.reload();
    }
  });
}
