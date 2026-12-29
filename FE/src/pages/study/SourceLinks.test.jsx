// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import QuizResult from "./QuizResult";
import ReviewGuide from "./ReviewGuide";
import * as api from "../../utils/studyApi";

vi.mock("react-router-dom", () => ({
  Link: ({ children }) => <a>{children}</a>, useNavigate: () => vi.fn(),
  useParams: () => ({ attemptId: "a" }),
}));
vi.mock("../../components/study/StudyShell", () => ({
  default: ({ loading, children }) => loading ? null : children,
  EmptyState: () => null,
}));
vi.mock("../../utils/studyApi", async (importOriginal) => ({
  ...await importOriginal(),
  getQuiz: vi.fn(), getReviewPlan: vi.fn(), getResult: vi.fn(), getConceptMasteries: vi.fn(),
  listDocuments: vi.fn(), listSections: vi.fn(), listChunkPage: vi.fn(),
}));

let host, root;
const chunks = ["first", "second"].map((chunk_id, chunk_index) => ({ chunk_id, chunk_index, text: "Khóa ngoại" }));
const chunk_ids = chunks.map((c) => c.chunk_id);
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  Element.prototype.scrollIntoView = vi.fn();
  api.getResult.mockResolvedValue({ attempt_id: "a", quiz_id: "q", status: "graded", percentage: 0,
    total_questions: 1, correct_count: 0, incorrect_count: 1, questions: [{ question_id: "1",
      question_text: "Ví dụ?", verdict: "incorrect", question_type: "short_answer", chunk_ids }] });
  api.getConceptMasteries.mockResolvedValue([]);
  api.getQuiz.mockResolvedValue({ quiz_id: "q", document_id: "d" });
  api.getReviewPlan.mockResolvedValue({ document_id: "d", items: [{ review_item_id: "r",
    topic: "SQL", priority: 1, status: "review_needed", mastery_score: 0, chunk_ids }] });
  api.listDocuments.mockResolvedValue(["other", "d"].map(document_id => ({ document_id, source_stem: "same", status: "ready" })));
  api.listSections.mockResolvedValue([]);
  api.listChunkPage.mockResolvedValue({ total: 2, chunks });
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});
async function open(Page) {
  await act(async () => root.render(createElement(Page)));
  await act(async () => host.querySelector('[aria-label="Mở đoạn nguồn 2 trong 2"]').click());
  await new Promise(resolve => requestAnimationFrame(resolve));
}
it.each([QuizResult, ReviewGuide])("opens the second identical passage from %s", async Page => {
  await open(Page);
  expect(api.listChunkPage).toHaveBeenCalledWith("d", expect.anything());
  const target = document.querySelector(".reader-chunk--highlighted");
  expect(target?.dataset.readerChunk).toBe("second");
  expect(Element.prototype.scrollIntoView.mock.contexts).toContain(target);
});
it("does not substitute the same text and position after reprocessing", async () => {
  api.listChunkPage.mockResolvedValue({ total: 1, chunks: [{ ...chunks[1], chunk_id: "replacement" }] });
  await open(ReviewGuide);
  expect(document.body.textContent).toContain("Nguồn đã thay đổi");
  expect(document.body.textContent).not.toContain("Khóa ngoại");
});
it("does not fall back to another document after deletion", async () => {
  api.listDocuments.mockResolvedValue([{ document_id: "other", status: "ready" }]);
  await open(QuizResult);
  expect(api.listChunkPage).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain("Không còn truy cập");
});
it("discards earlier pages on access failure", async () => {
  api.listChunkPage.mockResolvedValueOnce({ total: 3, chunks }).mockRejectedValueOnce(new Error("403"));
  await open(ReviewGuide);
  expect(document.body.textContent).toContain("Không còn truy cập");
  expect(document.body.textContent).not.toContain("Khóa ngoại");
});
