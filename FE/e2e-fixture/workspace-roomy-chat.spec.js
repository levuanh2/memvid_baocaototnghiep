// Workspace chat room (owner, 2026-12-09): from 1024px the app sidebar is a 96px rail in the
// workspace so the chat is not squeezed between the sidebar and the source panel. Checks the
// rail width, the chat and composer widths, and that every rail link keeps its name.
import { test, expect } from "@playwright/test";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
const SOURCE = { video: "tai-lieu-1", video_stem: "tai-lieu-1", filename: "Giáo trình Hệ điều hành.pdf", status: "index_ready" };

async function open(page, width) {
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => { localStorage.setItem("memvid-token", "fixture-token"); });
  await page.route(/localhost:8080\//, (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "qa@example.test", display_name: "QA", provider: "local" } }));
    if (p === "/list-indexed") return route.fulfill(json({ sources: [SOURCE] }));
    return route.fulfill(json({}));
  });
  await page.goto("/app?source=tai-lieu-1");
  await expect(page.locator("main#main-content")).toBeVisible();
}

const width = (loc) => loc.evaluate((el) => Math.round(el.getBoundingClientRect().width));

// Before: 919px / 700px of chat, composer 612px at both widths.
for (const [vw, minChat, minComposer] of [[1440, 1000, 680], [1024, 800, 600]]) {
  test(`${vw}px: rail sidebar leaves the chat room`, async ({ page }) => {
    await open(page, vw);
    const rail = page.locator("aside.app-sidebar");
    expect(await width(rail)).toBe(96);
    expect(await width(page.locator("main#main-content"))).toBeGreaterThanOrEqual(minChat);
    expect(await width(page.locator("main textarea:visible").last())).toBeGreaterThanOrEqual(minComposer);
    await expect(rail.locator(".app-sidebar__wordmark")).toBeVisible();
    for (const name of ["Tổng quan", "Thư viện", "Không gian học", "Luyện tập", "Ôn tập", "Tiến độ", "Thông báo", "Cài đặt"]) {
      await expect(rail.getByRole("link", { name, exact: true })).toBeVisible();
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}
