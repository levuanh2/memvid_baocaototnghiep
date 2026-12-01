// V93-F3 (N9/P7): the linear concept list on the real map (fixture harness, fake data only).
// Same nodes in tree order as the map, levels for screen readers, keyboard only, and choosing a row
// selects that node on the canvas — also inside a collapsed branch.
import { test, expect } from "@playwright/test";

const MAP = "fixture-map-a";
const COLLAPSED_CHILD = `${MAP}-m2-s0`; // inside the fixture's collapsed branch m2

async function openMap(page, width = 1440) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto("/fixture-harness.html");
  await expect(page.locator("[data-mindmap-render-state]")).toHaveAttribute("data-mindmap-render-state", "ready");
}
const list = (page) => page.getByRole("tree", { name: "Danh sách khái niệm" });
const openList = (page) => page.getByRole("button", { name: "Danh sách khái niệm" }).click();
const selected = (page) => page.locator("[data-selected-node]").getAttribute("data-selected-node");

test("lists every map node once, in tree order, with its level", async ({ page }) => {
  await openMap(page);
  await openList(page);
  const expected = await page.evaluate(() => {
    const out = [];
    const walk = (n, level) => { out.push([n.id, level]); (n.children || []).forEach((c) => walk(c, level + 1)); };
    walk(window.__STUDYMAP_FIXTURE__.mind.nodeData, 1);
    return out;
  });
  const rows = await list(page).getByRole("treeitem").evaluateAll((items) => items.map((li) => li.getAttribute("aria-level")));
  expect(rows).toEqual(expected.map(([, level]) => String(level)));
  await expect(list(page).getByRole("treeitem")).toHaveCount(expected.length);
});

test("keyboard only: Tab into the list, arrows move, Enter selects the node on the canvas", async ({ page }) => {
  await openMap(page);
  await page.getByRole("button", { name: "Danh sách khái niệm" }).focus();
  await page.keyboard.press("Enter");
  await expect(list(page)).toBeVisible();
  await expect(list(page).getByRole("treeitem").first()).toBeFocused();
  await page.keyboard.press("ArrowDown");
  const second = await page.evaluate(() => window.__STUDYMAP_FIXTURE__.mind.nodeData.children[0].id);
  await page.keyboard.press("Enter");
  await expect.poll(() => selected(page)).toBe(second);
  await expect(page.locator(`me-tpc[data-nodeid="me${second}"]`)).toHaveClass(/selected/);
  await expect(list(page).getByRole("treeitem", { selected: true })).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(list(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Danh sách khái niệm" })).toBeFocused();
});

test("with 'Chỉ chủ đề trung tâm' on, choosing a branch concept shows the map again and selects it", async ({ page }) => {
  await openMap(page);
  await page.getByRole("button", { name: "Thêm tùy chọn" }).click();
  await page.getByRole("menuitem", { name: "Chỉ chủ đề trung tâm" }).click();
  const first = await page.evaluate(() => window.__STUDYMAP_FIXTURE__.mind.nodeData.children[0]);
  await expect(page.locator(`me-tpc[data-nodeid="me${first.id}"]`)).toHaveCount(0);
  await openList(page);
  await list(page).getByRole("treeitem", { name: first.topic, exact: true }).click();
  await expect.poll(() => selected(page)).toBe(first.id);
  await expect(page.locator(`me-tpc[data-nodeid="me${first.id}"]`)).toBeVisible();
});

test("choosing a concept inside a collapsed branch opens the branch and selects it", async ({ page }) => {
  await openMap(page);
  await expect(page.locator(`me-tpc[data-nodeid="me${COLLAPSED_CHILD}"]`)).toHaveCount(0);
  await openList(page);
  const title = await page.evaluate((id) => {
    const find = (n) => (n.id === id ? n : (n.children || []).map(find).find(Boolean));
    return find(window.__STUDYMAP_FIXTURE__.mind.nodeData).topic;
  }, COLLAPSED_CHILD);
  await list(page).getByRole("treeitem", { name: title, exact: true }).click();
  await expect.poll(() => selected(page)).toBe(COLLAPSED_CHILD);
  await expect(page.locator(`me-tpc[data-nodeid="me${COLLAPSED_CHILD}"]`)).toBeVisible();
});

test("390px: the panel fits the screen and rows are at least 40px tall", async ({ page }) => {
  await openMap(page, 390);
  await openList(page);
  const box = await page.locator("#mm-concept-panel").boundingBox();
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  const heights = await list(page).getByRole("treeitem").evaluateAll((items) => items.slice(0, 5).map((li) => li.getBoundingClientRect().height));
  for (const h of heights) expect(h).toBeGreaterThanOrEqual(40);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
