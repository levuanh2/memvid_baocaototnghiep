// @vitest-environment jsdom
// Codex review of PR 281, round 3 (2026-12-10): when another tab switches the account, every
// private view unmounts (its data and its late answers go with it) and mounts again for the new
// account. Covers views with their own state (Library, review schedule, sidebar badge).
import { act, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

let me;
vi.mock("../utils/api", async (orig) => ({ ...(await orig()), getCurrentUser: vi.fn(() => me()) }));

import { AuthProvider } from "./AuthContext";
import ProtectedRoute from "./ProtectedRoute";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host, root, answers;
beforeEach(() => { answers = []; vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {}))); });
afterEach(() => { act(() => root?.unmount()); host?.remove(); vi.unstubAllGlobals(); localStorage.clear(); });

const flush = () => act(async () => { for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0)); });

// A page that keeps its own state and applies slow answers, like DocumentList/ReviewSchedule: a
// first load and a quiet refresh, each applied when it arrives.
function Private() {
  const [rows, setRows] = useState("loading");
  useEffect(() => { for (let i = 0; i < 2; i += 1) new Promise((r) => answers.push(r)).then(setRows); }, []);
  return <p data-testid="private">{rows}</p>;
}

it("another tab switching A -> B unmounts A's view and mounts it again for B", async () => {
  localStorage.setItem("memvid-token", "token-a");
  me = () => Promise.resolve({ id: "a" });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(
    <MemoryRouter initialEntries={["/app"]}>
      <AuthProvider><Routes>
        <Route path="/app" element={<ProtectedRoute><Private /></ProtectedRoute>} />
        <Route path="/login" element={<p data-testid="login">login</p>} />
      </Routes></AuthProvider>
    </MemoryRouter>,
  ));
  await flush();
  await act(async () => { answers[0]("A's documents"); });
  await flush();
  expect(host.textContent).toContain("A's documents");

  let slowB;
  me = () => new Promise((r) => { slowB = r; });
  await act(async () => {
    localStorage.setItem("memvid-token", "token-b");
    window.dispatchEvent(new StorageEvent("storage", { key: "memvid-token" }));
  });
  expect(host.textContent).not.toContain("A's documents"); // gone at once, before /auth/me answers
  expect(host.querySelector('[data-testid="private"]')).toBeNull();

  await act(async () => { slowB({ id: "b" }); });
  await flush();
  expect(host.querySelector('[data-testid="private"]')).not.toBeNull();
  expect(answers).toHaveLength(4); // A: first load + refresh (still in flight), B: the same
  await act(async () => { answers[2]("B's documents"); });
  await act(async () => { answers[1]("A late"); }); // A's refresh lands after the switch
  await flush();
  expect(host.textContent).toContain("B's documents");
  expect(host.textContent).not.toContain("A late");
});

it("another tab signing out sends this tab to the login redirect", async () => {
  localStorage.setItem("memvid-token", "token-a");
  me = () => Promise.resolve({ id: "a" });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(
    <MemoryRouter initialEntries={["/app"]}>
      <AuthProvider><Routes>
        <Route path="/app" element={<ProtectedRoute><Private /></ProtectedRoute>} />
        <Route path="/login" element={<p data-testid="login">login</p>} />
      </Routes></AuthProvider>
    </MemoryRouter>,
  ));
  await flush();
  await act(async () => {
    localStorage.removeItem("memvid-token");
    window.dispatchEvent(new StorageEvent("storage", { key: "memvid-token" }));
  });
  await flush();
  expect(host.querySelector('[data-testid="private"]')).toBeNull();
  expect(host.querySelector('[data-testid="login"]')).not.toBeNull();
});
