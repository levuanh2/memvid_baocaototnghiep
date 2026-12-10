// @vitest-environment jsdom
// Codex review of PR 281, round 3 (2026-12-10), and the side-agent note after it: when another
// tab changes the token, the page is covered while /auth/me is asked again. Another account:
// every private view remounts (its data and late answers go with it). The same account signing
// in again: the page stays, with what was being typed.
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
const q = (id) => host.querySelector(`[data-testid="${id}"]`);

// A page that keeps its own state and applies slow answers, like DocumentList/ReviewSchedule: a
// first load and a quiet refresh, each applied when it arrives; plus an input being typed in.
function Private() {
  const [rows, setRows] = useState("loading");
  const [draft, setDraft] = useState("");
  useEffect(() => { for (let i = 0; i < 2; i += 1) new Promise((r) => answers.push(r)).then(setRows); }, []);
  return (
    <div>
      <p data-testid="private">{rows}</p>
      <input data-testid="draft" value={draft} onChange={(e) => setDraft(e.target.value)} />
    </div>
  );
}

async function mount() {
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
  expect(q("private").textContent).toBe("A's documents");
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

it("another account: covered at once, then every private view remounts for B", async () => {
  await mount();
  await type("half-typed note");
  let answerB;
  me = () => new Promise((r) => { answerB = r; });
  await otherTabSets("token-b");
  expect(host.querySelector('[role="status"]')).not.toBeNull(); // A's page covered before /auth/me answers

  await act(async () => { answerB({ id: "b" }); });
  await flush();
  expect(host.querySelector('[role="status"]')).toBeNull();
  expect(answers).toHaveLength(4); // A: load + refresh (still in flight); B: the same
  await act(async () => { answers[2]("B's documents"); });
  await act(async () => { answers[1]("A late"); }); // A's refresh lands after the switch
  await flush();
  expect(q("private").textContent).toBe("B's documents");
  expect(q("draft").value).toBe(""); // A's typing is not carried into B's session
});

it("same account signing in again elsewhere: the page and the typing stay", async () => {
  await mount();
  await type("half-typed note");
  await otherTabSets("token-a2"); // a new token for the same person
  await flush();
  expect(host.querySelector('[role="status"]')).toBeNull();
  expect(answers).toHaveLength(2); // nothing remounted
  expect(q("private").textContent).toBe("A's documents");
  expect(q("draft").value).toBe("half-typed note");
});

it("another tab signing out sends this tab to the login redirect", async () => {
  await mount();
  await otherTabSets(null);
  await flush();
  expect(q("private")).toBeNull();
  expect(q("login")).not.toBeNull();
});
