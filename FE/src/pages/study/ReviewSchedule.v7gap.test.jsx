// @vitest-environment jsdom
// V7 gap (docs/v7/TASKS-gap.md C2): the flip-card review session and "Điều chỉnh lịch".
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getReviewCalendar, getReviewQueue, markReviewed, rescheduleReview } from "../../utils/v7Api";
import { StudyContextProvider } from "../../study/StudyContextProvider";
import ReviewSchedule from "./ReviewSchedule";

vi.mock("../../utils/v7Api", async (original) => ({
  ...(await original()),
  getReviewQueue: vi.fn(), getReviewCalendar: vi.fn(), markReviewed: vi.fn(), rescheduleReview: vi.fn(),
}));
vi.mock("../../components/ui/Toaster", () => ({ toast: vi.fn() }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root, host;

const ITEMS = [
  { id: "i1", topic: "Lập lịch CPU", document_title: "Hệ điều hành", status: "critical_gap", est_minutes: 10,
    attempt_id: "a1", reason: "Sai 3/4 câu về Round Robin.", review_tasks: ["Vẽ lại sơ đồ Gantt", "So sánh FCFS và SJF"] },
  { id: "i2", topic: "Bộ nhớ ảo", document_title: "Hệ điều hành", status: "review_needed", est_minutes: 5, attempt_id: "a1" },
];

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const button = (name) => [...host.querySelectorAll("button")].find((b) => b.textContent.trim().startsWith(name));
const click = (el) => act(async () => { el.click(); });

beforeEach(async () => {
  getReviewQueue.mockResolvedValue(ITEMS.map((i) => ({ ...i })));
  getReviewCalendar.mockResolvedValue([]);
  markReviewed.mockResolvedValue({});
  rescheduleReview.mockResolvedValue({});
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(<MemoryRouter><StudyContextProvider><ReviewSchedule /></StudyContextProvider></MemoryRouter>);
  });
  await flush();
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.clearAllMocks();
});

describe("flip-card session", () => {
  it("shows the topic first, then the stored reason and tasks after flipping", async () => {
    await click(button("Bắt đầu phiên ôn"));
    const session = host.querySelector("#rv-session");
    expect(session.textContent).toContain("Thẻ 1/2");
    expect(session.querySelector(".rv-flip__front").textContent).toContain("Lập lịch CPU");
    expect(session.querySelector(".rv-flip__back").getAttribute("aria-hidden")).toBe("true");

    await click(button("Lật thẻ"));
    const back = session.querySelector(".rv-flip__back");
    expect(back.getAttribute("aria-hidden")).toBeNull();
    expect(back.textContent).toContain("Sai 3/4 câu về Round Robin.");
    expect(back.querySelectorAll("li")).toHaveLength(2);
  });

  it("marks the card reviewed and moves on to the next one", async () => {
    await click(button("Bắt đầu phiên ôn"));
    await click(button("Lật thẻ"));
    await click(host.querySelector("#rv-session .rv-session__actions .btn-seal"));
    await flush();
    expect(markReviewed).toHaveBeenCalledWith("i1", expect.any(String));
    const session = host.querySelector("#rv-session");
    expect(session.textContent).toContain("Thẻ 1/1");
    expect(session.textContent).toContain("Bộ nhớ ảo");
  });

  it("'Để sau' skips without saving and ends with the items left", async () => {
    await click(button("Bắt đầu phiên ôn"));
    await click(button("Để sau"));
    await click(button("Để sau"));
    expect(markReviewed).not.toHaveBeenCalled();
    expect(host.querySelector("#rv-session").textContent).toContain("Còn 2 mục để sau");
  });
});

describe("Điều chỉnh lịch", () => {
  it("moves one item to the chosen day and drops it from today's queue", async () => {
    await click(button("Điều chỉnh lịch"));
    const input = host.querySelector('input[type="date"]');
    expect(input.min > input.value).toBe(false); // defaults to tomorrow, the earliest allowed day
    await act(async () => {
      input.closest("form").requestSubmit();
    });
    await flush();
    expect(rescheduleReview).toHaveBeenCalledWith("i1", input.min);
    expect(host.querySelector("#rv-queue").textContent).not.toContain("Lập lịch CPU");
    expect(host.querySelector("#rv-queue").textContent).toContain("Bộ nhớ ảo");
  });
});
