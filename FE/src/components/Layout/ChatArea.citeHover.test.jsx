// @vitest-environment jsdom
// Harness copied from ChatArea.v6Transcript.test.jsx.
import { describe, it, expect, vi, afterEach, beforeAll } from "vitest";
import { createRoot } from "react-dom/client";
import { useCallback, useState } from "react";
import { act } from "react-dom/test-utils";
import ChatArea from "./ChatArea";
import { StudyContextProvider } from "../../study/StudyContextProvider";

beforeAll(() => {
  window.matchMedia = window.matchMedia || function () {
    return { matches: false, addEventListener() {}, removeEventListener() {} };
  };
  Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
});

// MainLayout owns `highlight` and passes a stable `onHighlight`; do the same here.
function WithHighlight(props) {
  const [highlight, setHighlight] = useState(null);
  const onHighlight = useCallback((c) => setHighlight(c), []);
  return <ChatArea {...props} highlight={highlight} onHighlight={onHighlight} />;
}

let jobSeq = 0;
vi.mock("../../utils/api", () => ({
  apiFetch: vi.fn((path) => {
    if (path === "/query") { jobSeq += 1; return Promise.resolve({ ok: true, json: async () => ({ job_id: `job-${jobSeq}` }) }); }
    return Promise.resolve({ ok: true, json: async () => ({}) });
  }),
  apiUrl: (p) => p,
  clearConversationContext: vi.fn(), deleteConversation: vi.fn(), resumeQuery: vi.fn(),
  _appError: vi.fn(async () => new Error("HTTP 500")), isNotFoundOrForbiddenError: vi.fn(() => false), isUnauthorizedError: vi.fn(() => false),
  getUserFriendlyApiError: vi.fn((e) => String(e)),
}));
const streams = {};
vi.mock("../../utils/sseStream", () => ({
  streamSse: vi.fn((url, { onEvent }) => new Promise(() => {
    const jobId = decodeURIComponent(String(url).split("/").pop());
    streams[jobId] = { emit: (frame) => onEvent(JSON.stringify(frame)) };
  })),
}));

let container;
let root;
afterEach(() => {
  act(() => root?.unmount());
  container?.remove();
  container = null; root = null;
  for (const k of Object.keys(streams)) delete streams[k];
  jobSeq = 0;
  vi.clearAllMocks();
});

const flush = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
const answer = (n) => ({
  payload: {
    answer: `Câu trả lời ${n}, lượng cầu giảm [Nguồn: a, đoạn ${n}].`,
    sources: ["a"],
    chunks: [{ video_stem: "a", chunk_id: n, text: `Đoạn ${n}` }],
  },
});

async function mount(props = {}) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(
      <StudyContextProvider>
        <WithHighlight selectedSources={["a"]} sources={[{ video_stem: "a", filename: "Kinh tế vi mô.pdf", can_query: true }]}
          onOpenLeft={() => {}} {...props} />
      </StudyContextProvider>,
    );
  });
  await flush();
}
async function ask(text, n, result = answer(n)) {
  const textarea = container.querySelector("textarea");
  const setValue = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
  await act(async () => { setValue.call(textarea, text); textarea.dispatchEvent(new Event("input", { bubbles: true })); });
  await act(async () => { container.querySelector('button[aria-label="Gửi câu hỏi"]').click(); });
  await flush();
  await act(async () => { streams[`job-${n}`].emit({ status: "done", result }); });
  await flush();
}

// CITE-1 (V9.3 final QA): hovering a citation set `highlight`, `makeMdComponents` was memoised on
// it, so ReactMarkdown got a new `a` component and remounted every chip. A click whose mousedown
// and mouseup straddled that commit was lost (about 1 in 20 in Firefox/WebKit E2E).
describe("ChatArea: hovering a citation keeps the same chip element", () => {
  it("the chip survives hover and highlight, and a click still opens the Reader once", async () => {
    const onOpenReaderCitation = vi.fn();
    await mount({ onOpenReaderCitation });
    await ask("Khi giá tăng thì sao?", 1);
    const chip = container.querySelector(".cite-chip");
    expect(chip).toBeTruthy();
    await act(async () => { chip.dispatchEvent(new MouseEvent("mouseover", { bubbles: true, relatedTarget: document.body })); });
    await flush();
    expect(chip.isConnected).toBe(true);
    expect(container.querySelector(".cite-chip")).toBe(chip);
    expect(chip.classList.contains("cite-chip--active")).toBe(true);
    await act(async () => { chip.click(); });
    expect(onOpenReaderCitation).toHaveBeenCalledTimes(1);
    expect(onOpenReaderCitation.mock.calls[0][0]).toMatchObject({ kind: "chat", stem: "a", id: "1" });
  });

  it("an older answer's chip survives a new answer arriving, and still opens its own citation", async () => {
    const onOpenReaderCitation = vi.fn();
    await mount({ onOpenReaderCitation });
    await ask("Câu hỏi một?", 1);
    const first = container.querySelector(".cite-chip");
    await ask("Câu hỏi hai?", 2); // messages change: a new turn is appended and answered
    expect(container.querySelectorAll(".cite-chip").length).toBe(2);
    expect(first.isConnected).toBe(true);
    expect(container.querySelectorAll(".cite-chip")[0]).toBe(first);
    await act(async () => { first.click(); });
    expect(onOpenReaderCitation).toHaveBeenCalledTimes(1);
    expect(onOpenReaderCitation.mock.calls[0][0]).toMatchObject({ kind: "chat", stem: "a", id: "1" });
  });
});

describe("ChatArea: checked citation publication boundary", () => {
  it("renders strict answers literally and opens only structured checked citation chips", async () => {
    const onOpenReaderCitation = vi.fn();
    await mount({ onOpenReaderCitation });
    await ask("Xem nguồn ở đâu?", 1, { payload: {
      answer: "**Nội dung trong hợp đồng giao diện**",
      answer_render_mode: "checked_plaintext_v2",
      evidence_status: "VERIFIED_PROVENANCE",
      answer_citations: [{ stem: "a", chunk_id: "5" }],
      sources: ["a"],
      chunks: [{ stem: "a", chunk_id: "5", snippet: "Đoạn đã đối chiếu" }],
    } });
    const turn = container.querySelector(".chat-turn__answer");
    expect(turn.textContent).toContain("**Nội dung trong hợp đồng giao diện**");
    expect(turn.querySelector("strong")).toBeNull();
    const chips = turn.querySelectorAll(".cite-chip");
    expect(chips.length).toBe(1);
    await act(async () => { chips[0].click(); });
    expect(onOpenReaderCitation).toHaveBeenCalledWith({
      kind: "chat", stem: "a", id: "5", text: "Đoạn đã đối chiếu",
    });
  });
});
