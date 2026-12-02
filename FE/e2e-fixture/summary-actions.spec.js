// V93-F1 (N6): Summary actions on the real app (Vite dev server, API mocked, fake data only).
// Copy, save to the document's browser-only note (append, never overwrite), UTF-8 TXT download.
// Nothing is written to the server: every non-GET request is recorded and must stay empty.
import { test, expect } from "@playwright/test";
import fs from "node:fs";
import { chooseMode } from "./workspaceMode.js";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
const SUMMARY = {
  id: "s1", title: "Tóm tắt: Hệ điều hành", sources: ["tai-lieu-1"], created_at: "2026-11-01T00:00:00Z",
  overview: "Hệ điều hành quản lý tiến trình và bộ nhớ.",
  sections: [{ id: "a", title: "Tiến trình", summary: "Mỗi tiến trình có không gian địa chỉ riêng.", key_points: ["Lập lịch", "Ngữ cảnh"] }],
};
const DOCS = [{ document_id: "doc-1", source_stem: "tai-lieu-1", title: "Hệ điều hành.pdf", status: "ready" }];

async function openSummary(page, { width = 1440, docs = DOCS } = {}) {
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => {
    localStorage.setItem("memvid-token", "fixture-token");
    // The first-visit mode hint floats over the workspace; mode-hint.spec.js covers it.
    localStorage.setItem("studymap.hint.modes.v1", "1");
  });
  const writes = [];
  await page.route(/localhost:8080\//, (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (req.method() !== "GET") writes.push(`${req.method()} ${p}`);
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "u1@example.test", display_name: "u1", provider: "local" } }));
    if (p === "/list-indexed") return route.fulfill(json({ sources: [{ video: "tai-lieu-1", video_stem: "tai-lieu-1", filename: "Hệ điều hành.pdf", status: "index_ready" }] }));
    if (p === "/api/documents") return route.fulfill(json({ documents: docs }));
    if (p === "/summaries") return route.fulfill(json({ summaries: [SUMMARY] }));
    if (p === "/mindmaps") return route.fulfill(json({ mindmaps: [] }));
    return route.fulfill(json({}));
  });
  await page.goto("/app?source=tai-lieu-1&tab=summary");
  await page.getByRole("combobox", { name: "Chọn tóm tắt" }).first().selectOption("s1");
  await expect(page.getByRole("button", { name: "Lưu vào ghi chú" })).toBeVisible();
  return writes;
}

const status = (page) => page.locator("[data-summary-action-status]");

test("TXT download is UTF-8 with a BOM, keeps Vietnamese text and is named after the summary", async ({ page }) => {
  const writes = await openSummary(page);
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "Tải TXT" }).click();
  const download = await waiting;
  expect(download.suggestedFilename()).toBe("Tóm tắt - Tóm tắt- Hệ điều hành.txt");
  const bytes = fs.readFileSync(await download.path());
  expect([...bytes.subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
  const text = bytes.subarray(3).toString("utf8");
  for (const part of ["Tóm tắt: Hệ điều hành", "Hệ điều hành quản lý tiến trình và bộ nhớ.", "Tiến trình", "- Lập lịch"]) expect(text).toContain(part);
  await expect(status(page)).toHaveText("Đã tạo tệp Tóm tắt - Tóm tắt- Hệ điều hành.txt.");
  expect(writes).toEqual([]);
});

test("save to note appends to the document's note, which Notes shows and keeps after reload", async ({ page }) => {
  await page.addInitScript(() => {
    if (!localStorage.getItem("studymap.notes.v1:u1:doc-1")) localStorage.setItem("studymap.notes.v1:u1:doc-1", JSON.stringify({ text: "ghi chú có sẵn", savedAt: "2026-11-01T00:00:00Z" }));
  });
  const writes = await openSummary(page);
  await page.getByRole("button", { name: "Lưu vào ghi chú" }).click();
  await expect(status(page)).toHaveText("Đã thêm tóm tắt vào cuối ghi chú của “Hệ điều hành.pdf” trên trình duyệt này.");
  await chooseMode(page, "Ghi chú");
  const note = page.getByRole("textbox", { name: "Ghi chú cho Hệ điều hành.pdf" });
  await expect(note).toHaveValue(/^ghi chú có sẵn\n\n\[Tóm tắt thêm lúc .+\]\nTóm tắt: Hệ điều hành\n/);
  await page.reload();
  await chooseMode(page, "Ghi chú");
  await expect(note).toHaveValue(/^ghi chú có sẵn\n\n\[Tóm tắt thêm lúc .+\]\nTóm tắt: Hệ điều hành\n[\s\S]*- Ngữ cảnh/);
  expect(writes).toEqual([]);
});

// Clipboard permissions differ per engine (Playwright grants clipboard-read only in Chromium), so the
// page's writeText is recorded here; the real clipboard is the browser's job, the text is ours.
test("copy hands the summary text to the clipboard and says so", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: (t) => { window.__copied = t; return Promise.resolve(); } },
    });
  });
  await openSummary(page);
  await page.getByRole("button", { name: "Sao chép" }).click();
  await expect(status(page)).toHaveText("Đã sao chép tóm tắt.");
  const copied = await page.evaluate(() => window.__copied);
  expect(copied.startsWith("Tóm tắt: Hệ điều hành\n")).toBe(true);
  expect(copied).toContain("Mỗi tiến trình có không gian địa chỉ riêng.");
});

test("390px: the three actions fit without horizontal scrolling and are reachable by keyboard", async ({ page }) => {
  await openSummary(page, { width: 390 });
  for (const name of ["Sao chép", "Lưu vào ghi chú", "Tải TXT"]) {
    const box = await page.getByRole("button", { name }).boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    expect(box.height).toBeGreaterThanOrEqual(40);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Sao chép" }).focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Lưu vào ghi chú" })).toBeFocused();
});

test("390px: the picker for a source shared by two documents fits, takes focus, and saves only the chosen one", async ({ page }) => {
  const long = "Giáo trình hệ điều hành hiện đại, ấn bản có chú thích đầy đủ cho sinh viên năm hai";
  const docs = [
    { document_id: "doc-1", source_stem: "tai-lieu-1", title: `${long} (A).pdf`, status: "ready" },
    { document_id: "doc-2", source_stem: "tai-lieu-1", title: `${long} (B).pdf`, status: "ready" },
  ];
  await openSummary(page, { width: 390, docs });
  await page.getByRole("button", { name: "Lưu vào ghi chú" }).click();
  const picker = page.getByRole("combobox", { name: "Tài liệu nhận ghi chú" });
  await expect(picker).toBeFocused();
  const box = await picker.boundingBox();
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await picker.selectOption("doc-2");
  await page.getByRole("button", { name: "Lưu", exact: true }).click();
  await expect(page.getByRole("button", { name: "Lưu vào ghi chú" })).toBeFocused();
  const stored = await page.evaluate(() => [localStorage.getItem("studymap.notes.v1:u1:doc-1"), localStorage.getItem("studymap.notes.v1:u1:doc-2")]);
  expect(stored[0]).toBeNull();
  expect(JSON.parse(stored[1]).text).toContain("Tóm tắt: Hệ điều hành");
});
