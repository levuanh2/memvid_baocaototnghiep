// @vitest-environment jsdom
// V93-F1 (N6): a summary as plain text, for copy, save-to-note and a UTF-8 TXT download.
import { describe, it, expect, vi, afterEach } from "vitest";
import { summaryToText, summaryFileName, summaryTxtBlob, downloadSummaryTxt } from "./summaryExport";
import { normalizeSummaryRecord } from "./summaryJob";

afterEach(() => vi.restoreAllMocks());

const rec = normalizeSummaryRecord({
  id: "s1",
  title: "Chương 2: Đạo hàm",
  sources: ["giai-tich-1"],
  length_mode: "medium",
  overview: "Đạo hàm đo **tốc độ** thay đổi.",
  sections: [
    { id: "a", title: "Định nghĩa", summary: "Giới hạn của tỉ số.", key_points: ["f'(x)", "Liên tục"], source_stems: ["giai-tich-1"] },
    { id: "b", title: "Quy tắc", summary: "", key_points: [] },
  ],
  entities: ["đạo hàm", "giới hạn"],
  mode: "study",
  study: { definitions: ["Đạo hàm là giới hạn"], self_check: [{ q: "Đạo hàm của x² là gì?", a_hint: "2x" }], recommended_review: [{ title: "Định nghĩa", page: 3 }] },
});

describe("summaryToText", () => {
  it("keeps the title, sources, overview, every section with its points, concepts and study blocks", () => {
    const text = summaryToText(rec);
    expect(text.split("\n")[0]).toBe("Chương 2: Đạo hàm");
    for (const part of [
      "Nguồn: giai-tich-1", "Tổng quan", "Đạo hàm đo **tốc độ** thay đổi.",
      "Định nghĩa", "Giới hạn của tỉ số.", "- f'(x)", "- Liên tục",
      "Quy tắc", "(Mục này chưa tóm tắt được.)",
      "Khái niệm then chốt: đạo hàm, giới hạn",
      "Đạo hàm là giới hạn", "Đạo hàm của x² là gì? (gợi ý: 2x)", "Định nghĩa · trang 3",
    ]) expect(text).toContain(part);
    expect(text.indexOf("Định nghĩa\n")).toBeLessThan(text.indexOf("Quy tắc"));
  });

  it("uses the legacy markdown when the record has no sections", () => {
    const legacy = normalizeSummaryRecord({ title: "Cũ", summary_md: "# Tiêu đề\nNội dung" });
    expect(summaryToText(legacy)).toBe("Cũ\n\n# Tiêu đề\nNội dung\n");
  });

  it("returns an empty string for no record", () => {
    expect(summaryToText(null)).toBe("");
  });
});

describe("summaryFileName", () => {
  it("keeps Vietnamese letters and drops characters Windows and macOS refuse", () => {
    expect(summaryFileName(rec)).toBe("Tóm tắt - Chương 2- Đạo hàm.txt");
    expect(summaryFileName(normalizeSummaryRecord({ title: 'a/b\\c:d*e?f"g<h>i|j' }))).toBe("Tóm tắt - a-b-c-d-e-f-g-h-i-j.txt");
  });

  it("falls back to a plain name and caps very long titles", () => {
    expect(summaryFileName(normalizeSummaryRecord({ title: "  ...  " }))).toBe("Tóm tắt.txt");
    const long = summaryFileName(normalizeSummaryRecord({ title: "x".repeat(300) }));
    expect(long.length).toBeLessThanOrEqual(100);
    expect(long.endsWith(".txt")).toBe(true);
  });
});

describe("TXT download", () => {
  it("is UTF-8 with a byte-order mark so Notepad and Excel keep Vietnamese text", async () => {
    const blob = summaryTxtBlob("Đạo hàm");
    expect(blob.type).toBe("text/plain;charset=utf-8");
    const bytes = new Uint8Array(await blob.arrayBuffer());
    expect([...bytes.slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
    expect(new TextDecoder().decode(bytes.slice(3))).toBe("Đạo hàm");
  });

  it("clicks a download link named after the summary and releases the object URL", () => {
    const created = vi.fn(() => "blob:x");
    const revoked = vi.fn();
    URL.createObjectURL = created;
    URL.revokeObjectURL = revoked;
    const clicks = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () { clicks.push({ href: this.href, download: this.download }); });
    downloadSummaryTxt(rec);
    expect(clicks).toEqual([{ href: "blob:x", download: "Tóm tắt - Chương 2- Đạo hàm.txt" }]);
    expect(created).toHaveBeenCalledTimes(1);
    expect(revoked).toHaveBeenCalledWith("blob:x");
  });
});
