import { test, expect } from "@playwright/test";
import { artifactDir } from "../playwright.output.js";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  openMapLibrary,
  registerAndEnterApp,
  selectAllSources,
  uploadSampleDocument,
} from "./fixtures.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PHASE = process.env.TOOLBAR_OCCLUSION_PHASE === "before" ? "before" : "after";
const OUT = artifactDir("mindmap-toolbar-occlusion");
const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900 },
  // 1280x720 is Playwright's "Desktop Chrome" default — critical-flows.spec.js
  // never calls setViewportSize, so its C1 regression test runs here. UX-ADJ-002's
  // fix must not re-break "Mở thư viện sơ đồ" at exactly this width.
  { name: "ci-default", width: 1280, height: 720 },
  { name: "tablet", width: 1024, height: 768 },
  { name: "tablet-edge", width: 768, height: 1024 },
  { name: "mobile", width: 390, height: 844 },
];
const CONTROLS = [".mm-map-selector__trigger", ".mm-appearance-trigger", ".mm-export-trigger", ".mm-overflow-trigger"];

async function apiSession(page) {
  const token = await page.evaluate(() => localStorage.getItem("memvid-token"));
  expect(token, "auth token stored after register").toBeTruthy();
  return {
    base: `http://127.0.0.1:${process.env.PORT || 8080}`,
    headers: { Authorization: `Bearer ${token}` },
  };
}

async function sourceStem(request, api) {
  let stem = null;
  await expect.poll(async () => {
    const response = await request.get(`${api.base}/list-indexed`, { headers: api.headers });
    const body = await response.json();
    stem = body.sources.find((source) => String(source.filename || "").includes("sample-doc"))?.video_stem || null;
    return stem;
  }, { timeout: 20_000 }).not.toBeNull();
  return stem;
}

async function seedMap(request, api, stem) {
  const response = await request.post(`${api.base}/generate-mindmap`, {
    headers: api.headers,
    data: {
      sources: [stem],
      source_ids: [stem],
      q: `toolbar occlusion ${Date.now()}`,
      force: false,
    },
  });
  expect(response.ok(), `seed POST /generate-mindmap -> ${response.status()}`).toBeTruthy();
  const queued = await response.json();
  if (queued.result?.id) return queued.result.id;

  let mapId = null;
  await expect.poll(async () => {
    const statusResponse = await request.get(`${api.base}/mindmap-status/${queued.job_id}`, { headers: api.headers });
    const body = await statusResponse.json();
    mapId = body.result?.id || null;
    return body.status;
  }, { timeout: 60_000, intervals: [250, 500, 1_000] }).toBe("done");
  return mapId;
}

async function hitTestToolbar(page) {
  return page.evaluate((selectors) => Object.fromEntries(selectors.map((selector) => {
    const control = document.querySelector(selector);
    const rect = control.getBoundingClientRect();
    const x = rect.left + rect.width / 2;
    const y = rect.top + rect.height / 2;
    const hit = document.elementFromPoint(x, y);
    return [selector, {
      center: { x, y },
      rect: { top: rect.top, right: rect.right, bottom: rect.bottom, left: rect.left },
      ownsCenter: Boolean(hit && (hit === control || control.contains(hit))),
      hit: hit ? `${hit.tagName}.${String(hit.className || "").trim().split(/\s+/).join(".")}` : null,
      interceptedByInspector: Boolean(hit?.closest(".mindmap-tools-overlay, .context-inspector-shell")),
    }];
  })), CONTROLS);
}

test("selected-node inspector never occludes Appearance, Export, or Overflow", async ({ page }) => {
  test.setTimeout(90_000);
  fs.mkdirSync(OUT, { recursive: true });

  await page.setViewportSize({ width: 1440, height: 900 });
  await registerAndEnterApp(page);
  await uploadSampleDocument(page);
  await selectAllSources(page);
  const api = await apiSession(page);
  const stem = await sourceStem(page.request, api);
  const mapId = await seedMap(page.request, api, stem);

  await page.goto("/app");
  const listbox = await openMapLibrary(page);
  await listbox.getByRole("option", { selected: true }).click();
  await expect(page.locator("me-tpc")).not.toHaveCount(0);
  // The deterministic backend is allowed to return a root-only map. Any
  // topic selection opens the same Knowledge Inspector, so select the first
  // real topic instead of assuming a child exists.
  await page.locator("me-tpc").first().click();
  await expect(page.locator("aside.mindmap-tools-overlay")).toBeVisible();

  const measurements = {};
  for (const viewport of VIEWPORTS) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    // Below 768px the same selected-node Inspector changes from the fixed
    // desktop overlay to the existing mobile bottom-sheet class. Pin the
    // breakpoint contract so a missing Inspector cannot masquerade as a
    // successful non-overlap result.
    const expectedInspector = viewport.width < 768
      ? page.locator("aside.context-inspector-shell")
      : page.locator("aside.mindmap-tools-overlay");
    const unexpectedInspector = viewport.width < 768
      ? page.locator("aside.mindmap-tools-overlay")
      : page.locator("aside.context-inspector-shell");
    await expect(expectedInspector).toBeVisible();
    await expect(unexpectedInspector).toHaveCount(0);
    measurements[viewport.name] = await hitTestToolbar(page);
    await page.screenshot({
      path: path.join(OUT, `${PHASE}-${viewport.name}-${viewport.width}x${viewport.height}.png`),
      fullPage: true,
    });
  }
  fs.writeFileSync(path.join(OUT, `${PHASE}-element-from-point.json`), JSON.stringify({ mapId, measurements }, null, 2));

  for (const [viewport, controls] of Object.entries(measurements)) {
    for (const [selector, proof] of Object.entries(controls)) {
      expect(proof.ownsCenter, `${viewport} ${selector}: center hit ${proof.hit}`).toBe(true);
      expect(proof.interceptedByInspector, `${viewport} ${selector}: Inspector intercepted center`).toBe(false);
    }
  }

  // Real clicks complement the hit-test proof: each control must still open
  // its own surface while the selected-node Inspector remains mounted.
  for (const viewport of VIEWPORTS) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });

    await page.locator(".mm-map-selector__trigger").click();
    await expect(page.getByRole("listbox", { name: "Chọn sơ đồ" }), `${viewport.name}: map library opens`).toBeVisible();
    await page.locator(".mm-map-selector__trigger").click();

    await page.locator(".mm-appearance-trigger").click();
    const appearanceDialog = page.getByRole("dialog", { name: "Giao diện" });
    await expect(appearanceDialog, `${viewport.name}: Appearance opens`).toBeVisible();
    await appearanceDialog.getByRole("button", { name: "Đóng hộp thoại" }).click();

    await page.locator(".mm-export-trigger").click();
    const exportDialog = page.getByRole("dialog", { name: "Xuất sơ đồ" });
    await expect(exportDialog, `${viewport.name}: Export opens`).toBeVisible();
    await exportDialog.getByRole("button", { name: "Đóng hộp thoại" }).click();

    await page.locator(".mm-overflow-trigger").click();
    await expect(page.locator(".mm-toolbar-menu"), `${viewport.name}: Overflow opens`).toBeVisible();
    await page.locator(".mm-overflow-trigger").click();
  }
});
