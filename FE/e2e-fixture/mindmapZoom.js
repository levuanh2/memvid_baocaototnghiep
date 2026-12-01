// ZOOM-1: set the canvas zoom for a fixture spec. Shared so every spec drives zoom the same way.
import { expect } from "@playwright/test";

// The mind instance is exposed before MindElixirView's initial fit poll runs, and that poll's first
// validated tick calls mind.scaleFit() just before it sets data-mindmap-render-state="ready". A zoom
// set earlier is overwritten (ZOOM-1), so wait for "ready" first: no fit runs after it.
// Call it right after page.goto/page.reload only: "ready" is not scoped to a map id, so after an
// in-place map switch it can still be the previous map's until the new map's effect runs.
export async function openMindAndZoom(page, value) {
  await expect(page.locator("[data-mindmap-render-state]")).toHaveAttribute("data-mindmap-render-state", "ready");
  await page.evaluate((v) => window.__STUDYMAP_FIXTURE__.mind.scale(v), value);
  await expect.poll(() => page.evaluate(() => window.__STUDYMAP_FIXTURE__.mind.scaleVal)).toBeCloseTo(value, 5);
}
