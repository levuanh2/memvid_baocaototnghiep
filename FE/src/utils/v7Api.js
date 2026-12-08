// V7 features (owner, 2026-12-07): review schedule, weekly activity, notifications.
// Contract: studymap-qa-execution/v7-redesign/api-contract.md (Codex, branch feat/v7-redesign-api).
import { apiFetch, _appError } from "./api";

async function json(res) {
  if (!res.ok) throw await _appError(res);
  return res.json();
}
const get = (path) => apiFetch(path).then(json);
const post = (path, headers = {}) =>
  apiFetch(path, { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: "{}" }).then(json);

/** Minutes east of UTC, the backend's `tz` (getTimezoneOffset is minutes WEST). */
export const tzMinutes = (d = new Date()) => -d.getTimezoneOffset();

const pad = (n) => String(n).padStart(2, "0");
/** Local calendar date as YYYY-MM-DD. */
export const localDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

// ── Review ─────────────────────────────────────────────
export const getReviewQueue = () => get("/api/review/queue").then((b) => b.items || []);

export const getReviewCalendar = (year, monthIndex) =>
  get(`/api/review/calendar?month=${year}-${pad(monthIndex + 1)}&tz=${tzMinutes()}`).then((b) => b.days || []);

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

export const getWeeklyActivity = (start = weekStart()) =>
  get(`/api/progress/weekly?week_start=${localDate(start)}&tz=${tzMinutes()}`);

export const getRecentActivity = (limit = 10) =>
  get(`/api/activity/recent?limit=${limit}`).then((b) => b.items || []);

// ── Notifications ──────────────────────────────────────
export const getNotifications = ({ unreadOnly = false } = {}) =>
  get(`/api/notifications${unreadOnly ? "?unread_only=true" : ""}`).then((b) => b.items || []);

export const getUnreadNotificationCount = () =>
  get("/api/notifications/unread-count").then((b) => Number(b.count) || 0);

export const markNotificationRead = (id) => post(`/api/notifications/${encodeURIComponent(id)}/read`);

export const markAllNotificationsRead = () => post("/api/notifications/read-all");
