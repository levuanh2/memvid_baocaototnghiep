import { expect, test } from "@playwright/test";
import { artifactDir } from "../playwright.output.js";
import fs from "node:fs";
import path from "node:path";
import { openMindAndZoom } from "./mindmapZoom.js";

const OUT = artifactDir("post-pr77-exact-selection");
fs.mkdirSync(OUT, { recursive: true });
const CHILDREN = ["A", "B", "C", "D"];
const marker = (id) => `me-export-check[data-node-id="${id}"]`;

async function openSelection(page) {
  await page.goto("/fixture-harness.html?map=post-pr77");
  await openMindAndZoom(page, 0.69);
  await expect(page.locator(".mm-floating-toolbar button").nth(1)).toContainText("69%");
  await page.getByRole("button", { name: "Xuất sơ đồ" }).click();
  await page.locator('input[name="mm-export-scope"][value="selected_branches"]').check();
  await page.locator(".export-inline-action").click();
  await expect(page.locator(marker("A"))).toBeVisible();
}

async function selectPair(page, pair, keyboard) {
  for (const id of pair) {
    const item = page.locator(marker(id));
    if (keyboard) {
      await item.focus();
      await item.press("Space");
    } else {
      await item.locator(".mm-export-check__dot").click();
    }
  }
  for (const id of ["ROOT", "P", ...CHILDREN]) {
    await expect(page.locator(marker(id))).toHaveAttribute("aria-checked", String(pair.includes(id)));
  }
}

async function exportSvg(page, pair, index) {
  await page.locator(".mm-selection-bar").getByRole("button", { name: "Tiếp tục" }).click();
  const dialog = page.locator('[role="dialog"]');
  await expect(dialog.locator('input[name="mm-export-scope"]:checked')).toHaveValue("selected_branches");
  await expect(dialog).toContainText("2 node đã tick");
  await expect(dialog).toContainText("2 node đã chọn · 1 node cha tự thêm · 3 node được xuất");
  if (index % 2 === 0) await page.getByRole("button", { name: "Ảnh PNG" }).click();
  await page.locator('input[name="mm-export-format"][value="svg"]').check();
  await expect(dialog.locator(".export-footer__summary")).toContainText("2 node đã chọn · 1 node cha tự thêm · 3 node được xuất");
  await expect(dialog.locator('[aria-label="Tóm tắt cấu hình xuất"]')).toContainText("3 node");
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "Xuất SVG" }).click();
  const download = await waiting;
  const target = path.join(OUT, `pair-${pair.join("-")}.svg`);
  await download.saveAs(target);
  const raw = fs.readFileSync(target, "utf8");
  const ids = [...raw.matchAll(/data-nodeid="me([^" ]+)"/g)].map((match) => match[1]).sort();
  expect(ids).toEqual(["P", ...pair].sort());
  expect(raw).toContain("viewBox=");
}

// One test per pair (TIMING-1): the six pairs ran in one 45 s test and took 43-44 s on WebKit.
// Each pair already started from a fresh page; splitting keeps every step and assertion.
const PAIRS = [];
for (let i = 0; i < CHILDREN.length; i += 1) for (let j = i + 1; j < CHILDREN.length; j += 1) PAIRS.push([CHILDREN[i], CHILDREN[j]]);
PAIRS.forEach((pair, index) => {
  const via = `${index % 2 === 1 ? "Space" : "mouse"}${index === 1 || index === 5 ? " after cache reload" : ""}`;
  test(`two-child pair ${pair.join("+")} stays exact at 69% (${via})`, async ({ page }) => {
    await openSelection(page);
    if (index === 1 || index === 5) {
      await page.reload({ waitUntil: "networkidle" });
      await openMindAndZoom(page, 0.69);
      await page.getByRole("button", { name: "Xuất sơ đồ" }).click();
      await page.locator('input[value="selected_branches"]').check();
      await page.locator(".export-inline-action").click();
    }
    await selectPair(page, pair, index % 2 === 1);
    await exportSvg(page, pair, index);
  });
});

test("checking then unchecking parent never selects descendants", async ({ page }) => {
  await openSelection(page);
  await page.locator(marker("P")).focus();
  await page.locator(marker("P")).press("Space");
  await expect(page.locator(marker("P"))).toHaveAttribute("aria-checked", "true");
  for (const id of CHILDREN) await expect(page.locator(marker(id))).toHaveAttribute("aria-checked", "false");
  await page.locator(marker("P")).press("Space");
  for (const id of ["ROOT", "P", ...CHILDREN]) await expect(page.locator(marker(id))).toHaveAttribute("aria-checked", "false");
});

test("real Chromium offscreen Mind Elixir topics expose complete identity", async ({ page }) => {
  await openSelection(page);
  await selectPair(page, ["B", "C"], false);
  await page.evaluate(() => {
    window.__OFFSCREEN_IDENTITY_SAMPLES__ = [];
    window.__OFFSCREEN_IDENTITY_TIMER__ = window.setInterval(() => {
      const topics = [...document.querySelectorAll(".mm-export-offscreen me-tpc")];
      if (!topics.length) return;
      window.__OFFSCREEN_IDENTITY_SAMPLES__.push(topics.map((topic) => ({
        nodeObjId: topic.nodeObj?.id || null,
        dataNodeId: topic.getAttribute("data-node-id"),
        dataNodeid: topic.getAttribute("data-nodeid"),
      })));
    }, 1);
  });

  await exportSvg(page, ["B", "C"], 1);
  const samples = await page.evaluate(() => {
    window.clearInterval(window.__OFFSCREEN_IDENTITY_TIMER__);
    return window.__OFFSCREEN_IDENTITY_SAMPLES__;
  });
  const complete = samples.find((sample) => sample.length === 3 && sample.every((topic) => topic.nodeObjId));
  expect(complete).toBeTruthy();
  expect(complete.map((topic) => topic.nodeObjId).sort()).toEqual(["B", "C", "P"]);
  expect(complete.every((topic) => topic.dataNodeid === `me${topic.nodeObjId}`)).toBe(true);
});
