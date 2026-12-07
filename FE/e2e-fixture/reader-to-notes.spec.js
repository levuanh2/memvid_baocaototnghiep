// V93-F2 (N7): "Ghi chú đoạn này" on the real app (Vite dev server, API mocked, fake data only).
// The selected passage and its real source go to Notes as a staged draft for the same document;
// nothing is saved until "Thêm vào ghi chú", and nothing is ever sent to the server.
import { test, expect } from "@playwright/test";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
const DOC = { document_id: "d1", source_stem: "alpha", title: "Hệ điều hành.md", status: "completed" };
const SECTIONS = [{ section_id: "s1", title: "Tiến trình", level: 1, order_index: 0 }, { section_id: "s2", title: "Bộ nhớ", level: 1, order_index: 1 }];
const CHUNKS = [
  { chunk_id: "chunk-a", embedding_id: "301", chunk_index: 0, section_id: "s1", text: "Tiến trình là một chương trình đang chạy." },
  { chunk_id: "chunk-b", embedding_id: "302", chunk_index: 1, section_id: "s1", text: "Mỗi tiến trình có không gian địa chỉ riêng." },
  { chunk_id: "chunk-c", embedding_id: "303", chunk_index: 2, section_id: "s2", text: "Bộ nhớ ảo tách địa chỉ khỏi bộ nhớ vật lý." },
];
const NOTE_KEY = "studymap.notes.v1:u1:d1";

async function openReader(page, { width = 1440 } = {}) {
  await page.setViewportSize({ width, height: 820 });
  await page.addInitScript(() => {
    localStorage.setItem("memvid-token", "fixture-token");
    localStorage.setItem("studymap.hint.modes.v1", "1");
  });
  const writes = [];
  await page.route(/localhost:8080\//, (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname;
    if (req.method() !== "GET") writes.push(`${req.method()} ${p}`);
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "reader@example.test", provider: "local" } }));
    if (p === "/list-indexed") return route.fulfill(json({ sources: [{ video_stem: "alpha", filename: "Hệ điều hành.md", status: "index_ready", can_query: true }] }));
    if (p === "/api/documents") return route.fulfill(json({ documents: [DOC] }));
    if (p === "/api/documents/d1/sections") return route.fulfill(json({ document_id: "d1", sections: SECTIONS }));
    if (p === "/api/documents/d1/chunks") return route.fulfill(json({ document_id: "d1", total: CHUNKS.length, limit: 500, offset: 0, chunks: CHUNKS }));
    if (p === "/api/library") return route.fulfill(json({ documents: [DOC], collections: [] }));
    if (p === "/mindmaps") return route.fulfill(json({ mindmaps: [] }));
    if (p === "/summaries") return route.fulfill(json({ summaries: [] }));
    return route.fulfill(json({}));
  });
  await page.goto("/app?source=alpha&tab=reader");
  await expect(page.getByRole("heading", { name: "Tiến trình" })).toBeVisible();
  return writes;
}

// Select "chương trình đang chạy" inside the first paragraph, as a mouse drag would.
const selectPassage = (page) => page.evaluate(() => {
  const text = document.querySelector("[data-reader-chunk='chunk-a'] p").firstChild;
  const start = text.data.indexOf("chương trình");
  const range = document.createRange();
  range.setStart(text, start);
  range.setEnd(text, text.data.indexOf("."));
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
});
const storedNote = (page) => page.evaluate((k) => localStorage.getItem(k), NOTE_KEY);
const staged = (page) => page.getByRole("region", { name: "Đoạn trích chờ thêm vào ghi chú" });

test("the selected passage reaches Notes staged with its source, and is saved only when added", async ({ page }) => {
  const writes = await openReader(page);
  await selectPassage(page);
  await page.getByRole("button", { name: "Ghi chú đoạn này" }).click();
  await expect(staged(page)).toContainText("“chương trình đang chạy”");
  await expect(staged(page)).toContainText("— Hệ điều hành.md · Mục 1: Tiến trình · đoạn 1");
  await expect(page.getByRole("textbox", { name: "Ghi chú cho Hệ điều hành.md" })).toHaveValue("");
  expect(new URL(page.url()).searchParams.get("tab")).toBe("notes");
  expect(await storedNote(page)).toBeNull();

  await page.getByRole("button", { name: "Thêm vào ghi chú" }).click();
  const expected = "“chương trình đang chạy”\n— Hệ điều hành.md · Mục 1: Tiến trình · đoạn 1";
  await expect(page.getByRole("textbox", { name: "Ghi chú cho Hệ điều hành.md" })).toHaveValue(expected);
  await expect(staged(page)).toHaveCount(0);
  expect(JSON.parse(await storedNote(page)).text).toBe(expected);

  await page.reload();
  await expect(page.getByRole("textbox", { name: "Ghi chú cho Hệ điều hành.md" })).toHaveValue(expected);
  expect(writes).toEqual([]);
});

test("'Bỏ đoạn trích' leaves the existing note as it was", async ({ page }) => {
  await page.addInitScript((k) => {
    if (!localStorage.getItem(k)) localStorage.setItem(k, JSON.stringify({ text: "ghi chú cũ", savedAt: "2026-11-01T00:00:00Z" }));
  }, NOTE_KEY);
  await openReader(page);
  await selectPassage(page);
  await page.getByRole("button", { name: "Ghi chú đoạn này" }).click();
  await page.getByRole("button", { name: "Bỏ đoạn trích" }).click();
  await expect(staged(page)).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Ghi chú cho Hệ điều hành.md" })).toHaveValue("ghi chú cũ");
  expect(JSON.parse(await storedNote(page)).text).toBe("ghi chú cũ");
});

test("with nothing selected the Reader says what to do and stays put", async ({ page }) => {
  await openReader(page);
  await page.getByRole("button", { name: "Ghi chú đoạn này" }).click();
  await expect(page.locator("[data-reader-note-hint]")).toHaveText("Bôi đen đoạn văn cần ghi chú trong tài liệu, rồi bấm Ghi chú đoạn này.");
  expect(new URL(page.url()).searchParams.get("tab")).toBe("reader");
});

test("390px: the button fits the Reader toolbar without horizontal scrolling", async ({ page }) => {
  await openReader(page, { width: 390 });
  const box = await page.getByRole("button", { name: "Ghi chú đoạn này" }).boundingBox();
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(box.height).toBeGreaterThanOrEqual(40);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("a passage running from one section into the next cites both sections", async ({ page }) => {
  await openReader(page);
  await page.evaluate(() => {
    const a = document.querySelector("[data-reader-chunk='chunk-b'] p").firstChild;
    const c = document.querySelector("[data-reader-chunk='chunk-c'] p").firstChild;
    const range = document.createRange();
    range.setStart(a, a.data.indexOf("không gian"));
    range.setEnd(c, c.data.indexOf(" tách"));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
  });
  await page.getByRole("button", { name: "Ghi chú đoạn này" }).click();
  await expect(staged(page)).toContainText("— Hệ điều hành.md · Mục 1: Tiến trình – Mục 2: Bộ nhớ · đoạn 2–3");
});
