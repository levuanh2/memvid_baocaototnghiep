// @vitest-environment jsdom
// V93-F1 (N6): Summary actions — copy, save to the document's note (append, never overwrite),
// UTF-8 TXT download. Client-side only; explicit success and error feedback.
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import { useLayoutEffect } from "react";
import SummaryPane from "./SummaryPane";
import { StudyContext } from "../../study/studyContext";
import { forgetPendingNotes, readNote, writeNote, NOTE_MAX } from "../../utils/notesPreview";
import { summaryToText } from "../../utils/summaryExport";
import { normalizeSummaryRecord } from "../../utils/summaryJob";

const SUMMARY = {
  id: "s1",
  title: "Kinh tế vi mô — Cung cầu",
  sources: ["kinh_te"],
  overview: "Cung và cầu quyết định giá.",
  sections: [{ id: "a", title: "Cầu", summary: "Cầu giảm khi giá tăng.", key_points: ["Luật cầu"] }],
};
const DOCS = [
  { document_id: "d1", source_stem: "kinh_te", title: "Kinh tế vi mô.pdf" },
  { document_id: "d2", source_stem: "lich_su", title: "Lịch sử.pdf" },
  { document_id: "d3", source_stem: "trung", title: "Trùng A.pdf" },
  { document_id: "d4", source_stem: "trung", title: "Trùng B.pdf" },
];
const STUDY = { selectDocument: vi.fn(), selectSummary: vi.fn(), selectEntity: vi.fn(), selectedSummary: null };

let container, root;
async function render(props = {}) {
  await act(async () => {
    root.render(
      <StudyContext.Provider value={STUDY}>
        <SummaryPane data={SUMMARY} noteUserId="u1" loadDocuments={() => Promise.resolve(DOCS)} {...props} />
      </StudyContext.Provider>,
    );
  });
}
const button = (name) => [...container.querySelectorAll("button")].find((b) => b.textContent.trim() === name);
const click = async (name) => { await act(async () => { button(name).click(); }); await act(async () => { await Promise.resolve(); }); };
const status = () => container.querySelector("[data-summary-action-status]")?.textContent || "";
const alertText = () => container.querySelector("[data-summary-action-status][role='alert']")?.textContent || "";

beforeEach(() => {
  window.localStorage.clear();
  forgetPendingNotes();
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.restoreAllMocks();
});

describe("SummaryPane actions", () => {
  it("offers copy, save to note and TXT as real buttons", async () => {
    await render();
    for (const name of ["Sao chép", "Lưu vào ghi chú", "Tải TXT"]) {
      expect(button(name)?.tagName).toBe("BUTTON");
      expect(button(name).disabled).toBe(false);
    }
  });

  it("copies the summary text and says so", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await render();
    await click("Sao chép");
    expect(writeText).toHaveBeenCalledWith(summaryToText(normalizeSummaryRecord(SUMMARY)));
    expect(status()).toBe("Đã sao chép tóm tắt.");
  });

  it("says when the browser refuses the copy, and points to the TXT download", async () => {
    Object.defineProperty(navigator, "clipboard", { value: { writeText: () => Promise.reject(new Error("denied")) }, configurable: true });
    await render();
    await click("Sao chép");
    expect(alertText()).toMatch(/Chưa sao chép được/);
    expect(alertText()).toMatch(/Tải TXT/);
  });

  it("downloads a UTF-8 TXT named after the summary", async () => {
    URL.createObjectURL = vi.fn(() => "blob:t");
    URL.revokeObjectURL = vi.fn();
    const names = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () { names.push(this.download); });
    await render();
    await click("Tải TXT");
    expect(names).toEqual(["Tóm tắt - Kinh tế vi mô — Cung cầu.txt"]);
    expect(status()).toBe("Đã tạo tệp Tóm tắt - Kinh tế vi mô — Cung cầu.txt.");
  });

  it("appends the summary to the note of the summary's document and keeps what was there", async () => {
    writeNote("u1", "d1", "ghi chú cũ");
    await render();
    await click("Lưu vào ghi chú");
    const text = readNote("u1", "d1").text;
    expect(text.startsWith("ghi chú cũ\n\n")).toBe(true);
    expect(text).toContain(summaryToText(normalizeSummaryRecord(SUMMARY)).trim());
    expect(status()).toBe("Đã thêm tóm tắt vào cuối ghi chú của “Kinh tế vi mô.pdf” trên trình duyệt này.");
    expect(readNote("u1", "d2").text).toBe("");
  });

  it("asks which document when the summary's source matches more than one, and writes nothing until chosen", async () => {
    await render({ data: { ...SUMMARY, sources: ["trung"] } });
    await click("Lưu vào ghi chú");
    const select = container.querySelector("select[aria-label='Tài liệu nhận ghi chú']");
    expect([...select.options].map((o) => o.textContent)).toEqual(["Chọn tài liệu…", "Trùng A.pdf", "Trùng B.pdf"]);
    expect(button("Lưu").disabled).toBe(true);
    expect(readNote("u1", "d3").text + readNote("u1", "d4").text).toBe("");
    await act(async () => {
      select.value = "d4";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await click("Lưu");
    expect(readNote("u1", "d4").text).toContain("Kinh tế vi mô — Cung cầu");
    expect(readNote("u1", "d3").text).toBe("");
    expect(container.querySelector("select[aria-label='Tài liệu nhận ghi chú']")).toBeNull();
  });

  it("cancelling the choice writes nothing", async () => {
    await render({ data: { ...SUMMARY, sources: ["trung"] } });
    await click("Lưu vào ghi chú");
    await click("Huỷ");
    expect(readNote("u1", "d3").text + readNote("u1", "d4").text).toBe("");
    expect(status()).toBe("");
  });

  it("does not guess when no library document matches the summary", async () => {
    await render({ data: { ...SUMMARY, sources: ["khong_co"] } });
    await click("Lưu vào ghi chú");
    expect(alertText()).toMatch(/Không tìm thấy tài liệu của bản tóm tắt này/);
    expect(DOCS.every((d) => readNote("u1", d.document_id).text === "")).toBe(true);
  });

  it("refuses past the note limit and leaves the note unchanged", async () => {
    writeNote("u1", "d1", "x".repeat(NOTE_MAX - 10));
    await render();
    await click("Lưu vào ghi chú");
    expect(alertText()).toMatch(/vượt giới hạn/);
    expect(readNote("u1", "d1").text).toBe("x".repeat(NOTE_MAX - 10));
  });

  it("says when the document list cannot load, and writes nothing", async () => {
    await render({ loadDocuments: () => Promise.reject(new Error("net")) });
    await click("Lưu vào ghi chú");
    expect(alertText()).toMatch(/Không tải được danh sách tài liệu/);
  });

  it("needs a signed-in user to save to a note", async () => {
    await render({ noteUserId: null });
    expect(button("Lưu vào ghi chú").disabled).toBe(true);
  });

  it("drops a save that finishes after the account changed", async () => {
    let resolve;
    await render({ loadDocuments: () => new Promise((r) => { resolve = r; }) });
    await act(async () => { button("Lưu vào ghi chú").click(); });
    await render({ noteUserId: "u2", loadDocuments: () => new Promise(() => {}) });
    await act(async () => { resolve(DOCS); await Promise.resolve(); });
    expect(readNote("u1", "d1").text).toBe("");
    expect(readNote("u2", "d1").text).toBe("");
  });
});

// Review of #229 (Codex P2, agy P2, Codex P3).
describe("SummaryPane actions after review", () => {
  // Records, at the first commit after a render, what the DOM shows: before any passive effect.
  function Probe({ seen }) {
    useLayoutEffect(() => { seen.push(Boolean(document.querySelector("select[aria-label='Tài liệu nhận ghi chú']"))); });
    return null;
  }
  const renderWithProbe = async (props, seen) => {
    await act(async () => {
      root.render(
        <StudyContext.Provider value={STUDY}>
          <SummaryPane data={SUMMARY} noteUserId="u1" loadDocuments={() => Promise.resolve(DOCS)} {...props} />
          <Probe seen={seen} />
        </StudyContext.Provider>,
      );
    });
  };

  it("never shows the document picker of the previous summary, even in the first commit after a switch", async () => {
    const seen = [];
    await renderWithProbe({ data: { ...SUMMARY, sources: ["trung"] } }, seen);
    await click("Lưu vào ghi chú");
    expect(container.querySelector("select[aria-label='Tài liệu nhận ghi chú']")).not.toBeNull();
    seen.length = 0;
    await renderWithProbe({ data: { ...SUMMARY, id: "s2", title: "Bản khác", sources: ["trung"] } }, seen);
    expect(seen[0]).toBe(false);
  });

  it("moves focus into the picker when it opens, and back to the save button on Escape and Huỷ", async () => {
    await render({ data: { ...SUMMARY, sources: ["trung"] } });
    await click("Lưu vào ghi chú");
    expect(document.activeElement).toBe(container.querySelector("select[aria-label='Tài liệu nhận ghi chú']"));
    await act(async () => { document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
    expect(document.activeElement).toBe(button("Lưu vào ghi chú"));
    await click("Lưu vào ghi chú");
    await click("Huỷ");
    expect(document.activeElement).toBe(button("Lưu vào ghi chú"));
  });

  it("does not announce a copy result for a summary that is no longer open", async () => {
    let finish;
    Object.defineProperty(navigator, "clipboard", { value: { writeText: () => new Promise((r) => { finish = r; }) }, configurable: true });
    await render();
    await act(async () => { button("Sao chép").click(); });
    await render({ data: { ...SUMMARY, id: "s2", title: "Bản khác" } });
    await act(async () => { finish(); await Promise.resolve(); });
    expect(status()).toBe("");
  });
});
