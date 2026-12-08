// V7 gap F1: client API cho tuy chon ca nhan (/api/me/preferences).
// Hop dong: docs/v7/TASKS-gap.md ("Hợp đồng API mới"). Khong sua v7Api.js.
import { apiFetch, _appError } from "./api";

export const DEFAULT_PREFERENCES = {
  major: null,
  goal: null,
  notify: {
    review_due: true,
    ingest: true,
    jobs: true,
  },
};

async function json(res) {
  if (!res.ok) throw await _appError(res);
  return res.json();
}

export function normalisePreferences(raw) {
  const b = raw && typeof raw === "object" ? raw : {};
  const n = b.notify && typeof b.notify === "object" ? b.notify : {};
  return {
    major: typeof b.major === "string" && b.major.length ? b.major : null,
    goal: typeof b.goal === "string" && b.goal.length ? b.goal : null,
    notify: {
      review_due: n.review_due !== false,
      ingest: n.ingest !== false,
      jobs: n.jobs !== false,
    },
  };
}

export const getPreferences = () =>
  apiFetch("/api/me/preferences").then(json).then(normalisePreferences);

export const updatePreferences = (patch) =>
  apiFetch("/api/me/preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch ?? {}),
  }).then(json).then(normalisePreferences);
