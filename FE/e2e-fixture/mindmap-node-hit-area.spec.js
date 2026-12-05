// NODE-HIT-1 (V9.3 final QA, XB-7): the expander caret <me-epd> has a 40x40 hit area (::before,
// inset -11px) that reaches over the centre of a short node. Chromium and Firefox let the node win
// there; WebKit (Safari's engine) let the caret win, so clicking a short node's centre collapsed its
// branch instead of selecting it (mindmap-depth-presets.spec.js:262/271/392 on WebKit).
// Contract: the centre of every visible node hits that node; the caret's visible glyph, and its
// enlarged area on the side away from the node, still hit the caret. Fake fixture data, Vite dev server, no backend.
import { test, expect } from "@playwright/test";

const MAP_ID = "fixture-depth";

test("the centre of a short node selects the node, the caret glyph still toggles", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1024 });
  await page.goto("/fixture-harness.html?map=depth");
  await page.addStyleTag({ content: "*,*::before,*::after{transition:none!important;animation:none!important}" });
  await page.locator(`[data-nodeid="me${MAP_ID}-root"]`).waitFor({ state: "visible" });
  const hits = await page.evaluate((mapId) => ["a", "b", "c"].map((id) => {
    const tpc = document.querySelector(`[data-nodeid="me${mapId}-${id}"]`);
    const epd = tpc.parentElement.querySelector(":scope > me-epd");
    const r = tpc.getBoundingClientRect();
    // The visible 18px caret is the content box (any padding is invisible hit target).
    const b = epd.getBoundingClientRect(), cs = getComputedStyle(epd), px = (v) => parseFloat(v) || 0;
    const e = { x: b.x + px(cs.paddingLeft), y: b.y + px(cs.paddingTop), right: b.right - px(cs.paddingRight), bottom: b.bottom - px(cs.paddingBottom) };
    e.width = e.right - e.x; e.height = e.bottom - e.y;
    const centre = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    const ex = e.x + e.width / 2, ey = e.y + e.height / 2;
    const glyph = document.elementFromPoint(ex, ey);
    // 10px outside the 18px glyph, away from the node: still the caret's enlarged (40px) area.
    const onBottom = ey > r.bottom - e.height;
    const [ox, oy] = onBottom ? [ex, e.bottom + 10] : (ex < r.x ? [e.x - 10, ey] : [e.right + 10, ey]);
    const outside = document.elementFromPoint(ox, oy);
    const tag = (el) => el?.closest("me-tpc, me-epd")?.tagName;
    return { id, centre: tag(centre), glyph: tag(glyph), outside: tag(outside) };
  }), MAP_ID);
  expect(hits).toEqual([
    { id: "a", centre: "ME-TPC", glyph: "ME-EPD", outside: "ME-EPD" },
    { id: "b", centre: "ME-TPC", glyph: "ME-EPD", outside: "ME-EPD" },
    { id: "c", centre: "ME-TPC", glyph: "ME-EPD", outside: "ME-EPD" },
  ]);
  const harness = page.getByTestId("fixture-harness-root");
  await page.locator(`[data-nodeid="me${MAP_ID}-c"]`).click();
  await expect(harness).toHaveAttribute("data-selected-node", `${MAP_ID}-c`);
});

// agy P3 on #225: the padded 40px hit box must not move the keyboard focus ring. The ring is drawn
// around the visible 18px caret (offset 2px, 3px wide), centred on it, not around the padded box.
test("the caret's keyboard focus ring surrounds the visible glyph, not the padded hit box", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1024 });
  await page.goto("/fixture-harness.html?map=depth");
  await page.addStyleTag({ content: "*,*::before,*::after{transition:none!important;animation:none!important}" });
  await page.locator(`[data-nodeid="me${MAP_ID}-root"]`).waitFor({ state: "visible" });
  const epd = page.locator(`[data-nodeid="me${MAP_ID}-a"]`).locator("xpath=..").locator(":scope > me-epd");
  await page.keyboard.press("Tab"); // keyboard modality, so programmatic focus matches :focus-visible
  await epd.focus();
  await expect(epd).toBeFocused();
  const ring = await epd.evaluate((el) => {
    const cs = getComputedStyle(el), ps = getComputedStyle(el, "::before"), px = (v) => parseFloat(v) || 0;
    const b = el.getBoundingClientRect();
    const glyph = { x: b.x + px(cs.paddingLeft) + 9, y: b.y + px(cs.paddingTop) + 9 };
    const r = { x: b.x + px(ps.left) + px(ps.width) / 2, y: b.y + px(ps.top) + px(ps.height) / 2 };
    return {
      focusVisible: el.matches(":focus-visible"),
      hostOutline: cs.outlineStyle,
      ringSize: [px(ps.width), px(ps.height)],
      offCentre: [Math.round(Math.abs(r.x - glyph.x)), Math.round(Math.abs(r.y - glyph.y))],
    };
  });
  expect(ring).toEqual({ focusVisible: true, hostOutline: "none", ringSize: [28, 28], offCentre: [0, 0] });
});

// agy P2 on #225: the host is no longer masked, so mind-elixir's own `.minus` circle
// (`background-image ... !important`) would paint across the whole padded box; and focus must be
// fully opaque on an expanded caret too (a `.minus:focus-visible` rule used to cap it at .8).
test("an expanded caret paints no library background, and is fully opaque when focused", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1024 });
  await page.goto("/fixture-harness.html?map=depth");
  await page.addStyleTag({ content: "*,*::before,*::after{transition:none!important;animation:none!important}" });
  await page.locator(`[data-nodeid="me${MAP_ID}-root"]`).waitFor({ state: "visible" });
  const minus = page.locator(".map-container me-epd.mm-epd.minus").first();
  await expect(minus).toHaveCount(1);
  expect(await minus.evaluate((el) => getComputedStyle(el).backgroundImage)).toBe("none");
  await page.keyboard.press("Tab");
  await minus.focus();
  expect(await minus.evaluate((el) => ({ fv: el.matches(":focus-visible"), bg: getComputedStyle(el).backgroundImage, opacity: getComputedStyle(el).opacity })))
    .toEqual({ fv: true, bg: "none", opacity: "1" });
});

// Codex P2 on #225: the selected-node rule (`:has(> me-tpc.selected)`, higher specificity) must not
// dim the focused expanded caret of that same node.
test("the focused expanded caret of a selected node is fully opaque", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1024 });
  await page.goto("/fixture-harness.html?map=depth");
  await page.addStyleTag({ content: "*,*::before,*::after{transition:none!important;animation:none!important}" });
  await page.locator(`[data-nodeid="me${MAP_ID}-root"]`).waitFor({ state: "visible" });
  const minus = page.locator(".map-container me-parent:has(> me-tpc) > me-epd.mm-epd.minus").first();
  const tpc = minus.locator("xpath=..").locator(":scope > me-tpc");
  await tpc.click();
  await expect(tpc).toHaveClass(/selected/);
  // Tab would move the selection; focus with a visible focus indicator, as keyboard focus does.
  await minus.evaluate((el) => el.focus({ focusVisible: true }));
  expect(await minus.evaluate((el) => ({
    fv: el.matches(":focus-visible"),
    selected: el.parentElement.querySelector(":scope > me-tpc").classList.contains("selected"),
    opacity: getComputedStyle(el).opacity,
  }))).toEqual({ fv: true, selected: true, opacity: "1" });
});
