// V93-F4 (P1/P13): Appearance on the account page, real app (Vite dev server, API mocked, fake
// user). Theme previews with a pressed state, a motion choice saved in this browser that also
// follows the OS setting, nothing sent to the server.
import { test, expect } from "@playwright/test";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

async function openProfile(page, { width = 1440, theme = "light", reducedMotion = "no-preference" } = {}) {
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ reducedMotion });
  await page.addInitScript((t) => {
    localStorage.setItem("memvid-token", "fixture-token");
    if (!localStorage.getItem("memvid-theme")) localStorage.setItem("memvid-theme", t);
  }, theme);
  const writes = [];
  await page.route(/localhost:8080\//, (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (req.method() !== "GET") writes.push(`${req.method()} ${p}`);
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "u1@example.test", display_name: "Người học", provider: "local" } }));
    if (p === "/usage/me") return route.fulfill(json({ plan: "free", used: 0, reserved: 0, limit: 10000, remaining: 10000, percentage: 0, breakdown: {} }));
    return route.fulfill(json({}));
  });
  await page.goto("/app/profile");
  await page.getByRole("tab", { name: "Giao diện" }).click();
  await expect(page.getByRole("heading", { name: "Giao diện" })).toBeVisible();
  return writes;
}
const theme = (page) => page.getByRole("radiogroup", { name: "Màu nền" });
const motion = (page) => page.getByRole("radiogroup", { name: "Chuyển động" });

test("theme previews: pressed state follows the choice, the app switches, and it survives reload", async ({ page }) => {
  const writes = await openProfile(page);
  await expect(theme(page).getByRole("radio", { name: /Nền sáng/ })).toHaveAttribute("aria-checked", "true");
  await theme(page).getByRole("radio", { name: /Nền tối/ }).click();
  await expect(theme(page).getByRole("radio", { name: /Nền tối/ })).toHaveAttribute("aria-checked", "true");
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(theme(page).getByRole("radio", { name: /Nền tối/ })).toHaveAttribute("aria-checked", "true");
  expect(writes).toEqual([]);
});

test("motion: 'Giảm chuyển động' stops transitions, is kept after reload, and arrows move the choice", async ({ page }) => {
  await openProfile(page);
  await expect(page.locator("html")).toHaveAttribute("data-motion", "full");
  const system = motion(page).getByRole("radio", { name: /Theo hệ thống/ });
  await system.focus();
  await page.keyboard.press("ArrowRight");
  await expect(motion(page).getByRole("radio", { name: /Giảm chuyển động/ })).toHaveAttribute("aria-checked", "true");
  await expect(motion(page).getByRole("radio", { name: /Giảm chuyển động/ })).toBeFocused();
  await expect(page.locator("html")).toHaveAttribute("data-motion", "reduce");
  const duration = await page.evaluate(() => getComputedStyle(document.querySelector(".appearance-option")).transitionDuration);
  expect(parseFloat(duration)).toBeLessThan(0.001);
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-motion", "reduce");
});

test("motion follows the OS setting while 'Theo hệ thống' is chosen", async ({ page }) => {
  await openProfile(page, { reducedMotion: "reduce" });
  await expect(motion(page).getByRole("radio", { name: /Theo hệ thống/ })).toHaveAttribute("aria-checked", "true");
  await expect(page.locator("html")).toHaveAttribute("data-motion", "reduce");
  await expect(motion(page)).toContainText("Thiết bị đang yêu cầu giảm chuyển động");
});

test("390px: the section fits without horizontal scrolling and says it is stored in this browser only", async ({ page }) => {
  await openProfile(page, { width: 390 });
  await expect(page.getByText("Chỉ lưu trên trình duyệt này, không đồng bộ sang thiết bị khác.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  for (const r of await page.getByRole("radio").all()) {
    const box = await r.boundingBox();
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    expect(box.height).toBeGreaterThanOrEqual(44);
  }
});

test("a saved 'Giảm chuyển động' is on the page before the app renders (#232 review P2)", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("studymap.motion.v1", "reduce");
    // Record data-motion the moment the app's root element first gets content.
    new MutationObserver((_, obs) => {
      const root = document.getElementById("root");
      if (root && root.childElementCount && window.__motionAtFirstRender === undefined) {
        window.__motionAtFirstRender = document.documentElement.dataset.motion ?? null;
        obs.disconnect();
      }
    }).observe(document, { childList: true, subtree: true });
  });
  await openProfile(page);
  expect(await page.evaluate(() => window.__motionAtFirstRender)).toBe("reduce");
});
