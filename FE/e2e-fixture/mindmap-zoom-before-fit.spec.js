// ZOOM-1 regression. MindElixirView exposes the mind instance (registerMindInstance) before its
// initial fit poll runs; the poll's first validated tick calls mind.scaleFit() and only then sets
// data-mindmap-render-state="ready". A spec that zooms as soon as `mind` exists is overwritten when
// that fit lands later, which on a loaded WebKit host happened in 1-3% of page loads
// (post-pr77-exact-selection.spec.js:58). Here the canvas container is kept at 0x0, so no fit can
// run, until the first mind.scale() call has completed: a zoom issued before "ready" is then
// followed by the fit. A spec that waits for "ready" never scales while held, so a timer releases
// the hold 800 ms after `mind` is exposed; an old-style zoom later than that would escape the hold.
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
        const mind = value?.mind;
        if (!mind || window.__zoomHoldTimer) return;
        window.__zoomHoldTimer = setTimeout(() => hold.remove(), 800);
        const scale = mind.scale;
        mind.scale = function (...args) {
          const result = scale.apply(this, args);
          hold.remove();
          return result;
        };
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
