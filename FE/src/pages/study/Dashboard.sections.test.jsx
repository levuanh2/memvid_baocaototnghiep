// @vitest-environment jsdom
// Perf (2026-12-10): Dashboard blocks load on their own, and a return visit draws the last answer
// before the network. Real API modules + a stubbed fetch, so the cache path is the real one.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StudyContextProvider } from "../../study/StudyContextProvider";
import Dashboard from "./Dashboard";

vi.mock("../../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "u1", display_name: "Lan" } }) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const DOC = { document_id: "d1", source_stem: "a", title: "Kinh tế vi mô.pdf", display_name: "Kinh tế vi mô",
  status: "completed", ingest_status: "index_ready", last_opened_at: new Date().toISOString(), last_workspace: "summary",
  ai: { index: "ready", summary: { state: "ready" }, mindmap: { state: "ready" } } };
const BODIES = {
  "/api/library": { documents: [DOC], collections: [] },
  "/api/progress/overview": { document_count: 1, attempt_count: 3, average_percentage: 70 },
  "/api/progress/concepts": { concepts: [] },
  "/api/progress/attempts": { attempts: [] },
  "/api/review/queue": { items: [] },
  "/api/progress/weekly": { days: [] },
  "/api/activity/recent": { items: [{ kind: "quiz", title: "Nộp bài chương 2", at: new Date().toISOString() }] },
};
const bodyFor = (url) => BODIES[new URL(url, "http://x").pathname];

// route(path) decides per request: "ok" answers now, "hold" never answers, "fail" answers 500.
let route;
let host, root;
beforeEach(() => {
  route = () => "ok";
  localStorage.setItem("memvid-token", "token-a");
  vi.stubGlobal("fetch", vi.fn((url) => {
    const mode = route(new URL(String(url), "http://x").pathname);
    if (mode === "hold") return new Promise(() => {});
    if (mode === "fail") return Promise.resolve(new Response("{}", { status: 500 }));
    return Promise.resolve(new Response(JSON.stringify(bodyFor(String(url)) ?? {}), { status: 200 }));
  }));
});
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  vi.unstubAllGlobals();
  localStorage.clear();
});

const flush = () => act(async () => { for (let i = 0; i < 12; i += 1) await new Promise((r) => setTimeout(r, 0)); });
async function mount() {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(<MemoryRouter><StudyContextProvider><Dashboard /></StudyContextProvider></MemoryRouter>));
}
const calls = (path) => fetch.mock.calls.filter(([u]) => new URL(String(u), "http://x").pathname === path).length;

it("a slow library does not hold back the rhythm and practice blocks", async () => {
  route = (p) => (p === "/api/library" ? "hold" : "ok");
  await mount();
  await flush();
  expect(host.querySelector('[role="status"] .dash-top')).not.toBeNull(); // library still pending
  expect(host.textContent).toContain("Nộp bài chương 2"); // recent activity already drawn
  expect(host.textContent).toContain("Bài đã làm"); // practice results already drawn
  expect(host.textContent).not.toContain("Chưa có tài liệu nào"); // no false empty state
});

it("a failed library shows its own error; retry asks only for the library", async () => {
  route = (p) => (p === "/api/library" ? "fail" : "ok");
  await mount();
  await flush();
  const alert = [...host.querySelectorAll('[role="alert"]')].find((a) => /thư viện|lỗi|tải/i.test(a.textContent));
  expect(alert).toBeDefined();
  expect(host.textContent).toContain("Nộp bài chương 2");
  const before = { lib: calls("/api/library"), ov: calls("/api/progress/overview") };
  route = () => "ok";
  const retry = [...host.querySelectorAll("button")].find((b) => b.textContent.trim() === "Thử lại");
  await act(async () => retry.click());
  await flush();
  expect(calls("/api/library")).toBe(before.lib + 1);
  expect(calls("/api/progress/overview")).toBe(before.ov);
  expect(host.textContent).toContain("Kinh tế vi mô");
});

it("coming back draws the last answer at once, before the network answers", async () => {
  await mount();
  await flush();
  expect(host.textContent).toContain("Kinh tế vi mô");
  act(() => root.unmount());
  host.remove();

  route = () => "hold"; // the network will not answer this time
  await mount();
  expect(host.textContent).toContain("Kinh tế vi mô");
  expect(host.textContent).toContain("Nộp bài chương 2");
  expect(host.querySelector('[role="status"] .dash-top')).toBeNull();
});
