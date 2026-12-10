// Base URL: support both env names. `VITE_API_URL` is what this file has always
// read; `VITE_API_BASE` is what the Docker build sets — accept either so the FE
// reaches the backend in every environment. DEV falls back to localhost:8080.
const API = import.meta.env.VITE_API_URL || import.meta.env.VITE_API_BASE;

export const apiUrl = (path) => {
  let base = String(API ?? "")
    .trim()
    .replace(/\/+$/, "")
    .replace(/\/api$/, "");
  if (!base && import.meta.env.DEV) {
    base = "http://localhost:8080";
  }
  const p = path.startsWith("/") ? path : `/${path}`;
  return base ? `${base}${p}` : p;
};

import { getToken, clearToken } from "../auth/tokenStore";
import { markAllStale } from "./apiCache";

// Auth endpoints own their own 401 semantics (login = bad creds, /auth/me = probe),
// so a 401 from these must NOT trigger the global sign-out flow — otherwise the
// restore probe would redirect-loop. Everything else is a protected app API.
const AUTH_PATH_RE = /^\/auth\//;

// Broadcast a global "you are signed out" signal exactly once per 401 so the
// AuthProvider can clear the token/state and ProtectedRoute can redirect to
// /login?next=<current>. Guarded for non-browser (SSR/test-without-window) envs.
function _notifyUnauthorized(path) {
  try {
    if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
      window.dispatchEvent(new CustomEvent("auth:unauthorized", { detail: { path } }));
    }
  } catch {
    /* dispatch unavailable — the caller still sees the 401 response */
  }
}

// apiFetch — attaches `Authorization: Bearer <token>` when a token exists and the
// caller hasn't already set one. Only the Authorization header is added; body,
// method and any caller headers (incl. multipart Content-Type for uploads) are
// left untouched, so existing query/upload/summary/mindmap calls are unchanged.
// On a 401 from a protected app API it fires `auth:unauthorized` (not for /auth/*).
export const apiFetch = async (path, options = {}) => {
  const token = getToken();
  const headers = { ...(options.headers || {}) };
  const hasAuth = Object.keys(headers).some((k) => k.toLowerCase() === "authorization");
  if (token && !hasAuth) headers["Authorization"] = `Bearer ${token}`;
  // A write outdates cached reads (see apiCache.js): before it, so no read joins an older one,
  // and after it, so a read that ran during the write is not taken as fresh.
  // Deletes and bulk document changes forget the cache outright (a removed item must not flash
  // back); other writes only mark it stale.
  const method = String(options.method || "GET").toUpperCase();
  const write = method !== "GET" && method !== "HEAD";
  const drop = method === "DELETE" || /\/api\/documents\/bulk\b/.test(String(path));
  if (write) markAllStale({ drop });
  let res;
  try {
    res = await fetch(apiUrl(path), { ...options, headers });
  } finally {
    if (write) markAllStale({ drop });
  }
  // Only a 401 for the token still in use signs out: the first one clears it, so the others of a
  // burst (prefetch with an expired token) stay quiet, and a late 401 of an earlier session never
  // signs out the account that replaced it.
  if (res.status === 401 && !AUTH_PATH_RE.test(String(path)) && getToken() === token) {
    _notifyUnauthorized(String(path));
  }
  return res;
};

export const resumeQuery = async (jobId, { action, answer } = {}) => {
  const body = { action };
  if (action === "edit") body.answer = String(answer || "").trim();
  const res = await apiFetch(`/query-resume/${encodeURIComponent(jobId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

// ── Error helpers — permission-safe, no existence oracle ────────────────────
// App API callers throw an Error with `.status` set (see `_appError`); these read
// that to decide UX without exposing raw backend detail to the user.
export const isUnauthorizedError = (e) => e?.status === 401;
export const isForbiddenError = (e) => e?.status === 403;
export const isNotFoundOrForbiddenError = (e) => e?.status === 403 || e?.status === 404;

export function getUserFriendlyApiError(e) {
  const s = e?.status;
  if (s === 401) return "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.";
  if (s === 403) return "Bạn không có quyền truy cập tài liệu này.";
  if (s === 404) return "Tài nguyên không tồn tại hoặc bạn không có quyền truy cập.";
  if (s === 0 || e?.name === "TypeError") return "Không kết nối được máy chủ.";
  return "Đã có lỗi xảy ra. Vui lòng thử lại.";
}

// Build an Error carrying the HTTP status/code for a failed app response, so the
// UI can branch on 401/403/404 without re-reading the body. The raw backend
// `error` string is kept on `.code` (console/debug), never shown verbatim as the
// primary message under permission failures.
export async function _appError(res) {
  const body = await res.json().catch(() => ({}));
  const err = new Error(body?.error || `HTTP ${res.status}`);
  err.status = res.status;
  err.code = body?.error || `http_${res.status}`;
  // The whole body, for machine fields next to the message (e.g. `ma`).
  err.body = body;
  return err;
}

// ── Auth API helpers (Bearer token) ────────────────────
async function _authJson(res) {
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(body?.error || `HTTP ${res.status}`);
    err.code = body?.error || `http_${res.status}`;
    err.status = res.status;
    throw err;
  }
  return body;
}

// One-time reset link made by the operator (V9.5). Token comes from the URL fragment.
export const resetPassword = async ({ token, password }) => {
  const res = await apiFetch(`/auth/password-reset`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token, password }),
  });
  return _authJson(res); // { ok: true }
};

export const registerUser = async ({ email, password, display_name }) => {
  const res = await apiFetch(`/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, display_name: display_name || undefined }),
  });
  return _authJson(res); // { token, user }
};

// `provider` TUỲ CHỌN. Không truyền = backend hiểu là "local" = đúng hành vi cũ,
// nên mọi lời gọi hiện có không phải sửa. Khoá `provider` chỉ được thêm vào thân
// yêu cầu khi thật sự có giá trị — gửi `provider: undefined` thì JSON.stringify bỏ
// đi, nhưng gửi `provider: ""` thì backend đọc ra chuỗi rỗng và phải đoán.
//
// Không có logic xác thực nào ở đây: FE chỉ chuyển tiếp lựa chọn, backend vẫn là
// nơi duy nhất quyết định provider nào hợp lệ và bật hay tắt.
export const loginUser = async ({ email, username, password, provider } = {}) => {
  // Local gửi `email`, provider ngoài gửi `username` — NKS định danh người dùng bằng
  // username, không phải email. Backend chấp nhận cả hai khoá, nhưng gửi đúng tên
  // trường của từng provider thì thân yêu cầu tự nói nó là loại đăng nhập nào.
  const dinhDanh = username ?? email;
  const laProviderNgoai = Boolean(provider) && provider !== "local";
  const body = laProviderNgoai
    ? { provider, username: dinhDanh, password }
    : { email: dinhDanh, password };
  const res = await apiFetch(`/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return _authJson(res); // { token, user }
};

export const logoutUser = async () => {
  try {
    await apiFetch(`/auth/logout`, { method: "POST" });
  } catch {
    // Best-effort — the client-side token is cleared regardless.
  }
};

export const getCurrentUser = async () => {
  const token = getToken();
  const res = await apiFetch(`/auth/me`);
  if (res.status === 401) {
    // Only the token that was refused: a late 401 for account A must not sign out B, who signed
    // in meanwhile (Codex review of PR 281, round 5).
    if (getToken() === token) clearToken();
    return null;
  }
  const body = await _authJson(res);
  return body.user; // { id, email, display_name }
};

// ── Mindmap: generate / poll / cancel ──────────────────
// `generateMindmap` posts the same body shape `/generate-mindmap` has always
// expected ({ sources, q, force }); kept as a helper so callers don't repeat
// the JSON/header boilerplate. Response is passed through as-is — the caller
// decides how to branch on `status` ("done" on cache-hit vs "started").
export const suggestMindmapTopics = async (sources, { query = "", locale = "vi" } = {}) => {
  const res = await apiFetch(`/mindmaps/suggest-topics`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_ids: sources, query, locale }),
  });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

export const getMindmapCapability = async () => {
  const res = await apiFetch(`/mindmaps/capability`);
  if (!res.ok) throw await _appError(res);
  return res.json();
};

export const generateMindmap = async (sources, options = {}) => {
  const { force = false, instruction = "", selectedTopicIds = [], selectedTopics = [], preset = "overview", detailLevel = "balanced", locale = "vi", idempotencyKey = "" } = options;
  const guided = ["instruction", "selectedTopicIds", "selectedTopics", "preset", "detailLevel", "locale", "idempotencyKey"]
    .some((key) => Object.prototype.hasOwnProperty.call(options, key));
  const body = { sources, source_ids: sources, q: "tóm tắt tài liệu", force: Boolean(force) };
  if (guided) Object.assign(body, { instruction, selected_topic_ids: selectedTopicIds, selected_topics: selectedTopics, preset, detail_level: detailLevel, locale, idempotency_key: idempotencyKey });
  const res = await apiFetch(`/generate-mindmap`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

// `cancelMindmap` — real (server-side) cancel: flips a cooperative-abort flag
// the worker checks between graph nodes. Best-effort: caller should still stop
// its own polling immediately rather than waiting on this request.
export const cancelMindmap = async (jobId) => {
  const res = await apiFetch(`/mindmap-cancel/${encodeURIComponent(jobId)}`, { method: "POST" });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

// `updateMindmap` — Task 8 explicit Save: PUT the edited record back to BE
// (validates, protects id/hash/created_at/sources, sets generator.edited +
// updated_at, returns the saved record). 404 for unknown id — including the
// transient "preview" id, which callers must never PUT (see MindElixirView's
// Save-button visibility guard).
export const updateMindmap = async (id, record) => {
  const res = await apiFetch(`/mindmaps/${encodeURIComponent(id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(record),
  });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

// PR C2 — merges ONLY the map's persisted canvas appearance (the LIVE_SAFE
// subset). Never sends/receives nodes/relations/title — see
// app/main.py's patch_mindmap_appearance route. Returns {appearance,
// updated_at}, never the full record.
export const patchMindmapAppearance = async (id, appearance) => {
  const res = await apiFetch(`/mindmaps/${encodeURIComponent(id)}/appearance`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ appearance }),
  });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

// ── Summary v2: generate / cancel (mirror mindmap; poll qua /summary-status) ──
// Caller branch theo `status` ("done" cache-hit — KHÔNG có job_id — vs "started").
export const generateSummary = async (sources, { lengthMode = "medium", mode = "standard", force = false } = {}) => {
  const res = await apiFetch(`/generate-summary`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sources, length_mode: lengthMode, mode, force: Boolean(force) }),
  });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

export const cancelSummary = async (jobId) => {
  const res = await apiFetch(`/summary-cancel/${encodeURIComponent(jobId)}`, { method: "POST" });
  if (!res.ok) throw await _appError(res);
  return res.json();
};

// ── Conversation Context Layer: clear context / delete history / restore ──
// All are flag-gated on the backend: a 404 means the feature is off — callers
// treat that as a no-op success (the FE-side reset still happens).
export const clearConversationContext = async (conversationId) => {
  const res = await apiFetch(`/conversations/${encodeURIComponent(conversationId)}/clear-context`, { method: "POST" });
  if (res.status === 404) return { ok: false, disabled: true };
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
};

export const deleteConversation = async (conversationId) => {
  const res = await apiFetch(`/conversations/${encodeURIComponent(conversationId)}`, { method: "DELETE" });
  if (res.status === 404) return { ok: false, disabled: true };
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
};

export const getConversationMessages = async (conversationId) => {
  const res = await apiFetch(`/conversations/${encodeURIComponent(conversationId)}/messages`);
  if (res.status === 404) return { messages: [], disabled: true };
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
};

// `fetchChunkText` — evidence lookup for the mindmap drawer. Returns the raw
// chunk text, or null when the chunk id has no text (BE 404s that case).
export const fetchChunkText = async (chunkId) => {
  const res = await apiFetch(`/chunk-text/${encodeURIComponent(chunkId)}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  return typeof data?.text === "string" ? data.text : null;
};

// ── Hồ sơ NKS: chứng từ ghi ngắn hạn + đọc/ghi ─────────────────────────────
//
// Access token của NKS KHÔNG bao giờ đi qua đây — nó nằm trong RAM của máy chủ, tối
// đa 10 phút. Thứ trình duyệt cầm là `grant_id`: chuỗi ngẫu nhiên không mang thông
// tin, vô dụng nếu không kèm token StudyMap của đúng chủ nhân.
//
// Chứng từ đi ở HEADER `X-Grant-Id`, không phải query string: query nằm trong log
// truy cập của proxy, header thì không.

const _GRANT_HEADER = "X-Grant-Id";

/** Đổi mật khẩu NKS lấy chứng từ. Trả `{ grant_id, expires_at }`. */
export const taoGrantNks = async ({ identifier, password }) => {
  const res = await apiFetch(`/auth/nks/grant`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ identifier, password }),
  });
  return _authJson(res);
};

/** Thu hồi chứng từ. Best-effort: hạn tuyệt đối phía máy chủ vẫn là hàng rào cuối. */
export const xoaGrantNks = async (grantId) => {
  try {
    await apiFetch(`/auth/nks/grant`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(grantId ? { grant_id: grantId } : {}),
    });
  } catch {
    /* không sao — chứng từ tự chết theo hạn */
  }
};

export const layHoSoNks = async (grantId) => {
  const res = await apiFetch(`/me/nks/profile`, { headers: { [_GRANT_HEADER]: grantId || "" } });
  const body = await _authJson(res);
  return body.profile;
};

/** Ghi các ô đã đổi. Máy chủ tự đọc lại NKS, nên thứ trả về là hồ sơ MỚI THẬT. */
export const capNhatHoSoNks = async (grantId, thayDoi) => {
  const res = await apiFetch(`/me/nks/profile`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", [_GRANT_HEADER]: grantId || "" },
    body: JSON.stringify(thayDoi || {}),
  });
  const body = await _authJson(res);
  return body.profile;
};

/**
 * Đổi ảnh đại diện. `blob` là ảnh ĐÃ thu nhỏ ở trình duyệt.
 *
 * Gửi multipart — không gửi base64: base64 phình 33% và bắt cả hai đầu giữ nguyên
 * chuỗi khổng lồ trong RAM. Việc dựng data-URI cho provider là của MÁY CHỦ, sau khi
 * nó đã tự giải mã và mã hoá lại ảnh.
 */
export const doiAnhDaiDienNks = async (grantId, blob) => {
  const form = new FormData();
  form.append("avatar", blob, "avatar.jpg");
  const res = await apiFetch(`/me/nks/avatar`, {
    method: "PUT",
    headers: { [_GRANT_HEADER]: grantId || "" },   // KHÔNG đặt Content-Type: boundary do trình duyệt sinh
    body: form,
  });
  const body = await _authJson(res);
  return body.profile;
};

/**
 * Đổi mật khẩu NKS. KHÔNG dùng chứng từ ghi — máy chủ tự đăng nhập bằng mật khẩu cũ.
 *
 * Thành công ⇒ `{ok: true, reauth_required: true}`: mọi token StudyMap của người này
 * đã bị vô hiệu ở máy chủ, nên caller PHẢI dọn phiên và đưa về màn hình đăng nhập.
 * Mật khẩu chỉ tồn tại trong tham số của lời gọi này rồi biến mất cùng nó.
 */
export const doiMatKhauNks = async ({ identifier, oldPassword, password, passwordConfirmation }) => {
  const res = await apiFetch(`/me/nks/password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      identifier,
      old_password: oldPassword,
      password,
      password_confirmation: passwordConfirmation,
    }),
  });
  return _authJson(res);
};
