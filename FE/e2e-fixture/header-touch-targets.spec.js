// V93-F7 (P3): touch widths (<=1024 px) give every visible header control at least 44x44 px;
// desktop keeps the owner-accepted 40 px floor. One header row, no overflow (real app, API mocked).
import { test, expect } from "@playwright/test";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

async function openApp(page, width) {
  await page.setViewportSize({ width, height: 860 });
  await page.addInitScript(() => {
    localStorage.setItem("memvid-token", "fixture-token");
    localStorage.setItem("studymap.hint.modes.v1", "1");
  });
  await page.route(/localhost:8080\//, (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "u1@example.test", display_name: "Người học", provider: "local" } }));
    if (p === "/list-indexed") return route.fulfill(json({ sources: [{ video: "tai-lieu-1", video_stem: "tai-lieu-1", filename: "Tài liệu 1.pdf", status: "index_ready" }] }));
    if (p === "/usage/me") return route.fulfill(json({ plan: "free", used: 1200, reserved: 0, limit: 10000, remaining: 8800, percentage: 12, breakdown: {} }));
    return route.fulfill(json({}));
  });
  await page.goto("/app?source=tai-lieu-1");
  await expect(page.locator("main#main-content")).toBeVisible();
}

// Visible, enabled interactive controls in the global header with their rendered size.
const headerControls = (page) => page.evaluate(() => {
  const header = document.querySelector("header");
  return [...header.querySelectorAll("button, a[href], select, input, [role='tab'], [role='button']")]
    .filter((el) => {
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && !el.disabled && !el.closest("[hidden]");
    })
    .map((el) => {
      const r = el.getBoundingClientRect();
      return { name: (el.getAttribute("aria-label") || el.textContent || el.tagName).trim().slice(0, 40), w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10 };
    });
});

for (const [width, floor] of [[320, 44], [360, 44], [375, 44], [390, 44], [412, 44], [768, 44], [1024, 44], [1280, 40], [1440, 40]]) {
  test(`${width}px: every visible header control is at least ${floor}x${floor} and the header has one row`, async ({ page }) => {
    await openApp(page, width);
    const controls = await headerControls(page);
    expect(controls.length).toBeGreaterThan(0);
    const small = controls.filter((c) => c.w < floor || c.h < floor);
    expect(small, `controls under ${floor}px at ${width}px`).toEqual([]);
    const overflow = await page.evaluate(() => { const h = document.querySelector("header"); return h.scrollWidth - h.clientWidth; });
    expect(overflow).toBeLessThanOrEqual(0);
  });
}
