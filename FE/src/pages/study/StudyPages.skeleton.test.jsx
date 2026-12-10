// @vitest-environment jsdom
// Verifies every dynamic StudyShell page renders its layout-matched skeleton
// inside an accessible loading region (aria-busy + role="status" + sr-only "Đang tải…")
// with no centered spinner fallback and no fabricated numbers.
import fs from "node:fs";
import path from "node:path";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const never = vi.hoisted(() => () => new Promise(() => {}));

vi.mock("../../auth/useAuth", () => ({
  useAuth: () => ({ user: { id: "u1", display_name: "Lan" }, logout: vi.fn() }),
}));
vi.mock("react-d3-tree", () => ({ default: () => <div data-testid="tree-stub" /> }));
vi.mock("../../components/ui/Toaster", () => ({ toast: vi.fn() }));

vi.mock("../../utils/studyApi", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getLibrary: vi.fn(never),
    getProgressOverview: vi.fn(never),
    getProgressConcepts: vi.fn(never),
    getProgressAttempts: vi.fn(never),
    listDocuments: vi.fn(never),
    getDocument: vi.fn(never),
    listSections: vi.fn(never),
    listStudyMaps: vi.fn(never),
    getStudyMap: vi.fn(never),
    listChunks: vi.fn(never),
    openAttempt: vi.fn(never),
    getResult: vi.fn(never),
    getConceptMasteries: vi.fn(never),
    getReviewPlan: vi.fn(never),
    getPractice: vi.fn(never),
    getPracticeComparison: vi.fn(never),
  };
});

vi.mock("../../utils/v7Api", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getReviewQueue: vi.fn(never),
    getReviewCalendar: vi.fn(never),
    getWeeklyActivity: vi.fn(never),
    getRecentActivity: vi.fn(never),
    getNotifications: vi.fn(never),
    getUnreadNotificationCount: vi.fn(never),
  };
});

import { StudyContextProvider } from "../../study/StudyContextProvider";
import Dashboard from "./Dashboard";
import DocumentList from "./DocumentList";
import LearningProgress from "./LearningProgress";
import ReviewSchedule from "./ReviewSchedule";
import Notifications from "./Notifications";
import QuizSetup from "./QuizSetup";
import QuizTaking from "./QuizTaking";
import QuizResult from "./QuizResult";
import Practice from "./Practice";
import ReviewGuide from "./ReviewGuide";
import StudyMapView from "./StudyMapView";

let container, root;

beforeEach(() => {
  window.matchMedia = vi.fn(() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
});

afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove();
  container = null;
  root = null;
  vi.clearAllMocks();
});

async function renderRoute(entry, element, routePath = entry) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[entry]}>
        <StudyContextProvider>
          <Routes>
            <Route path={routePath} element={element} />
          </Routes>
        </StudyContextProvider>
      </MemoryRouter>,
    );
  });
  return container.querySelector("main#main-content");
}

function assertSkeletonContract(main, selector) {
  expect(main).not.toBeNull();
  expect(main.getAttribute("aria-busy")).toBe("true");
  const status = main.querySelector('[role="status"]');
  expect(status).not.toBeNull();
  expect(status.querySelector(".sr-only")?.textContent).toBe("Đang tải…");
  // Visually-hidden status text is the ONLY text inside the loading block (no fabricated numbers).
  expect(status.textContent).toBe("Đang tải…");
  // No one-line spinner fallback inside the loading region.
  expect(status.querySelector("svg")).toBeNull();
  expect(status.querySelectorAll(".bg-surface-elevated.animate-pulse").length).toBeGreaterThanOrEqual(3);
  expect(status.querySelector(selector)).not.toBeNull();
}

// Per-section loading: every pending block is its own status region holding only the hidden
// "Đang tải…" (no spinner, no made-up numbers) and real skeleton shapes.
function assertSectionSkeletons(main) {
  expect(main).not.toBeNull();
  const regions = main.querySelectorAll('[role="status"]');
  expect(regions.length).toBeGreaterThanOrEqual(2);
  for (const status of regions) {
    expect(status.textContent).toMatch(/^Đang tải/);
    expect(status.querySelector(".sr-only")).not.toBeNull();
    expect(status.querySelector("svg")).toBeNull();
    expect(status.querySelectorAll(".bg-surface-elevated.animate-pulse").length).toBeGreaterThanOrEqual(2);
  }
}

describe("StudyShell pages render layout-matched accessible skeletons", () => {
  it("DocumentList renders DocumentSkeleton card list", async () => {
    const main = await renderRoute("/app/study", <DocumentList />);
    assertSkeletonContract(main, ".surface-card");
    expect(main.querySelectorAll('[role="status"] .surface-card').length).toBe(3);
  });

  // Perf (2026-12-10): Dashboard and Tiến độ load per section. While everything is pending the
  // heading and the section titles are already real; each pending block has its own status.
  it("Dashboard keeps the page and section headings while each block shows its own skeleton", async () => {
    const main = await renderRoute("/app/study/dashboard", <Dashboard />);
    assertSectionSkeletons(main);
    expect(main.querySelector("h1")?.textContent).toMatch(/Chào Lan/);
    expect(main.querySelector('[role="status"] .dash-top')).not.toBeNull();
    expect(main.querySelector('[role="status"] .stat-row')).not.toBeNull();
    expect(main.querySelector("#dash-rhythm")?.textContent).toBe("Nhìn lại nhịp học");
    expect(main.querySelectorAll(".dash-rhythm .animate-pulse").length).toBeGreaterThanOrEqual(3);
    expect(main.querySelector("#dash-practice")?.textContent).toBe("Kết quả luyện tập");
  });

  it("LearningProgress renders stat row, chart, concepts, and attempts skeletons matching responsive grid slots", async () => {
    const main = await renderRoute("/app/study/progress", <LearningProgress />);
    assertSectionSkeletons(main);
    expect(main.querySelector("h1")?.textContent).toBe("Tiến độ học");
    expect(main.querySelector('[role="status"] .stat-row')).not.toBeNull();
    const conceptRows = main.querySelectorAll('[role="status"] .lp-concept');
    expect(conceptRows.length).toBe(4);
    for (const row of conceptRows) {
      expect(row.children[0].classList.contains("lp-concept__text")).toBe(true);
      expect(row.children[1].classList.contains("lp-track")).toBe(true);
      expect(row.children[2].classList.contains("lp-concept__action")).toBe(true);
    }
    const attemptRows = main.querySelectorAll('[role="status"] .lp-attempt');
    expect(attemptRows.length).toBe(3);
    for (const row of attemptRows) {
      expect(row.children[0].classList.contains("lp-attempt__date")).toBe(true);
      expect(row.children[1].classList.contains("lp-attempt__title")).toBe(true);
      expect(row.children[2].classList.contains("lp-attempt__result")).toBe(true);
      expect(row.children[3].classList.contains("lp-attempt__action")).toBe(true);
    }
    const lpCss = fs.readFileSync(path.resolve("src/pages/study/learningProgress.css"), "utf8");
    expect(lpCss).toMatch(/@media\s*\(max-width:\s*640px\)[\s\S]*\.lp-track\s*\{[^}]*grid-row:\s*2/);
  });

  it("ReviewSchedule renders main hero/queue and sidebar calendar/why skeletons", async () => {
    const main = await renderRoute("/app/study/review", <ReviewSchedule />);
    assertSkeletonContract(main, ".rv-layout");
    expect(main.querySelector('[role="status"] .rv-cal')).not.toBeNull();
  });

  it("Notifications renders toolbar and list skeletons", async () => {
    const main = await renderRoute("/app/notifications", <Notifications />);
    assertSkeletonContract(main, ".nt-toolbar");
    expect(main.querySelectorAll('[role="status"] .nt-item').length).toBe(4);
  });

  it("QuizSetup renders document-picker skeleton when no document is selected", async () => {
    const main = await renderRoute("/app/study/quiz/new", <QuizSetup />, "/app/study/quiz/new");
    assertSkeletonContract(main, ".qz-layout");
    expect(main.querySelector('[role="status"] .qz-docs')).not.toBeNull();
  });

  it("QuizSetup renders config-form skeleton when a document query is present", async () => {
    const main = await renderRoute("/app/study/quiz/new?document=doc-1", <QuizSetup />, "/app/study/quiz/new");
    assertSkeletonContract(main, ".qz-layout");
    expect(main.querySelector('[role="status"] .qz-setup')).not.toBeNull();
  });

  it("QuizTaking renders question rail, stage, and visible mobile nav skeletons", async () => {
    const main = await renderRoute("/app/study/quiz/q1", <QuizTaking />, "/app/study/quiz/:quizId");
    assertSkeletonContract(main, ".quiz-taking-layout");
    expect(main.querySelector('[role="status"] .quiz-question-grid')).not.toBeNull();
    expect(main.querySelector('[role="status"] .quiz-question-card')).not.toBeNull();
    const nav = main.querySelector('[role="status"] .quiz-question-nav');
    expect(nav).not.toBeNull();
    const buttonPlaceholders = [...nav.querySelectorAll(".quiz-question-nav__sk")];
    expect(buttonPlaceholders).toHaveLength(3);
    // `.quiz-question-nav > .flex-1 { display: none; }` on mobile must only match the spacer,
    // never the nav button placeholders.
    for (const el of buttonPlaceholders) expect(el.classList.contains("flex-1")).toBe(false);
    expect([...nav.querySelectorAll(":scope > .flex-1")]).toHaveLength(1);
    const quizCss = fs.readFileSync(path.resolve("src/pages/study/quizJourney.css"), "utf8");
    expect(quizCss).toContain(".quiz-question-nav > .quiz-question-nav__sk");
  });

  it("QuizResult renders score hero, concept grid, and reviewed cards skeletons", async () => {
    const main = await renderRoute("/app/study/result/a1", <QuizResult />, "/app/study/result/:attemptId");
    assertSkeletonContract(main, ".quiz-score-hero");
    expect(main.querySelector('[role="status"] .quiz-verdict-strip')).not.toBeNull();
  });

  it("Practice renders score summary and question card skeletons", async () => {
    const main = await renderRoute("/app/study/practice/q1", <Practice />, "/app/study/practice/:quizId");
    assertSkeletonContract(main, ".surface-card");
    expect(main.querySelectorAll('[role="status"] .surface-card').length).toBe(4);
  });

  it("ReviewGuide renders plan summary and topic grid skeletons", async () => {
    const main = await renderRoute("/app/study/review/a1", <ReviewGuide />, "/app/study/review/:attemptId");
    assertSkeletonContract(main, ".quiz-review-plan-list");
    expect(main.querySelectorAll('[role="status"] .quiz-review-plan-item').length).toBe(4);
  });

  it("StudyMapView renders toolbar, 70vh canvas box, and detail aside skeletons", async () => {
    const main = await renderRoute("/app/study/map/doc-1", <StudyMapView />, "/app/study/map/:documentId");
    assertSkeletonContract(main, ".surface-card");
    expect(main.querySelectorAll('[role="status"] .surface-card').length).toBe(2);
  });
});
