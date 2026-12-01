// ZOOM-1: set the canvas zoom for a fixture spec. Shared so every spec drives zoom the same way.
import { expect } from "@playwright/test";

export async function openMindAndZoom(page, value) {
  await expect.poll(() => page.evaluate(() => Boolean(window.__STUDYMAP_FIXTURE__?.mind))).toBe(true);
  await page.evaluate((v) => window.__STUDYMAP_FIXTURE__.mind.scale(v), value);
  await expect.poll(() => page.evaluate(() => window.__STUDYMAP_FIXTURE__.mind.scaleVal)).toBeCloseTo(value, 5);
}
