// Bearer token storage for the auth MVP.
//
// Kept in localStorage["memvid-token"] so the session survives a reload. This is
// an intentional MVP tradeoff (XSS exposure); the upgrade path is an httpOnly
// cookie + same-origin proxy. All access is guarded so a blocked/unavailable
// localStorage (private mode, SSR) never throws.

export const TOKEN_KEY = "memvid-token";
const KEY = TOKEN_KEY;

export function getToken() {
  try {
    return localStorage.getItem(KEY) || null;
  } catch {
    return null;
  }
}

export function setToken(token) {
  try {
    if (token) localStorage.setItem(KEY, token);
  } catch {
    /* localStorage unavailable — ignore */
  }
  notify();
}

export function clearToken() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* localStorage unavailable — ignore */
  }
  notify();
}

// Token changes, for views that must drop what they show when the account changes (perf cache,
// 2026-12-10). Same tab: setToken/clearToken below notify. Other tabs: the "storage" event.
const listeners = new Set();
const notify = () => { for (const fn of [...listeners]) fn(); };

/** Calls `fn` whenever the token may have changed; returns an unsubscribe function. */
export function onTokenChange(fn) {
  listeners.add(fn);
  const fromOtherTab = (e) => { if (e.key === KEY || e.key === null) fn(); };
  if (typeof window !== "undefined") window.addEventListener("storage", fromOtherTab);
  return () => {
    listeners.delete(fn);
    if (typeof window !== "undefined") window.removeEventListener("storage", fromOtherTab);
  };
}
