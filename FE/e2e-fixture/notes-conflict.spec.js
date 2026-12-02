// V93-F6 (P9): two tabs of the same browser on the same note (real app, API mocked, fake data).
// A save in one tab while the other has unsaved typing shows both versions; nothing is lost until
// the user picks; a tab with nothing unsaved just shows the newer text.
import { test, expect } from "@playwright/test";
import { chooseMode } from "./workspaceMode.js";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
const DOCS = [{ document_id: "doc-1", source_stem: "tai-lieu-1", title: "Tài liệu 1.pdf", status: "ready" }];
const KEY = "studymap.notes.v1:u1:doc-1";

async function openNotes(page) {
  await page.route(/localhost:8080\//, (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "u1@example.test", provider: "local" } }));
    if (p === "/list-indexed") return route.fulfill(json({ sources: [{ video: "tai-lieu-1", video_stem: "tai-lieu-1", filename: "Tài liệu 1.pdf", status: "index_ready" }] }));
    if (p === "/api/documents") return route.fulfill(json({ documents: DOCS }));
    return route.fulfill(json({}));
  });
  await page.goto("/app?source=tai-lieu-1");
  await chooseMode(page, "Ghi chú");
  const note = page.getByRole("textbox", { name: "Ghi chú cho Tài liệu 1.pdf" });
  await expect(note).toBeVisible();
  return note;
}

test.beforeEach(async ({ context }) => {
  await context.addInitScript(() => {
    localStorage.setItem("memvid-token", "fixture-token");
    localStorage.setItem("studymap.hint.modes.v1", "1");
  });
});

test("a tab with nothing unsaved shows the other tab's saved text", async ({ context }) => {
  const a = await context.newPage();
  const b = await context.newPage();
  const noteA = await openNotes(a);
  const noteB = await openNotes(b);
  await noteA.fill("viết ở tab A");
  await noteA.blur();
  await expect(noteB).toHaveValue("viết ở tab A");
  await expect(b.locator("[data-notes-conflict]")).toHaveCount(0);
});

test("unsaved typing in one tab and a save in the other: both kept, the user picks", async ({ context }) => {
  // The scenario needs B's typing to be still unsaved when A saves. B's autosave fires 600 ms after
  // typing, and three browser actions can take longer than that (WebKit under load: ~790 ms), so a
  // real clock let B save first and the conflict correctly opened in A instead. The context clock is
  // paused for that window: no timer in either tab fires until it resumes, however slow the browser.
  await context.clock.install();
  const a = await context.newPage();
  const b = await context.newPage();
  const noteA = await openNotes(a);
  const noteB = await openNotes(b);
  // B types but has not saved yet (autosave waits 600 ms); A saves at once (blur).
  await context.clock.pauseAt(Date.now() + 1000);
  await noteB.fill("bản của tab B");
  await noteA.fill("bản của tab A");
  await noteA.blur();
  const conflict = b.locator("[data-notes-conflict]");
  await expect(conflict).toContainText("bản của tab A");
  await expect(noteB).toHaveValue("bản của tab B");
  await noteB.blur(); // blur saves at once: B must still not overwrite while the conflict is open
  expect(JSON.parse(await b.evaluate((k) => localStorage.getItem(k), KEY)).text).toBe("bản của tab A");
  await context.clock.resume();

  await b.getByRole("button", { name: "Giữ cả hai" }).click();
  await expect(conflict).toHaveCount(0);
  const saved = JSON.parse(await b.evaluate((k) => localStorage.getItem(k), KEY)).text;
  expect(saved).toContain("bản của tab B");
  expect(saved).toContain("bản của tab A");
  await expect(noteA).toHaveValue(saved);
});
