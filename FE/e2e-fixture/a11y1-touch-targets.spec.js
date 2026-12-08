// A11Y-1 (V9.6): controls outside the global header meet the spec 02 target floor: 40px with a
// mouse, 44px at phone width. Each control is named; inline text links are exempt (WCAG 2.5.8).
// Real app on the Vite dev server, API mocked at the network layer.
import { test, expect } from "@playwright/test";

const json = (b) => ({ status: 200, contentType: "application/json", body: JSON.stringify(b) });
const READY_AI = { index: "ready", extraction: "ready", embedding: "ready", chat_ready: "ready" };
const DOC = {
  document_id: "d1", source_stem: "kt", title: "Kinh tế vi mô.pdf", display_name: "Kinh tế vi mô", status: "completed",
  ingest_status: "index_ready", created_at: new Date().toISOString(), last_opened_at: new Date().toISOString(),
  last_workspace: "quiz", collection_id: "c1", tags: [],
  ai: { ...READY_AI, summary: { state: "ready" }, mindmap: { state: "ready" }, studymap: { state: "ready" }, quiz: { ready: true, count: 1 }, review: { ready: false } },
};
const SOURCES = ["Kinh tế vi mô.pdf", "Triết học.docx"].map((filename, i) => ({ video: `doc${i}`, video_stem: `doc${i}`, filename, num_chunks: 10, status: "ready" }));

async function open(page, url, width) {
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => {
    localStorage.setItem("memvid-token", "fixture-token");
    localStorage.setItem("memvid-theme", "light");
  });
  await page.route(/localhost:8080\//, (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "qa@example.test", display_name: "QA", provider: "local" } }));
    if (p === "/api/documents" || p === "/api/library") return route.fulfill(json({ documents: [DOC], collections: [{ collection_id: "c1", name: "Học kỳ 1", color: "accent" }] }));
    if (p === "/list-indexed") return route.fulfill(json({ sources: SOURCES }));
    if (p === "/mindmaps") return route.fulfill(json({ mindmaps: [] }));
    if (p === "/summaries") return route.fulfill(json({ summaries: [] }));
    return route.fulfill(json({}));
  });
  await page.goto(url);
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
}

async function expectFloor(locator, floor) {
  await expect(locator).toBeVisible();
  // Raw size, not rounded: 39.6 must fail. 0.01px absorbs float noise (Firefox reports a 44px box
  // as 43.99999237).
  const box = await locator.boundingBox();
  expect.soft(box.height, `height of ${locator}`).toBeGreaterThanOrEqual(floor - 0.01);
  expect.soft(box.width, `width of ${locator}`).toBeGreaterThanOrEqual(floor - 0.01);
}

const LIBRARY = {
  wide: (p) => [
    p.getByRole("button", { name: "Tạo bộ sưu tập" }),
    p.getByRole("button", { name: "Sửa Học kỳ 1" }),
    p.getByRole("button", { name: /^Học kỳ 1/ }),
    p.getByRole("group", { name: "Xem tài liệu" }).getByRole("button", { name: /^Tất cả/ }),
    p.getByRole("button", { name: "Tuỳ chọn tài liệu" }),
    p.getByRole("button", { name: /^Lọc/ }),
    p.getByRole("button", { name: /^Xem gọn/ }),
    p.getByRole("link", { name: "Tổng quan" }).first(),
  ],
  narrow: (p) => [
    p.getByRole("combobox").first(),
    p.getByRole("button", { name: "Tuỳ chọn tài liệu" }),
    p.getByRole("button", { name: /^Lọc/ }),
    p.getByRole("button", { name: /^Xem gọn/ }),
    p.getByRole("link", { name: "Tổng quan" }).first(),
  ],
};
const WORKSPACE = {
  wide: (p) => [
    p.getByRole("button", { name: "Thu gọn cột" }),
    p.getByRole("button", { name: "Mở bộ lọc nâng cao" }),
    p.getByRole("button", { name: "Tuỳ chọn", exact: true }).first(),
    p.getByRole("button", { name: "Đổi tên cuộc trò chuyện" }),
  ],
  // At 1024 and below the source column is a drawer, so only the conversation header is on screen.
  narrow: (p) => [p.getByRole("button", { name: "Đổi tên cuộc trò chuyện" })],
};

for (const [width, floor, lib, ws] of [[1440, 40, "wide", "wide"], [1024, 40, "wide", "narrow"], [390, 44, "narrow", "narrow"], [320, 44, "narrow", "narrow"]]) {
  test(`${width}px Library controls are at least ${floor}px`, async ({ page }) => {
    await open(page, "/app/study", width);
    await expect(page.getByRole("heading", { level: 1, name: "Thư viện của bạn" })).toBeVisible();
    for (const c of LIBRARY[lib](page)) await expectFloor(c, floor);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  });
  test(`${width}px Workspace controls are at least ${floor}px`, async ({ page }) => {
    await open(page, "/app", width);
    for (const c of WORKSPACE[ws](page)) await expectFloor(c, floor);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  });
}

// Codex V9.6 #263 P2: a touch laptop or landscape tablet (coarse pointer, wide screen) gets the
// 44px floor too. hasTouch makes (pointer: coarse) match in Chromium, Firefox and WebKit.
test.describe("coarse pointer", () => {
  test.use({ hasTouch: true });
  for (const [width, lib, ws] of [[1440, "wide", "wide"], [1024, "wide", "narrow"]]) {
    test(`${width}px touch: Library and Workspace controls are at least 44px`, async ({ page }) => {
      await open(page, "/app/study", width);
      expect(await page.evaluate(() => matchMedia("(pointer: coarse)").matches)).toBe(true);
      await expect(page.getByRole("heading", { level: 1, name: "Thư viện của bạn" })).toBeVisible();
      for (const c of LIBRARY[lib](page)) await expectFloor(c, 44);
      await open(page, "/app", width);
      for (const c of WORKSPACE[ws](page)) await expectFloor(c, 44);
    });
  }
});
