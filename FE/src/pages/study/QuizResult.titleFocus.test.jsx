// @vitest-environment jsdom
// V93-F7 (P11, Codex P2 on #237 delta): going from result A to result B on the same mounted page
// must focus B's title once B is in, never A's still-rendered title in between.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import QuizResult from "./QuizResult";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const params = vi.hoisted(() => ({ attemptId: "att-a" }));
vi.mock("react-router-dom", async (importOriginal) => ({ ...(await importOriginal()), useParams: () => params }));
vi.mock("../../study/useStudyContext", () => ({
  useStudyContext: () => ({ selectedDocument: null, selectedTopic: null, selectedEntity: null, selectedQuestion: null, selectionSource: null }),
}));
const getResult = vi.fn();
vi.mock("../../utils/studyApi", () => ({
  MASTERY_LABEL: {}, VERDICT_LABEL: { correct: "Đúng", incorrect: "Sai", partial: "Đúng một phần" },
  formatDuration: (value) => `${value} giây`, formatScore: (score, max) => `${score} / ${max}`,
  masteryPercent: (score) => Math.round(Number(score || 0) * 100),
  optionLabel: (value) => value, moTaLoi: (error, fallback) => error?.message || fallback,
  getResult: (...args) => getResult(...args), getConceptMasteries: async () => [],
}));

const result = (id, title) => ({
  attempt_id: id, quiz_id: "quiz-1", quiz_title: title, status: "graded", score: 1, max_score: 2,
  percentage: 50, correct_count: 1, incorrect_count: 1, total_questions: 2, duration_seconds: 20, questions: [],
});

let container, root;
afterEach(() => { if (root) act(() => root.unmount()); container?.remove(); container = root = null; params.attemptId = "att-a"; });
const page = () => <MemoryRouter initialEntries={["/app/study/result/x"]}><QuizResult /></MemoryRouter>;
const settle = () => act(async () => { for (let i = 0; i < 5; i += 1) await Promise.resolve(); });
const h1 = () => container.querySelector("h1");

describe("QuizResult title focus across results", () => {
  it("focuses B's title once B is in, not A's title while B loads", async () => {
    getResult.mockImplementation(async (id) => result(id, "Bài A"));
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    await act(async () => { root.render(page()); });
    await settle();
    expect(h1().textContent).toBe("Bài A");
    expect(document.activeElement).toBe(h1());

    const elsewhere = document.createElement("button");
    document.body.appendChild(elsewhere);
    elsewhere.focus();

    let releaseB;
    getResult.mockImplementation((id) => new Promise((resolve) => { releaseB = () => resolve(result(id, "Bài B")); }));
    params.attemptId = "att-b";
    await act(async () => { root.render(page()); });
    await settle();
    expect(document.activeElement, "A's title must not take focus while B loads").toBe(elsewhere);

    await act(async () => { releaseB(); });
    await settle();
    expect(h1().textContent).toBe("Bài B");
    expect(document.activeElement).toBe(h1());
    elsewhere.remove();
  });
});
