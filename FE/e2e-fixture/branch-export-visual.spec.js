// Visual QA for the export entry and branch-selection UX on the fixture harness (fake data only).
// Captures the states and records DOM measurements. Output goes to artifactDir("branch-export-ux") (FE/test-results/qa-artifacts/ by default).
import { test, expect } from "@playwright/test";
import { artifactDir } from "../playwright.output.js";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT = artifactDir("branch-export-ux");
fs.mkdirSync(OUT, { recursive: true });
const MAP_A_ID = "fixture-map-a";
const nodeSelector = (id) => `[data-nodeid="me${id}"]`;
const VIEWPORTS = [
  { w: 1440, h: 1024 }, { w: 1024, h: 768 }, { w: 390, h: 844 },
];
const RESULTS = {};

async function measure(page) {
  return page.evaluate(() => {
    const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(b.height)]; };
    const bar = document.querySelector(".mm-selection-bar");
    const legend = document.querySelector(".mm-legend");
    const barBtns = bar ? [...bar.querySelectorAll("button")].map((b) => { const x = b.getBoundingClientRect(); return [Math.round(x.width), Math.round(x.height)]; }) : [];
    const overlap = (a, b) => !!a && !!b && !(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top);
    const barRect = bar ? bar.getBoundingClientRect() : null;
    const legRect = legend ? legend.getBoundingClientRect() : null;
    const markers = [...document.querySelectorAll("me-export-check")].map((el) => {
      const dot = el.querySelector(".mm-export-check__dot");
      const d = dot ? dot.getBoundingClientRect() : null;
      const tpc = el.parentElement && el.parentElement.querySelector(":scope > me-tpc");
      const t = tpc ? tpc.getBoundingClientRect() : null;
      // Dot centre must sit on the topic's outer edge (left edge for left branches, right edge for right branches), within 3 screen px.
      const cx = d && t ? d.left + d.width / 2 : null;
      const edge = el.dataset.side === "left" ? (t ? t.left : null) : (t ? t.right : null);
      const sideOk = cx !== null && edge !== null && Math.abs(cx - edge) <= 3;
      return { side: el.dataset.side, sideOk, w: Math.round(el.getBoundingClientRect().width), h: Math.round(el.getBoundingClientRect().height), dotW: d ? Math.round(d.width) : null };
    });
    return {
      bar: r(bar), legend: r(legend), barOverlapsLegend: overlap(barRect, legRect),
      barButtonSizes: barBtns,
      markerCount: markers.length,
      markerSizes: [...new Set(markers.map((m) => `host${m.w}x${m.h}/dot${m.dotW}`))],
      markersSideOk: markers.filter((m) => m.sideOk).length,
      markersSideBad: markers.filter((m) => !m.sideOk).length,
      horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      invalidSvgPaths: [...document.querySelectorAll(".lines path, .subLines path")].filter((p) => /NaN|undefined|Infinity/.test(p.getAttribute("d") || "")).length,
      transform: document.querySelector(".map-canvas") ? document.querySelector(".map-canvas").style.transform : "",
    };
  });
}

for (const vp of VIEWPORTS) {
  for (const dark of [false, true]) {
    const tag = `${vp.w}x${vp.h}-${dark ? "dark" : "light"}`;
    test(`visual ${tag}`, async ({ page }) => {
      await page.setViewportSize({ width: vp.w, height: vp.h });
      await page.goto("/fixture-harness.html");
      await expect(page.getByTestId("fixture-harness-root")).toBeVisible();
      await expect(page.locator(nodeSelector(`${MAP_A_ID}-root`))).toBeVisible();
      if (dark) await page.evaluate(() => document.documentElement.classList.add("dark"));
      await page.waitForTimeout(300);
      const rec = {};
      // 1. toolbar only
      await page.screenshot({ path: path.join(OUT, `${tag}-1-toolbar.png`) });
      rec.toolbar = { exportTriggers: await page.locator(".mm-export-trigger").count() };
      // 2. overflow open
      await page.locator('button[aria-label="Thêm tùy chọn"]').click();
      await page.waitForTimeout(200);
      rec.overflowExportItems = await page.locator('[role="menu"] [role="menuitem"]').filter({ hasText: /Export|Xuất/ }).count();
      await page.screenshot({ path: path.join(OUT, `${tag}-2-overflow.png`) });
      await page.locator('button[aria-label="Thêm tùy chọn"]').click();
      // 3. dialog
      await page.locator('[aria-label="Xuất sơ đồ"]').first().click();
      await expect(page.getByRole("dialog")).toBeVisible();
      rec.dialogSubtitle = (await page.getByRole("dialog").innerText()).includes("Chọn phạm vi, định dạng và cách trình bày");
      await page.screenshot({ path: path.join(OUT, `${tag}-3-dialog.png`) });
      // Enter selection mode
      await page.locator('input[name="mm-export-scope"][value="selected_branches"]').check();
      await page.locator(".export-inline-action").click();
      await expect(page.locator(".mm-selection-bar")).toBeVisible();
      await page.waitForTimeout(300);
      // 4. selection 0
      await page.screenshot({ path: path.join(OUT, `${tag}-4-selection-0.png`) });
      rec.selection0 = await measure(page);
      // 5. two selected
      // Keyboard (Space) selection on markers by stable node IDs (at 390px the canvas may
      // start panned, so some markers sit off-screen until the user pans).
      for (const id of [`${MAP_A_ID}-m0-s0-l0`, `${MAP_A_ID}-m1-s0-l0`]) {
        await page.locator(`me-export-check[data-node-id="${id}"]`).press("Space");
        await page.waitForTimeout(250);
      }
      await expect(page.locator(".mm-selection-bar")).toContainText("2 node đã tick");
      await page.screenshot({ path: path.join(OUT, `${tag}-5-selection-2.png`) });
      rec.selection2 = await measure(page);
      // 6. after pan (real drag on empty background)
      // Pick a start point on empty canvas: the selection bar and legend sit over the bottom of the map at 1024px.
      const mb = await page.locator(".map-container").first().boundingBox();
      // At 390px, Space-selecting a marker scrolls the branch into the middle
      // column, so the centre line can be all nodes (Fixture Audit run
      // 41526017640). Also try columns either side of the centre.
      const panAt = await page.evaluate(({ left, w, top, h }) => {
        for (const fx of [0.5, 0.9, 0.1, 0.75, 0.25]) {
          for (const f of [0.3, 0.4, 0.5, 0.6, 0.2]) {
            const x = left + w * fx;
            const y = top + h * f;
            const e = document.elementFromPoint(x, y);
            if (e && !e.closest(".mm-selection-bar, .mm-legend, me-tpc, me-export-check, me-epd, me-wrapper, me-parent, .mm-canvas-toolbar, button, a, input")) return { x, y };
          }
        }
        return null;
      }, { left: mb.x, w: mb.width, top: mb.y, h: mb.height });
      expect(panAt).not.toBeNull();
      const { x: panX, y: panY } = panAt;
      const panDx = panX > mb.x + mb.width * 0.5 ? -60 : 60;
      await page.mouse.move(panX, panY);
      await page.mouse.down();
      await page.mouse.move(panX + panDx, panY, { steps: 8 });
      await page.mouse.up();
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(OUT, `${tag}-6-after-pan.png`) });
      rec.afterPan = await measure(page);
      expect(rec.afterPan.transform).not.toBe(rec.selection2.transform);
      expect(rec.afterPan.markersSideBad).toBe(0);
      expect(rec.selection2.markersSideBad).toBe(0);
      // 7. cancel then reopen
      await page.getByRole("button", { name: "Bỏ chọn và quay lại", exact: true }).first().click();
      await page.waitForTimeout(300);
      if (await page.getByRole("dialog").count()) await page.keyboard.press("Escape");
      rec.afterCancel = { markers: await page.locator("me-export-check").count(), bar: await page.locator(".mm-selection-bar").count() };
      await page.screenshot({ path: path.join(OUT, `${tag}-7-after-cancel.png`) });
      RESULTS[tag] = rec;
      fs.writeFileSync(path.join(OUT, "measurements.json"), JSON.stringify(RESULTS, null, 1));
    });
  }
}
