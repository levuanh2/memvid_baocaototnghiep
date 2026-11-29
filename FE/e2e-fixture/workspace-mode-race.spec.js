// XB-5 (V9.3 final QA): the latest explicit workspace-mode choice wins. MainLayout mirrors the mode
// into `?tab=` and React Router commits that URL in a transition, so a late commit of an earlier
// choice used to snap the mode back (WebKit, ~1 run in 2). The deterministic red test is the Vitest
// MainLayout.modeUrlRace.test.jsx, which holds the router commit back; these run the same flows on
// the real app in every browser project. Vite dev server, API mocked, fake data only.
import { test, expect } from "@playwright/test";
import { MODE_SELECT, waitForModeControl } from "./workspaceMode.js";

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });
const STEM = "tai-lieu-1";
const SOURCE = { video: STEM, video_stem: STEM, filename: "Hệ điều hành.pdf", status: "index_ready", can_query: true };
const DOC = {
  document_id: "d1", source_stem: STEM, title: "Hệ điều hành.pdf", status: "completed",
  ingest_status: "index_ready", progress: 1, reading_minutes: 12, created_at: "2026-10-01T08:00:00Z",
  ai: { index: "ready", summary: { state: "ready" }, quiz: { ready: false }, review: {} },
};
const SUMMARY = {
  id: "s-new", title: "Tóm tắt mới", sources: [STEM], created_at: "2026-11-01T00:00:00Z",
  content: "## Ý mới\nNội dung vừa tạo.", summary: "Nội dung vừa tạo.",
};
const MAP = {
  id: "map-new", title: "Sơ đồ mới", schema_version: 2, sources: [STEM], relations: [], content_hash: "h1",
  nodes: [
    { id: "r", kind: "root", title: "Chủ đề", parent: null, order: 0 },
    { id: "a", kind: "section", title: "Nhánh A", parent: "r", order: 0 },
  ],
  generator: { pipeline: "fixture", model: "fixture", elapsed_sec: 0, degraded: false, missing: [] },
};
const ANSWER = {
  payload: {
    answer: "Tiến trình là một chương trình đang chạy [Nguồn: tai-lieu-1, đoạn 3].",
    sources: [STEM],
    chunks: [{ video_stem: STEM, chunk_id: 3, text: "Tiến trình là chương trình đang chạy.", page: 2 }],
  },
};
const LABEL = { chat: "Trò chuyện", reader: "Đọc nguồn", mindmap: "Sơ đồ tư duy", summary: "Tóm tắt", notes: "Ghi chú" };
const ALL = ["chat", "reader", "mindmap", "summary", "notes"];

// `hold` names generation endpoints whose answer waits until the test calls release[name]().
async function openWorkspace(page, { width, url = `/app?source=${STEM}`, hold = [] }) {
  const counts = {};
  const release = {};
  const gates = Object.fromEntries(hold.map((name) => [name, new Promise((r) => { release[name] = r; })]));
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => {
    localStorage.setItem("memvid-token", "fixture-token");
    localStorage.setItem("memvid.modeHint.v1", "999"); // the first-visit note is not under test
  });
  await page.route(/localhost:8080\//, async (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    counts[`${req.method()} ${p}`] = (counts[`${req.method()} ${p}`] || 0) + 1;
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "qa@example.test", display_name: "QA", provider: "local" } }));
    if (p === "/list-indexed") return route.fulfill(json({ sources: [SOURCE] }));
    if (p === "/api/documents" || p === "/api/library") return route.fulfill(json({ documents: [DOC], collections: [] }));
    if (p === "/api/documents/d1") return route.fulfill(json(DOC));
    if (p === "/generate-summary" && req.method() === "POST") {
      await gates.summary;
      return route.fulfill(json({ status: "done", result: SUMMARY }));
    }
    if (p === "/generate-mindmap" && req.method() === "POST") {
      await gates.mindmap;
      return route.fulfill(json({ status: "done", result: MAP }));
    }
    if (p === "/mindmaps/capability") return route.fulfill(json({ guided_mindmap_v3: false }));
    if (p === "/mindmaps") return route.fulfill(json({ mindmaps: [] }));
    if (p.startsWith("/mindmaps/")) return route.fulfill(json(MAP));
    if (p === "/summaries") return route.fulfill(json({ summaries: [] }));
    if (p === "/query" && req.method() === "POST") return route.fulfill(json({ job_id: "job-1" }));
    if (p === "/query-stream/job-1") {
      return route.fulfill({ status: 200, contentType: "text/event-stream", body: `data: ${JSON.stringify({ status: "done", result: ANSWER })}\n\n` });
    }
    return route.fulfill(json({}));
  });
  await page.goto(url);
  await waitForModeControl(page);
  return { counts, release };
}

// One user choice, without waiting for it to settle: the next choice can land inside the URL echo.
async function pick(page, mode) {
  const select = page.locator(MODE_SELECT);
  if (await select.isVisible()) await select.selectOption(mode);
  else await page.locator(`nav[role="tablist"] [role="tab"][title="${LABEL[mode]}"]`).click();
}

const frames = (page) => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

// The mode is `mode` in the control, in `?tab=`, and it stays so once the URL has settled.
async function expectMode(page, mode) {
  const tab = page.locator(`nav[role="tablist"] [role="tab"][title="${LABEL[mode]}"]`);
  await expect(tab).toHaveAttribute("aria-selected", "true");
  await expect.poll(() => page.evaluate(() => new URLSearchParams(location.search).get("tab") || "chat")).toBe(mode);
  await frames(page);
  await expect(tab).toHaveAttribute("aria-selected", "true");
  expect(await page.evaluate(() => new URLSearchParams(location.search).get("tab") || "chat")).toBe(mode);
  if (await page.locator(MODE_SELECT).isVisible()) await expect(page.locator(MODE_SELECT)).toHaveValue(mode);
}

for (const width of [390, 1600]) {
  test.describe(`${width}px (${width < 1600 ? "select" : "tabs"})`, () => {
    test("rapid switching across all five modes ends on the last choice; no history entries, no extra requests, other params and hash kept", async ({ page }) => {
      const { counts } = await openWorkspace(page, { width, url: `/app?source=${STEM}&keep=1#doan-3` });
      const historyLength = await page.evaluate(() => history.length);
      const before = { ...counts };
      for (const last of ALL) {
        for (const mode of [...ALL.filter((m) => m !== last), last]) await pick(page, mode);
        await expectMode(page, last);
      }
      const url = new URL(page.url());
      expect(url.searchParams.get("source")).toBe(STEM);
      expect(url.searchParams.get("keep")).toBe("1");
      expect(url.hash).toBe("#doan-3");
      expect(await page.evaluate(() => history.length)).toBe(historyLength);
      for (const key of Object.keys(counts)) {
        if (key.startsWith("POST ")) expect(counts[key], key).toBe(before[key] || 0);
      }
      expect(counts["GET /summaries"] || 0, "summary list reloads").toBe(before["GET /summaries"] || 0);
      expect(counts["GET /mindmaps"] || 0, "map list reloads").toBe(before["GET /mindmaps"] || 0);
    });

    test("Chat -> Reader -> Mindmap -> Notes keeps the last choice and the chat draft", async ({ page }) => {
      await openWorkspace(page, { width });
      const draft = "Bản nháp chưa gửi";
      await page.locator("main textarea:visible").first().fill(draft);
      for (const mode of ["reader", "mindmap", "notes"]) await pick(page, mode);
      await expectMode(page, "notes");
      await pick(page, "chat");
      await expectMode(page, "chat");
      await expect(page.locator("main textarea:visible").first()).toHaveValue(draft);
    });

    test("a citation opens the Reader, and a quick next choice is not undone", async ({ page }) => {
      await openWorkspace(page, { width });
      const historyLength = await page.evaluate(() => history.length);
      await page.locator("main textarea:visible").first().fill("Tiến trình là gì?");
      await page.getByRole("button", { name: "Gửi câu hỏi" }).click();
      // The follow-up suggestions appear once the answer has finished rendering.
      await expect(page.getByRole("group", { name: "Câu hỏi gợi ý" })).toBeVisible();
      // Keyboard activation: a pointer click on the chip can be lost to a re-mount on hover (CITE-1,
      // its own Draft PR). This test is about what happens after the Reader opens.
      await page.locator(".cite-chip").first().focus();
      await page.keyboard.press("Enter");
      await expectMode(page, "reader");
      expect(await page.evaluate(() => history.length), "opening a citation adds no history entry").toBe(historyLength);
      await pick(page, "mindmap");
      await expectMode(page, "mindmap");
    });

    test("Back/Forward between an in-app navigation and the user's choice, then reload", async ({ page }) => {
      await openWorkspace(page, { width });
      await pick(page, "mindmap");
      await expectMode(page, "mindmap");
      // An external navigation that stays on /app: the Command Palette's document action "Tóm tắt".
      await page.keyboard.press("Control+k");
      await page.getByRole("combobox", { name: "Tìm kiếm toàn cục" }).or(page.getByLabel("Tìm kiếm toàn cục")).first().fill("Hệ điều hành");
      await page.getByRole("button", { name: /^Tóm tắt$/ }).first().click();
      await expectMode(page, "summary");
      await page.goBack();
      await expectMode(page, "mindmap");
      await page.goForward();
      await expectMode(page, "summary");
      await pick(page, "notes");
      await expectMode(page, "notes");
      await page.reload();
      await waitForModeControl(page);
      await expectMode(page, "notes");
      // A round trip to the Study library comes back to the same mode.
      await page.goto("/app/study");
      await page.goBack();
      await waitForModeControl(page);
      await expectMode(page, "notes");
    });

    test("a summary that finishes during a manual switch opens once, and the next choice wins", async ({ page }) => {
      const { release } = await openWorkspace(page, { width, url: `/app?source=${STEM}&tab=summary`, hold: ["summary"] });
      await page.getByRole("button", { name: "Tạo tóm tắt" }).first().click();
      await pick(page, "notes");
      await expectMode(page, "notes");
      release.summary();
      await expectMode(page, "summary"); // the valid automatic switch on a fresh result
      await expect(page.getByText("Nội dung vừa tạo.").first()).toBeVisible();
      await pick(page, "reader");
      await expectMode(page, "reader");
    });

    test("a mind map that finishes during a manual switch opens once, and the next choice wins", async ({ page }) => {
      const { counts, release } = await openWorkspace(page, { width, url: `/app?source=${STEM}&tab=mindmap`, hold: ["mindmap"] });
      await page.locator("main").getByRole("button", { name: "Tạo sơ đồ tư duy" }).click();
      await expect.poll(() => counts["POST /generate-mindmap"] || 0).toBe(1); // the generation is in flight
      await pick(page, "chat");
      await expectMode(page, "chat");
      release.mindmap();
      await expectMode(page, "mindmap"); // the valid automatic switch on a fresh map, as for a summary
      await expect(page.getByText("Nhánh A").first()).toBeVisible();
      await pick(page, "summary");
      await pick(page, "reader");
      await expectMode(page, "reader");
    });
  });
}

test("resizing between the tabs and the select keeps one mode", async ({ page }) => {
  await openWorkspace(page, { width: 1600 });
  await pick(page, "mindmap");
  await expectMode(page, "mindmap");
  await page.setViewportSize({ width: 390, height: 900 });
  await expect(page.locator(MODE_SELECT)).toBeVisible();
  await expectMode(page, "mindmap");
  await pick(page, "summary");
  await page.setViewportSize({ width: 1600, height: 900 });
  await expect(page.locator(MODE_SELECT)).toBeHidden();
  await expectMode(page, "summary");
  await pick(page, "notes");
  await page.setViewportSize({ width: 390, height: 900 });
  await expectMode(page, "notes");
});
