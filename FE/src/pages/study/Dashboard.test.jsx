// @vitest-environment jsdom
// V9.3 P3b (owner brief; docs/StudyMap-V9.3/01, 05, 12): the dashboard says what to do next
// from real data only. Library + /api/progress/{overview,concepts,attempts}; no reading time,
// no mastery percentage, no weekly chart; zero, missing and loading are different states;
// every link goes to a real route.
import { act, useLayoutEffect } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StudyContextProvider } from "../../study/StudyContextProvider";
import {
  getLibrary, getProgressAttempts, getProgressConcepts, getProgressOverview,
} from "../../utils/studyApi";
import { getRecentActivity, getReviewQueue, getWeeklyActivity } from "../../utils/v7Api";
import Dashboard from "./Dashboard";

let currentUser = { id: "u1", display_name: "Lan" };
vi.mock("../../utils/v7Api", async (original) => ({
  ...(await original()),
  getReviewQueue: vi.fn(), getWeeklyActivity: vi.fn(), getRecentActivity: vi.fn(),
}));
vi.mock("../../auth/useAuth", () => ({ useAuth: () => ({ user: currentUser }) }));
vi.mock("../../utils/studyApi", async (original) => ({
  ...(await original()),
  getLibrary: vi.fn(), getProgressOverview: vi.fn(), getProgressConcepts: vi.fn(),
  getProgressAttempts: vi.fn(), markOpened: vi.fn(() => Promise.resolve()),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root, host;

const hoursAgo = (h) => new Date(Date.now() - h * 3600 * 1000).toISOString();
const READY = { index: "ready", summary: { state: "ready" }, mindmap: { state: "ready" },
  studymap: { state: "not_generated" }, quiz: { ready: true, count: 2 }, review: { ready: false } };
const RESUME = { document_id: "d1", source_stem: "a", title: "Kinh tế vi mô.pdf", display_name: "Kinh tế vi mô",
  status: "completed", ingest_status: "index_ready", last_opened_at: hoursAgo(2), last_workspace: "quiz", ai: READY };
const OTHER = { ...RESUME, document_id: "d2", source_stem: "b", display_name: "Hệ điều hành", last_opened_at: hoursAgo(30) };
const OVERVIEW = { document_count: 2, quiz_count: 2, attempt_count: 3, average_percentage: 72.5,
  mastered_concept_count: 2, weak_concept_count: 1, completion_rate: 0.67 };
const WEAK = [{ concept_name: "Độ co giãn của cầu", status: "review_needed", mastery_score: 0.41, attempt_count: 2 }];
const ATTEMPTS = [
  { attempt_id: "a1", quiz_id: "q1", quiz_title: "Quiz chương 3", status: "graded", score: 3, max_score: 4, percentage: 75, submitted_at: hoursAgo(5), quiz_type: "diagnostic" },
  { attempt_id: "a2", quiz_id: "q2", quiz_title: "Quiz đang làm", status: "in_progress", submitted_at: null, quiz_type: "diagnostic" },
];

const WEEK = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]
  .map((date, i) => ({ date, minutes: 0, events: i }));

const flush = async () => act(async () => { for (let i = 0; i < 8; i += 1) await Promise.resolve(); });

async function render() {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(<MemoryRouter><StudyContextProvider><Dashboard /></StudyContextProvider></MemoryRouter>));
  await flush();
}
const text = () => host.textContent;
const section = (name) => [...host.querySelectorAll("section")].find((s) => s.getAttribute("aria-label") === name
  || s.querySelector("h2, h3")?.textContent === name);
const button = (name) => [...host.querySelectorAll("button")].find((b) => b.textContent.trim() === name);

beforeEach(() => {
  vi.clearAllMocks();
  currentUser = { id: "u1", display_name: "Lan" };
  getLibrary.mockResolvedValue({ documents: [RESUME, OTHER], collections: [] });
  getProgressOverview.mockResolvedValue(OVERVIEW);
  getProgressConcepts.mockResolvedValue(WEAK);
  getProgressAttempts.mockResolvedValue(ATTEMPTS);
  getReviewQueue.mockResolvedValue([{ id: "r1", topic: "Độ co giãn", est_minutes: 5 }]);
  getWeeklyActivity.mockResolvedValue({ days: WEEK, basis: "x" });
  getRecentActivity.mockResolvedValue([{ kind: "attempt_submitted", title: "Hoàn thành bài kiểm tra", subtitle: "Kinh tế vi mô", at: hoursAgo(1), link: "/app/study/result/a1" }]);
  window.matchMedia = vi.fn(() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("Dashboard V9.3", () => {
  // V7 (owner, 2026-12-07): reference layout. The greeting is the title, the top bar names
  // the page, the hero resumes the last document; "Tải tài liệu lên" and the resume button are
  // the two filled actions the reference shows.
  it("greets the learner and puts the resume document first", async () => {
    await render();
    expect(host.querySelector("h1").textContent).toBe("Chào Lan, hôm nay học gì?");
    expect(host.querySelector(".app-topbar__crumb-current").textContent).toBe("Tổng quan");
    expect(host.querySelector(".dash-hero__title").textContent).toBe("Kinh tế vi mô");
    expect([...host.querySelectorAll("main .btn-seal")].map((b) => b.textContent.trim()))
      .toEqual(["Tải tài liệu lên", "Tiếp tục phiên học"]);
  });

  it("shows today's review queue, recent activity and the week from the V7 APIs", async () => {
    await render();
    expect(section("Nhịp học hôm nay").textContent).toContain("Ôn 1 mục kiến thức");
    expect(section("Nhịp học hôm nay").textContent).toContain("Độ co giãn, khoảng 5 phút");
    expect(section("Hoạt động gần đây").textContent).toContain("Hoàn thành bài kiểm tra");
    // No minutes measured this week, so the chart counts activity and says so.
    expect(section("Hoạt động trong tuần").querySelectorAll(".dash-week > li")).toHaveLength(7);
  });

  it("says when a V7 block cannot load instead of showing numbers", async () => {
    getWeeklyActivity.mockRejectedValue(new Error("500"));
    getRecentActivity.mockRejectedValue(new Error("500"));
    getReviewQueue.mockRejectedValue(new Error("500"));
    await render();
    expect(text()).toContain("Chưa tải được số liệu tuần này.");
    expect(text()).toContain("Chưa tải được hoạt động gần đây.");
    expect(text()).toContain("Chưa tải được hàng đợi ôn tập");
  });

  it("shows practice indicators with what each one counts", async () => {
    await render();
    const s = section("Kết quả luyện tập");
    expect(s.textContent).toContain("3");
    expect(s.textContent).toContain("72.5% điểm");
    expect(s.textContent).toMatch(/đã chấm xong/);
    expect(s.textContent).toMatch(/2.*đã nắm/);
    expect(s.textContent).toMatch(/1.*cần củng cố/);
  });

  it("invents no reading time and no mastery percentage", async () => {
    await render();
    expect(text()).not.toMatch(/giờ đọc|thời lượng/i);
    expect(section("Cần củng cố").textContent).not.toMatch(/%/);
    expect(section("Cần củng cố").textContent).toContain("Cần ôn lại");
  });

  it("names the recent attempts as the latest few, linking each to its real page", async () => {
    await render();
    const s = section("Bài làm gần nhất");
    const hrefs = [...s.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(["/app/study/result/a1", "/app/study/quiz/q2"]);
  });

  it("tells zero apart from missing data", async () => {
    getProgressOverview.mockResolvedValue({ ...OVERVIEW, attempt_count: 0, average_percentage: null,
      mastered_concept_count: 0, weak_concept_count: 0 });
    getProgressConcepts.mockResolvedValue([]);
    getProgressAttempts.mockResolvedValue([]);
    await render();
    expect(section("Kết quả luyện tập").textContent).toMatch(/Chưa làm bài nào/);
    expect(section("Bài làm gần nhất")).toBeUndefined();
  });

  it("says when a graded average does not exist yet", async () => {
    getProgressOverview.mockResolvedValue({ ...OVERVIEW, average_percentage: null });
    await render();
    expect(section("Kết quả luyện tập").textContent).toMatch(/Chưa có bài chấm xong/);
  });

  it("keeps the library part when the progress data fails, and retries only that part", async () => {
    getProgressOverview.mockRejectedValueOnce(new Error("500"));
    await render();
    expect(host.querySelector(".dash-hero")).not.toBeNull();
    const s = section("Kết quả luyện tập");
    expect(s.textContent).toMatch(/Chưa tải được/);
    expect(getLibrary).toHaveBeenCalledTimes(1);
    await act(async () => { [...s.querySelectorAll("button")].find((b) => b.textContent === "Thử lại").click(); });
    await flush();
    expect(getLibrary).toHaveBeenCalledTimes(1);
    expect(section("Kết quả luyện tập").textContent).toContain("72.5% điểm");
  });

  it("ignores a late response that belongs to the previous account", async () => {
    let lateOverview;
    getProgressOverview.mockImplementationOnce(() => new Promise((r) => { lateOverview = r; }));
    await render();
    currentUser = { id: "u2", display_name: "Minh" };
    getProgressOverview.mockResolvedValueOnce({ ...OVERVIEW, attempt_count: 9 });
    await act(async () => root.render(<MemoryRouter><StudyContextProvider><Dashboard /></StudyContextProvider></MemoryRouter>));
    await flush();
    await act(async () => { lateOverview({ ...OVERVIEW, attempt_count: 1 }); });
    await flush();
    const so = [...section("Kết quả luyện tập").querySelectorAll("dd")].map((d) => d.textContent);
    expect(so).toContain("9");
    expect(so).not.toContain("1");
  });

  it("sends an empty library to the Library to upload, with no resume block", async () => {
    getLibrary.mockResolvedValue({ documents: [], collections: [] });
    await render();
    expect(host.querySelector(".dash-hero")).toBeNull();
    const link = [...host.querySelectorAll("a")].find((a) => /Tải tài liệu lên/.test(a.textContent));
    expect(link.getAttribute("href")).toBe("/app/study");
  });

  it("shows the page error with a retry when the library cannot load", async () => {
    getLibrary.mockRejectedValueOnce(new Error("500"));
    await render();
    expect(host.querySelector(".dash-hero")).toBeNull();
    await act(async () => { button("Thử lại").click(); });
    await flush();
    expect(host.querySelector(".dash-hero")).not.toBeNull();
  });

  it("links only to real routes", async () => {
    await render();
    const real = [/^\/app\/study\/review$/, /^\/app\/notifications$/, /^\/app\/profile$/, /^\/app\/guide$/, /^\/app$/,/^\/app\/study$/, /^\/app\/study\/dashboard$/, /^\/app\/study\/progress$/, /^\/app\/study\/quiz\/new$/, /^\/app\/study\/practice\/[\w-]+$/,
      /^\/app\/study\/quiz\/[\w-]+$/, /^\/app\/study\/result\/[\w-]+$/];
    for (const a of host.querySelectorAll("a[href]:not([href^='#'])")) {
      expect(real.some((r) => r.test(a.getAttribute("href"))), a.getAttribute("href")).toBe(true);
    }
  });

  // Screenshot review: the resume block repeated the quiz average shown in "Kết quả luyện tập".
  it("shows the quiz average once", async () => {
    await render();
    expect(text().split("72.5%").length - 1).toBe(1);
  });

  // Screenshot review: missing concept counts rendered as "0 đã nắm, 0 cần củng cố".
  it("leaves out the concept line when the API does not report concepts", async () => {
    const { mastered_concept_count: _m, weak_concept_count: _w, ...withoutConcepts } = OVERVIEW;
    getProgressOverview.mockResolvedValue(withoutConcepts);
    await render();
    expect(section("Kết quả luyện tập").textContent).not.toMatch(/đã nắm/);
  });

  // Codex P1 (#203): attempt rows reimplemented routing; practice and submitted attempts went
  // to the wrong workflow and a cancelled one got a made-up link. Rows follow V6 baiLam().
  it("routes each attempt the way the progress page does", async () => {
    getProgressAttempts.mockResolvedValue([
      { attempt_id: "p1", quiz_id: "qp1", quiz_title: "Luyện tập đã chấm", status: "graded", quiz_type: "practice", score: 1, max_score: 2, percentage: 50 },
      { attempt_id: "p2", quiz_id: "qp2", quiz_title: "Luyện tập dở", status: "in_progress", quiz_type: "practice" },
      { attempt_id: "s1", quiz_id: "qs1", quiz_title: "Chẩn đoán đã nộp", status: "submitted", quiz_type: "diagnostic" },
      { attempt_id: "i1", quiz_id: "qi1", quiz_title: "Chẩn đoán dở", status: "in_progress", quiz_type: "diagnostic" },
      { attempt_id: "c1", quiz_id: "qc1", quiz_title: "Bài đã huỷ", status: "cancelled", quiz_type: "diagnostic" },
    ]);
    await render();
    const s = section("Bài làm gần nhất");
    const row = (title) => [...s.querySelectorAll("li")].find((li) => li.textContent.includes(title));
    const href = (title) => row(title).querySelector("a")?.getAttribute("href") ?? null;
    expect(href("Luyện tập đã chấm")).toBe("/app/study/practice/qp1");
    expect(href("Luyện tập dở")).toBe("/app/study/practice/qp2");
    expect(href("Chẩn đoán đã nộp")).toBe("/app/study/result/s1");
    expect(row("Chẩn đoán đã nộp").textContent).toContain("Đang chấm");
    expect(href("Chẩn đoán dở")).toBe("/app/study/quiz/qi1");
    expect(row("Chẩn đoán dở").textContent).toContain("Đang làm dở");
    expect(href("Bài đã huỷ")).toBeNull();
  });

  // Codex P1 (#203): a failed attempts request looked exactly like "no attempts".
  it("says when only the attempts list failed, and offers a retry", async () => {
    getProgressAttempts.mockRejectedValueOnce(new Error("500"));
    await render();
    const s = section("Bài làm gần nhất");
    expect(s.textContent).toMatch(/Chưa tải được danh sách bài làm/);
    await act(async () => { [...s.querySelectorAll("button")].find((b) => b.textContent === "Thử lại").click(); });
    await flush();
    expect(section("Bài làm gần nhất").querySelectorAll("a")).toHaveLength(2);
  });

  // Codex P1 (#203): on an account switch the new account's first render showed the previous
  // account's documents and numbers until the effect ran.
  it("never renders the previous account's data for the new account", async () => {
    await render();
    expect(text()).toContain("Kinh tế vi mô");
    currentUser = { id: "u2", display_name: "Minh" };
    getLibrary.mockImplementationOnce(() => new Promise(() => {}));
    getProgressOverview.mockImplementationOnce(() => new Promise(() => {}));
    // A layout effect reads the DOM as committed, before any passive effect can hide it.
    const committed = [];
    function Probe() { useLayoutEffect(() => { committed.push(host.textContent); }); return null; }
    act(() => root.render(<MemoryRouter><StudyContextProvider><Dashboard /><Probe /></StudyContextProvider></MemoryRouter>));
    expect(committed[0]).toContain("Minh");
    expect(committed[0]).not.toContain("Kinh tế vi mô");
    expect(committed[0]).not.toContain("72.5%");
  });

  // Codex P2 (#203): retry removed the focused button and dropped focus to <body>.
  it("keeps focus in the practice section after retry", async () => {
    getProgressOverview.mockRejectedValueOnce(new Error("500"));
    await render();
    const s = section("Kết quả luyện tập");
    const retry = [...s.querySelectorAll("button")].find((b) => b.textContent === "Thử lại");
    retry.focus();
    await act(async () => { retry.click(); });
    expect(document.activeElement).toBe(section("Kết quả luyện tập"));
  });

  // Codex recheck P2 (#203): the concepts and attempts error sections unmount while progress
  // reloads, so their retry lost focus. Focus goes to the practice section, which stays.
  it.each([
    ["Cần củng cố", () => getProgressConcepts.mockRejectedValueOnce(new Error("500"))],
    ["Bài làm gần nhất", () => getProgressAttempts.mockRejectedValueOnce(new Error("500"))],
  ])("keeps focus on the page after retrying %s", async (name, fail) => {
    fail();
    await render();
    const retry = [...section(name).querySelectorAll("button")].find((b) => b.textContent === "Thử lại");
    retry.focus();
    await act(async () => { retry.click(); });
    expect(document.activeElement).toBe(section("Kết quả luyện tập"));
  });
});
