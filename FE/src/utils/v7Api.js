// V7 features (owner, 2026-12-07): review schedule, weekly activity, notifications.
// Contract: studymap-qa-execution/v7-redesign/api-contract.md (Codex, branch feat/v7-redesign-api).
import { apiFetch, _appError } from "./api";
import { cachedEndpoint } from "./apiCache";

async function json(res) {
  if (!res.ok) throw await _appError(res);
  return res.json();
}

// Reads go through the per-account cache (apiCache.js): identical GETs that overlap share one
// request (the sidebar badge and the page both ask for the review queue), a call always asks the
// network, and `.peek` returns the last answer so a page can draw it before the network answers.
// A different token empties the cache, and every write (`apiFetch` with POST/PUT/PATCH/DELETE)
// marks it stale before and after, so no read joins or outlives an older one.
const load = (path) => apiFetch(path).then(json);
const read = (pathOf, select) => cachedEndpoint(pathOf, load, select);
const post = (path, headers = {}) =>
  apiFetch(path, { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: "{}" }).then(json);

/** Minutes east of UTC, the backend's `tz` (getTimezoneOffset is minutes WEST). */
export const tzMinutes = (d = new Date()) => -d.getTimezoneOffset();

const pad = (n) => String(n).padStart(2, "0");
/** Local calendar date as YYYY-MM-DD. */
export const localDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

// ── Review ─────────────────────────────────────────────
export const getReviewQueue = read(() => "/api/review/queue", (b) => b.items || []);

export const getReviewCalendar = read(
  (year, monthIndex) => `/api/review/calendar?month=${year}-${pad(monthIndex + 1)}&tz=${tzMinutes()}`,
  (b) => b.days || [],
);

export const markReviewed = (id, key) =>
  post(`/api/review/items/${encodeURIComponent(id)}/reviewed`, key ? { "Idempotency-Key": key } : {});

/** Move one item's next review to a local calendar day (YYYY-MM-DD). */
export const rescheduleReview = (id, dueDate) =>
  apiFetch(`/api/review/items/${encodeURIComponent(id)}/reschedule?tz=${tzMinutes()}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ due_date: dueDate }),
  }).then(json);

// ── Activity ───────────────────────────────────────────
/** Monday of the local week containing `d`. */
export function weekStart(d = new Date()) {
  const s = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  s.setDate(s.getDate() - ((s.getDay() + 6) % 7));
  return s;
}

export const getWeeklyActivity = read(
  (start = weekStart()) => `/api/progress/weekly?week_start=${localDate(start)}&tz=${tzMinutes()}`,
);

export const getRecentActivity = read((limit = 10) => `/api/activity/recent?limit=${limit}`, (b) => b.items || []);

// ── Notifications ──────────────────────────────────────
export const getNotifications = read(
  ({ unreadOnly = false } = {}) => `/api/notifications${unreadOnly ? "?unread_only=true" : ""}`,
  (b) => b.items || [],
);

export const getUnreadNotificationCount = read(
  () => "/api/notifications/unread-count",
  (b) => Number(b.count) || 0,
);

export const markNotificationRead = (id) => post(`/api/notifications/${encodeURIComponent(id)}/read`);

export const markAllNotificationsRead = () => post("/api/notifications/read-all");
