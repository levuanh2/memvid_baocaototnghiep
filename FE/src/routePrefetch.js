import { getToken } from "./auth/tokenStore";

// Route prefetch (perf, 2026-12-10).
//
// A full load of a signed-in page used to run three waits in a row: restore the session
// (/auth/me), then download the page chunk (React renders the lazy page only after the gate),
// then ask for the page's data. `prefetchRoute` starts the chunk and the data while the session
// is being restored. The data only fills the per-account memory cache (utils/apiCache.js): nothing
// is drawn until the gate lets the page render, and if the token is refused the cache is emptied.
//
// Hovering or focusing a menu link preloads the chunk only (`{ data: false }`), so intent costs
// no API load. Each route is prefetched at most once per page load; the browser and Vite dedupe
// the chunk import itself.
const CHUNKS = {
  "/app/study/dashboard": () => import("./pages/study/Dashboard"),
  "/app/study": () => import("./pages/study/DocumentList"),
  "/app/study/progress": () => import("./pages/study/LearningProgress"),
  "/app/study/review": () => import("./pages/study/ReviewSchedule"),
  "/app/study/quiz/new": () => import("./pages/study/QuizSetup"),
  "/app/notifications": () => import("./pages/study/Notifications"),
  "/app/profile": () => import("./pages/ProfilePage"),
  "/app/guide": () => import("./pages/study/Guide"),
};

// Same reads, same arguments as the pages, so the page joins the request instead of repeating it.
const DATA = {
  "/app/study/dashboard": (s, v) => [
    s.getLibrary({ kemBoSuuTap: true }), s.getProgressOverview(), s.getProgressConcepts({ weakOnly: true }),
    s.getProgressAttempts({ limit: 5 }), v.getReviewQueue(), v.getWeeklyActivity(), v.getRecentActivity(5),
  ],
  "/app/study": (s) => [s.getLibrary({ kemBoSuuTap: true })],
  "/app/study/progress": (s, v) => [
    s.getProgressOverview(), s.getProgressConcepts(), s.getProgressAttempts({ limit: 200 }), s.getLibrary(),
    v.getWeeklyActivity(), v.getReviewQueue(),
  ],
};

const done = new Set();

export function prefetchRoute(path, { data = true } = {}) {
  const key = `${path}|${data}`;
  if (done.has(key)) return;
  done.add(key);
  CHUNKS[path]?.().catch(() => done.delete(key));
  const reads = data && DATA[path];
  if (!reads) return;
  Promise.all([import("./utils/studyApi"), import("./utils/v7Api")])
    .then(([s, v]) => {
      // The session may have ended while the modules loaded (a 401 elsewhere clears the token).
      // An expired token still present here costs a few 401s: the sign-out handler is idempotent
      // (authEvents.js) and the gate redirects once /auth/me fails.
      if (!getToken()) { done.delete(key); return; }
      reads(s, v).forEach((p) => p.catch(() => {})); // the page shows any error itself
    })
    .catch(() => done.delete(key));
}

/** Tests only. */
export function _resetPrefetch() { done.clear(); }
