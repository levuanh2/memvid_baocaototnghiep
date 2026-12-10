// @vitest-environment jsdom
// Perf (2026-12-10): Tiến độ parts load on their own. A slow or failed part no longer holds back
// or hides the others (the page used to wait for one Promise.all of six requests).
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StudyContextProvider } from "../../study/StudyContextProvider";
import LearningProgress from "./LearningProgress";

vi.mock("../../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "u1", display_name: "Lan" } }) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const at = (i, pct) => ({ attempt_id: `a${i}`, quiz_title: `Bài ${i}`, status: "graded", percentage: pct,
  score: pct, max_score: 100, submitted_at: new Date(Date.UTC(2026, 11, i)).toISOString(), quiz_type: "diagnostic" });
const BODIES = {
  "/api/progress/overview": { document_count: 2, attempt_count: 2, average_percentage: 65 },
  "/api/progress/concepts": { concepts: [{ concept_name: "Cung cầu", status: "review_needed", mastery_score: 0.4,
    first_mastery_score: 0.3, attempt_count: 2, document_id: "d1" }] },
  "/api/progress/attempts": { attempts: [at(2, 80), at(1, 50)] },
  "/api/library": { documents: [{ document_id: "d1", display_name: "Kinh tế vi mô" }] },
  "/api/review/queue": { items: [] },
  "/api/progress/weekly": { days: [] },
};
let route, host, root;
const pathOf = (u) => new URL(String(u), "http://x").pathname;
beforeEach(() => {
  route = () => "ok";
  localStorage.setItem("memvid-token", "token-a");
  vi.stubGlobal("fetch", vi.fn((url) => {
    const mode = route(pathOf(url));
    if (mode === "hold") return new Promise(() => {});
    if (mode === "fail") return Promise.resolve(new Response("{}", { status: 500 }));
    return Promise.resolve(new Response(JSON.stringify(BODIES[pathOf(url)] ?? {}), { status: 200 }));
  }));
});
afterEach(() => { act(() => root?.unmount()); host?.remove(); vi.unstubAllGlobals(); localStorage.clear(); });

const flush = () => act(async () => { for (let i = 0; i < 12; i += 1) await new Promise((r) => setTimeout(r, 0)); });
async function mount() {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(<MemoryRouter><StudyContextProvider><LearningProgress /></StudyContextProvider></MemoryRouter>));
  await flush();
}
const calls = (p) => fetch.mock.calls.filter(([u]) => pathOf(u) === p).length;

it("slow titles, weekly and queue requests do not hold back the learner's results", async () => {
  route = (p) => (["/api/library", "/api/progress/weekly", "/api/review/queue"].includes(p) ? "hold" : "ok");
  await mount();
  expect(host.textContent).toContain("Cung cầu");
  expect(host.textContent).toContain("Điểm qua các bài đã chấm");
  expect(host.textContent).toContain("Bài 2");
});

it("a failed concepts request keeps the chart and attempts; retry asks only for concepts", async () => {
  route = (p) => (p === "/api/progress/concepts" ? "fail" : "ok");
  await mount();
  expect(host.textContent).toContain("Chưa tải được mức nắm khái niệm.");
  expect(host.textContent).toContain("Điểm qua các bài đã chấm");
  expect(host.textContent).not.toContain("Chưa có bài nào được chấm"); // no false empty state
  const before = { kn: calls("/api/progress/concepts"), at: calls("/api/progress/attempts") };
  route = () => "ok";
  const retry = [...host.querySelectorAll("button")].find((b) => b.textContent.trim() === "Thử lại");
  await act(async () => retry.click());
  await flush();
  expect(calls("/api/progress/concepts")).toBe(before.kn + 1);
  expect(calls("/api/progress/attempts")).toBe(before.at);
  expect(host.textContent).toContain("Cung cầu");
});

it("a failed chart request keeps the stats and concepts", async () => {
  route = (p) => (p === "/api/progress/attempts" ? "fail" : "ok");
  await mount();
  expect(host.textContent).toContain("Chưa tải được điểm các bài đã làm.");
  expect(host.textContent).toContain("Cung cầu");
  expect(host.textContent).toContain("65");
});
