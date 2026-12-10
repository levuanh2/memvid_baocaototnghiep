// @vitest-environment jsdom
// Codex review of PR 281, rounds 3-4 (2026-12-10), and the side-agent notes after them: in-memory
// stores (query cache, page state, study selection) belong to whoever signed in on this page.
// A different person appearing (another tab, or a login here) means a full page load, which
// drops them all at once. The same person signing in again keeps the page and what was typed.
import { act, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

let me;
vi.mock("../utils/api", async (orig) => ({
  ...(await orig()),
  getCurrentUser: vi.fn(() => me()),
  loginUser: vi.fn(async ({ email }) => ({ token: `token-${email}`, user: { id: email } })),
  logoutUser: vi.fn(async () => {}),
}));
const reload = vi.fn();
vi.mock("./taiLaiTrang", () => ({ taiLaiTrang: () => reload() }));

import { AuthProvider } from "./AuthContext";
import ProtectedRoute from "./ProtectedRoute";
import { useAuth } from "./useAuth";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host, root, auth;
beforeEach(() => { reload.mockClear(); vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {}))); });
afterEach(() => { act(() => root?.unmount()); host?.remove(); vi.unstubAllGlobals(); localStorage.clear(); });

const flush = () => act(async () => { for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0)); });
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const covered = () => host.querySelector('[role="status"]') !== null;

function Private() {
  const [draft, setDraft] = useState("");
  return <input data-testid="draft" value={draft} onChange={(e) => setDraft(e.target.value)} />;
}
function Probe() { auth = useAuth(); useEffect(() => {}); return null; }

async function mount(token = "token-a", user = { id: "a" }) {
  if (token) localStorage.setItem("memvid-token", token);
  me = () => Promise.resolve(user);
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(
    <MemoryRouter initialEntries={["/app"]}>
      <AuthProvider><Probe /><Routes>
        <Route path="/app" element={<ProtectedRoute><Private /></ProtectedRoute>} />
        <Route path="/login" element={<p data-testid="login">login</p>} />
      </Routes></AuthProvider>
    </MemoryRouter>,
  ));
  await flush();
}

async function otherTabSets(token) {
  await act(async () => {
    if (token) localStorage.setItem("memvid-token", token); else localStorage.removeItem("memvid-token");
    window.dispatchEvent(new StorageEvent("storage", { key: "memvid-token" }));
  });
}

async function type(text) {
  const input = q("draft");
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => { set.call(input, text); input.dispatchEvent(new Event("input", { bubbles: true })); });
}

it("another tab switching to B: covered at once, then a full page load", async () => {
  await mount();
  let answerB;
  me = () => new Promise((r) => { answerB = r; });
  await otherTabSets("token-b");
  expect(covered()).toBe(true); // A's page hidden before /auth/me answers
  expect(reload).not.toHaveBeenCalled();
  await act(async () => { answerB({ id: "b" }); });
  await flush();
  expect(reload).toHaveBeenCalledTimes(1);
  expect(covered()).toBe(true); // stays covered until the page unloads
});

it("same account signing in again elsewhere: the page and the typing stay", async () => {
  await mount();
  await type("half-typed note");
  await otherTabSets("token-a2"); // a new token for the same person
  await flush();
  expect(reload).not.toHaveBeenCalled();
  expect(covered()).toBe(false);
  expect(q("draft").value).toBe("half-typed note");
});

it("another tab signs out then back in as the same person: no reload, the typing stays (round 6)", async () => {
  await mount();
  await type("half-typed note");
  await otherTabSets(null);
  await flush();
  expect(reload).not.toHaveBeenCalled();
  expect(host.textContent).toContain("Bạn đã đăng xuất ở một tab khác");
  expect(q("draft").value).toBe("half-typed note"); // hidden, not unmounted
  await otherTabSets("token-a2");
  await flush();
  expect(reload).not.toHaveBeenCalled();
  expect(covered()).toBe(false);
  expect(q("draft").value).toBe("half-typed note");
});

it("another tab signs out then in as someone else: full page load", async () => {
  await mount();
  await otherTabSets(null);
  me = () => Promise.resolve({ id: "b" });
  await otherTabSets("token-b");
  await flush();
  expect(reload).toHaveBeenCalledTimes(1);
});

it("/auth/me cannot be reached: covered with a retry, no reload, typing kept (round 6)", async () => {
  await mount();
  await type("half-typed note");
  me = () => Promise.reject(new TypeError("Failed to fetch"));
  await otherTabSets("token-a2");
  await flush();
  expect(reload).not.toHaveBeenCalled();
  expect(host.textContent).toContain("Chưa kiểm tra được phiên đăng nhập");
  me = () => Promise.resolve({ id: "a" });
  const retry = [...host.querySelectorAll("button")].find((b) => b.textContent === "Thử lại");
  await act(async () => { retry.click(); });
  await flush();
  expect(covered()).toBe(false);
  expect(q("draft").value).toBe("half-typed note");
});

it("this tab: A signs out, B signs in -> full page load, B never drawn in the old page", async () => {
  await mount();
  await act(async () => { await auth.logout(); });
  await flush();
  let settled = false;
  await act(async () => { auth.login("b", "pw").then(() => { settled = true; }); });
  await flush();
  expect(reload).toHaveBeenCalledTimes(1);
  expect(localStorage.getItem("memvid-token")).toBe("token-b"); // restored by the reload
  expect(settled).toBe(false);
  expect(auth.user).toBeNull();
});

it("this tab: A signs out and signs in again -> no reload", async () => {
  await mount();
  await act(async () => { await auth.logout(); });
  await act(async () => { await auth.login("a", "pw"); });
  await flush();
  expect(reload).not.toHaveBeenCalled();
  expect(auth.user?.id).toBe("a");
});

it("first sign-in on a fresh page -> no reload", async () => {
  await mount(null, null);
  await act(async () => { await auth.login("a", "pw"); });
  expect(reload).not.toHaveBeenCalled();
  expect(auth.user?.id).toBe("a");
});

it("a slow first /auth/me for A cannot replace B, who signed in meanwhile (round 5)", async () => {
  let answerA;
  localStorage.setItem("memvid-token", "token-a");
  me = () => new Promise((r) => { answerA = r; });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(
    <MemoryRouter initialEntries={["/login"]}>
      <AuthProvider><Probe /></AuthProvider>
    </MemoryRouter>,
  ));
  await act(async () => { await auth.login("b", "pw"); });
  expect(auth.user?.id).toBe("b");
  await act(async () => { answerA({ id: "a" }); });
  await flush();
  expect(auth.user?.id).toBe("b");
  expect(localStorage.getItem("memvid-token")).toBe("token-b");
});

it("a stalled /auth/me does not trap the page: after the limit the cover offers retry and sign-in (round 7)", async () => {
  await mount();
  await type("half-typed note");
  vi.useFakeTimers();
  try {
    me = () => new Promise(() => {}); // never answers
    await otherTabSets("token-a2");
    expect(host.textContent).not.toContain("Thử lại");
    await act(async () => { vi.advanceTimersByTime(10000); });
    await act(async () => {});
  } finally { vi.useRealTimers(); }
  expect(host.textContent).toContain("Thử lại");
  expect(host.textContent).toContain("Đăng nhập ở tab này");
  expect(q("draft").value).toBe("half-typed note");
});

it("a 401 while covered keeps the token, and a stale success cannot uncover a cleared token (round 7)", async () => {
  await mount();
  await type("half-typed note");
  let answer;
  me = () => new Promise((r) => { answer = r; });
  await otherTabSets("token-a2");
  await act(async () => { window.dispatchEvent(new Event("auth:unauthorized")); });
  expect(localStorage.getItem("memvid-token")).toBe("token-a2"); // left alone while covered
  expect(q("draft").value).toBe("half-typed note");
  // the token disappears without an event reaching this tab, then the old check answers
  me = () => Promise.resolve(null);
  await act(async () => { localStorage.removeItem("memvid-token"); answer({ id: "a" }); });
  await flush();
  expect(covered()).toBe(true);
  expect(host.textContent).toContain("Bạn đã đăng xuất ở một tab khác");
});
