// ZOOM-1 regression. MindElixirView exposes the mind instance (registerMindInstance) before its
// initial fit poll runs; the poll's first validated tick calls mind.scaleFit() and only then sets
// data-mindmap-render-state="ready". A spec that zooms as soon as `mind` exists is overwritten when
// that fit lands later, which on a loaded WebKit host happened in 1-3% of page loads
// (post-pr77-exact-selection.spec.js:58). Here the canvas container is kept at 0x0 until 800 ms
// after `mind` is exposed, so the fit always lands after an early zoom: deterministic, not timed.
import { test, expect } from "@playwright/test";
import { openMindAndZoom } from "./mindmapZoom.js";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    const hold = document.createElement("style");
    hold.textContent = ".me-container { display: none !important; }";
    document.addEventListener("DOMContentLoaded", () => document.head.append(hold));
    let fixture;
    Object.defineProperty(window, "__STUDYMAP_FIXTURE__", {
      configurable: true,
      get: () => fixture,
      set: (value) => {
        fixture = value;
        if (value?.mind && !window.__zoomHoldTimer) window.__zoomHoldTimer = setTimeout(() => hold.remove(), 800);
      },
    });
  });
});

for (const map of ["post-pr77", "exact-v3", null]) {
  test(`a zoom set before the canvas is ready survives the initial fit (${map ?? "default map"})`, async ({ page }) => {
    await page.goto(map ? `/fixture-harness.html?map=${map}` : "/fixture-harness.html");
    await openMindAndZoom(page, 0.69);
    await expect(page.locator("[data-mindmap-render-state]")).toHaveAttribute("data-mindmap-render-state", "ready");
    await expect.poll(() => page.evaluate(() => window.__STUDYMAP_FIXTURE__.mind.scaleVal)).toBeCloseTo(0.69, 5);
    await expect(page.locator(".mm-floating-toolbar button").nth(1)).toContainText("69%");
  });
}
