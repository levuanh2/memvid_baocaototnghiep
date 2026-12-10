// @vitest-environment jsdom
// Perf (2026-12-10): while the session is restored, a framed page shows the empty app frame (no
// account data, no page content) and its data is already being fetched into memory.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { _resetPrefetch } from "../routePrefetch";
import ProtectedRoute from "./ProtectedRoute";

let auth;
vi.mock("./useAuth", () => ({ useAuth: () => auth }));
vi.mock("./useOptionalAuth", () => ({ useOptionalAuth: () => auth }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let host, root;
beforeEach(() => {
  _resetPrefetch();
  auth = { user: null, loading: true };
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
});
afterEach(() => { act(() => root?.unmount()); host?.remove(); vi.unstubAllGlobals(); localStorage.clear(); });

async function render(path) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(
    <MemoryRouter initialEntries={[path]}><ProtectedRoute><p>NỘI DUNG RIÊNG</p></ProtectedRoute></MemoryRouter>,
  ));
  await act(async () => { await import("../components/study/AppFrame"); for (let i = 0; i < 20; i += 1) await new Promise((r) => setTimeout(r, 5)); });
}
const asked = () => fetch.mock.calls.map(([u]) => new URL(String(u), "http://x").pathname);

it("restoring a framed page shows the empty frame and prefetches the page data", async () => {
  localStorage.setItem("memvid-token", "token-a");
  await render("/app/study/dashboard");
  expect(host.querySelector(".app-frame")).not.toBeNull();
  expect(host.querySelector('main[aria-busy="true"]')).not.toBeNull();
  expect(host.textContent).not.toContain("NỘI DUNG RIÊNG");
  expect(host.querySelector(".app-sidebar__account")).toBeNull(); // nothing about the account
  expect(asked()).toEqual(expect.arrayContaining(["/api/library", "/api/progress/overview", "/api/review/queue"]));
});

it("without a token nothing is prefetched", async () => {
  await render("/app/study/dashboard");
  expect(fetch).not.toHaveBeenCalled();
});

it("the workspace keeps its spinner and is not framed", async () => {
  localStorage.setItem("memvid-token", "token-a");
  await render("/app");
  expect(host.querySelector(".app-frame")).toBeNull();
});

it("once restored, the page itself renders", async () => {
  auth = { user: { id: "u1" }, loading: false };
  await render("/app/study/dashboard");
  expect(host.textContent).toContain("NỘI DUNG RIÊNG");
});
