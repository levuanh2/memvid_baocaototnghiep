// V93-F5 (P2/P14) on the real app (Vite dev server, API mocked, fake data only): a real 404 page,
// a safe not-found / no-access state for someone else's item, and one blocked-storage notice.
import { test, expect } from "@playwright/test";

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });
const SECRET_TITLE = "Tài liệu bí mật của người khác";

async function mockApi(page, { signedIn = true, notMine = [] } = {}) {
  await page.addInitScript((s) => {
    if (s) localStorage.setItem("memvid-token", "fixture-token");
    localStorage.setItem("studymap.hint.modes.v1", "1");
  }, signedIn);
  await page.route(/localhost:8080\//, (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === "/auth/me") return signedIn
      ? route.fulfill(json({ user: { id: "u1", email: "u1@example.test", display_name: "u1", provider: "local" } }))
      : route.fulfill(json({ detail: "unauthorized" }, 401));
    const hit = notMine.find(([prefix]) => p.startsWith(prefix));
    // The server never sends the other user's item; the body carries no title either way.
    if (hit) return route.fulfill(json({ detail: "not found" }, hit[1]));
    return route.fulfill(json({}));
  });
}

test("an unknown address shows the 404 page with a way back, not the landing page", async ({ page }) => {
  await mockApi(page, { signedIn: false });
  await page.goto("/khong-co-trang-nay");
  await expect(page.getByRole("heading", { level: 1, name: "Không tìm thấy trang này" })).toBeVisible();
  await expect(page).toHaveURL(/\/khong-co-trang-nay$/);
  await page.getByRole("link", { name: "Về trang chủ" }).click();
  await expect(page).toHaveURL(/\/$/);
});

for (const [label, path, prefix, status] of [
  ["someone else's document map (404)", "/app/study/map/doc-other", "/api/documents/doc-other", 404],
  ["someone else's quiz (403)", "/app/study/quiz/quiz-other", "/api/quizzes/quiz-other", 403],
  ["someone else's practice quiz (404)", "/app/study/practice/quiz-other", "/api/practice/quiz-other", 404],
  ["someone else's quiz setup document (403)", "/app/study/quiz/new?document=doc-other", "/api/documents/doc-other", 403],
]) {
  test(`${label}: not-found / no-access state, no retry, nothing about the item`, async ({ page }) => {
    await mockApi(page, { notMine: [[prefix, status], ["/api/study-maps", status], ["/api/documents/doc-other/study-maps", status]] });
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "Không mở được nội dung này" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Thử lại" })).toHaveCount(0);
    await expect(page.locator("main")).not.toContainText(SECRET_TITLE);
    await expect(page.getByRole("link", { name: /Về|Tài liệu/ }).first()).toBeVisible();
  });
}

test("blocked storage: one notice, it can be dismissed, and no error reaches the console", async ({ page }) => {
  const problems = [];
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  // WebKit reports the viewport meta's `interactive-widget` key as an unrecognised argument; that is
  // the browser describing index.html, not an exception from the app.
  const browserNoise = /Failed to load resource|Viewport argument key "interactive-widget"/;
  page.on("console", (m) => { if (m.type() === "error" && !browserNoise.test(m.text())) problems.push(`console: ${m.text()}`); });
  // mockApi first: its own init script writes storage, which must happen before the block.
  await mockApi(page);
  await page.addInitScript(() => {
    const real = Storage.prototype.setItem;
    Storage.prototype.setItem = function (k, v) {
      if (k === "memvid-token") return real.call(this, k, v);
      throw new DOMException("blocked", "SecurityError");
    };
  });
  await page.goto("/app");
  await expect(page.locator("main#main-content")).toBeVisible();
  await expect(page.locator("[data-storage-notice]")).toHaveCount(1);
  await expect(page.locator("[data-storage-notice]")).toContainText("chỉ giữ trong phiên này");
  await page.locator("[data-storage-notice]").getByRole("button", { name: "Đã hiểu" }).click();
  await expect(page.locator("[data-storage-notice]")).toHaveCount(0);
  expect(problems).toEqual([]);
});

// agy review of #233 (P1): the server answers 404 for a missing or foreign attempt AND for an
// owned attempt without a plan; only the second means "no plan yet".
test("someone else's review attempt: no-access state, not 'Lập kế hoạch ôn tập'", async ({ page }) => {
  await mockApi(page, { notMine: [] });
  await page.route(/localhost:8080\/api\/review-plans\/attempt-other/, (route) => route.fulfill(json({ error: "Attempt not found" }, 404)));
  await page.goto("/app/study/review/attempt-other");
  await expect(page.getByRole("heading", { name: "Không mở được nội dung này" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Lập kế hoạch ôn tập" })).toHaveCount(0);
});

test("an owned attempt with no plan yet still offers to make one", async ({ page }) => {
  await mockApi(page, { notMine: [] });
  await page.route(/localhost:8080\/api\/review-plans\/attempt-mine/, (route) => route.fulfill(json({ error: "Review plan not found" }, 404)));
  await page.goto("/app/study/review/attempt-mine");
  await expect(page.getByRole("button", { name: "Lập kế hoạch ôn tập" })).toBeVisible();
});

test("the blocked-storage notice also appears on a lazily loaded public page (login)", async ({ page }) => {
  await mockApi(page, { signedIn: false });
  await page.addInitScript(() => {
    Storage.prototype.setItem = function () { throw new DOMException("blocked", "SecurityError"); };
  });
  await page.goto("/login");
  await expect(page.locator("[data-storage-notice]")).toHaveCount(1);
});
