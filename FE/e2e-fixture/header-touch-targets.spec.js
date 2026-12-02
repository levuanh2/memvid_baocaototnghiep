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

for (const [width, floor] of [[320, 44], [360, 44], [375, 44], [389, 44], [390, 44], [400, 44], [412, 44], [481, 44], [500, 44], [536, 44], [560, 44], [600, 44], [640, 44], [768, 44], [1024, 44], [1280, 40], [1440, 40]]) {
  test(`${width}px: every visible header control is at least ${floor}x${floor} and the header has one row`, async ({ page }) => {
    await openApp(page, width);
    const controls = await headerControls(page);
    expect(controls.length).toBeGreaterThan(0);
    const small = controls.filter((c) => c.w < floor || c.h < floor);
    expect(small, `controls under ${floor}px at ${width}px`).toEqual([]);
    const overflow = await page.evaluate(() => { const h = document.querySelector("header"); return h.scrollWidth - h.clientWidth; });
    expect(overflow).toBeLessThanOrEqual(0);
    // Above 340 px the bigger controls must not buy their size by touching the screen edges or
    // each other (side-agent review: gap 0 / padding 0 at 341-400 px passed the size check).
    if (width > 340) {
      const spacing = await page.evaluate(() => {
        const rects = [...document.querySelector("header").querySelectorAll("button, a[href], select")]
          .filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.height && getComputedStyle(e).visibility !== "hidden"; })
          .map((e) => e.getBoundingClientRect())
          .filter((r, i, all) => !all.some((o, j) => j !== i && o.left <= r.left && o.right >= r.right && o.top <= r.top && o.bottom >= r.bottom && (o.width > r.width || j < i)))
          .sort((a, b) => a.left - b.left);
        return {
          left: rects[0].left,
          right: innerWidth - Math.max(...rects.map((r) => r.right)),
          minGap: Math.min(...rects.slice(1).map((r, i) => r.left - rects[i].right)),
        };
      });
      expect(spacing.left, "space before the first header control").toBeGreaterThanOrEqual(4);
      expect(spacing.right, "space after the last header control").toBeGreaterThanOrEqual(4);
      expect(spacing.minGap, "smallest gap between header controls").toBeGreaterThanOrEqual(4);
    }
  });
}

for (const width of [360, 375, 389]) {
  test(`${width}px: the Library link moves into the tools menu and still opens the Library`, async ({ page }) => {
    await openApp(page, width);
    await expect(page.locator("header .study-library-link")).toBeHidden();
    await page.locator('header button[aria-label="Mở công cụ học"]').click();
    await page.getByRole("menuitem", { name: "Thư viện học tập" }).click();
    await expect(page).toHaveURL(/\/app\/study$/);
  });
}

for (const width of [390, 412]) {
  test(`${width}px: the Library link stays in the header and the tools menu does not repeat it`, async ({ page }) => {
    await openApp(page, width);
    await expect(page.locator("header .study-library-link")).toBeVisible();
    await page.locator('header button[aria-label="Mở công cụ học"]').click();
    await expect(page.getByRole("menuitem").first()).toBeVisible();
    await expect(page.getByRole("menuitem", { name: "Thư viện học tập" })).toHaveCount(0);
  });
}
