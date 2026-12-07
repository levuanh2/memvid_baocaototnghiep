import { test, expect } from "@playwright/test";
import { registerAndEnterApp } from "./fixtures.js";
import { MODE_SELECT, chooseMode, waitForModeControl } from "../e2e-fixture/workspaceMode.js";

test.describe("workspace study-library navigation", () => {
  test("keeps the learning library reachable across desktop, keyboard, history, and mobile", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await registerAndEnterApp(page);

    // V7 (owner reference, 2026-12-07): from 1024px the library is the app sidebar's
    // "Thư viện" item; below 1024px the workspace header keeps its own library link.
    const home = page.getByRole("link", { name: "StudyMap — trang chủ" });
    const library = page.getByRole("navigation", { name: "Điều hướng chính" }).getByRole("link", { name: "Thư viện", exact: true });
    const phoneLibrary = page.getByRole("link", { name: "Thư viện học tập" });

    // Desktop has a visible, named destination — separate from Công cụ học.
    await expect(library).toBeVisible();
    await expect(page.getByRole("button", { name: "Mở công cụ học" })).toBeVisible();

    // The destination is reached by keyboard from the wordmark, a few stops in (brand,
    // personal space, Tổng quan, Thư viện).
    await home.focus();
    let reached = false;
    for (let i = 0; i < 4 && !reached; i += 1) {
      await page.keyboard.press("Tab");
      reached = await library.evaluate((el) => el === document.activeElement);
    }
    expect(reached, "Tab from the wordmark reaches Thư viện within 4 stops").toBe(true);

    // A real navigation round trip returns to the same workspace mode.
    const mindmapTab = page.locator('nav[role="tablist"] [role="tab"][title="Sơ đồ tư duy"]');
    await chooseMode(page, "Sơ đồ tư duy");
    await expect(mindmapTab).toHaveAttribute("aria-selected", "true");

    await library.click();
    await expect(page).toHaveURL(/\/app\/study$/);
    await expect(page.getByRole("heading", { level: 1, name: "Thư viện của bạn" })).toBeVisible();

    await page.goBack();
    await waitForModeControl(page);
    await expect(page.locator(MODE_SELECT)).toHaveValue("mindmap");
    await expect(mindmapTab).toHaveAttribute("aria-selected", "true");
    await expect(page.locator('nav[role="tablist"] [role="tab"]')).toHaveCount(5); // V9.3 P5a "Đọc nguồn" + P5b "Ghi chú"

    // Narrow screens retain a separate, hit-testable library entry point.
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(phoneLibrary).toBeVisible();
    const box = await phoneLibrary.boundingBox();
    expect(box).not.toBeNull();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    expect(box.width).toBeGreaterThanOrEqual(40);
    expect(box.height).toBeGreaterThanOrEqual(40);

    await phoneLibrary.click();
    await expect(page).toHaveURL(/\/app\/study$/);
  });
});
