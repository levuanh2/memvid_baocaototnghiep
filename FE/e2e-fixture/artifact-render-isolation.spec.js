// FLAKY-2 (V9.3 final QA): export specs measure a downloaded artifact by rendering it in the page
// that still holds the app. `page.setContent` replaces the document but keeps the window, so the
// app's scripts, and Vite's dev-server client among them, keep running. On Firefox the client then
// reports "server connection lost", reconnects and reloads the fixture page, and a measurement taken
// after that reload reads the app's node instead of the artifact's (export-root-color-fidelity:98
// read backgroundColor "" 2 of 19 runs). Contract: an artifact is rendered in a fresh window.
import { test, expect } from "@playwright/test";
import { renderArtifact } from "./renderArtifact.js";

test("an artifact rendered after the app runs in a fresh window, without the app's scripts", async ({ page }) => {
  await page.goto("/fixture-harness.html");
  await expect(page.getByTestId("fixture-harness-root")).toBeVisible();
  expect(await page.evaluate(() => typeof window.__STUDYMAP_FIXTURE__)).toBe("object");

  await renderArtifact(page, '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>');

  expect(await page.evaluate(() => typeof window.__STUDYMAP_FIXTURE__), "the app's window is gone").toBe("undefined");
  await expect(page.locator("svg rect")).toHaveCount(1);
});
