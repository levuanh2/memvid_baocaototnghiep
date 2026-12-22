// Global header: compact one-row header through 1100px, full desktop header above it.
// Runs the REAL workspace (MainLayout) on the Vite dev server with the API mocked at the
// network layer, so it needs no backend, no provider, and no production data.
import { test, expect } from "@playwright/test";
import { MODE_SELECT, chooseMode, waitForModeControl } from "./workspaceMode.js";

const API = /localhost:8080\//;
const MIN = 40;

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

const USAGE = {
  ok: { plan: "Free", used: 120, reserved: 0, limit: 1000, remaining: 880, percentage: 12 },
  warn: { plan: "Free", used: 850, reserved: 0, limit: 1000, remaining: 150, percentage: 85 },
  exhausted: { plan: "Free", used: 1000, reserved: 0, limit: 1000, remaining: 0, percentage: 100 },
};

// One real map record so the Mind Map mode renders its contextual row and canvas.
const MAP = {
  id: "map-a", title: "Bản đồ A", schema_version: 2, sources: [], relations: [], content_hash: "h1",
  nodes: [
    { id: "map-a-root", kind: "root", title: "Chủ đề gốc", parent: null, order: 0 },
    { id: "map-a-m0", kind: "section", title: "Nhánh một", parent: "map-a-root", order: 0 },
    { id: "map-a-m1", kind: "section", title: "Nhánh hai", parent: "map-a-root", order: 1 },
  ],
  generator: { pipeline: "fixture", model: "fixture", elapsed_sec: 0, degraded: false, missing: [] },
};

/**
 * Opens the workspace with mocked API.
 *  usage:    "ok" | "warn" | "exhausted" | "error-then-ok" | "loading"
 *  provider: account provider (always "local")
 *  withMap:  include one map (enables contextual row and Mind Map canvas).
 * Returns { release } so a "loading" usage response can be released by the test.
 */
async function openApp(page, { width, height, dark = false, usage = "ok", provider = "local", withMap = false } = {}) {
  await page.setViewportSize({ width, height });
  await page.addInitScript(() => localStorage.setItem("memvid-token", "fixture-token"));
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  let usageCalls = 0;
  await page.route(API, async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "qa@example.test", display_name: "QA", provider } }));
    if (pathname === "/usage/me") {
      usageCalls += 1;
      if (usage === "loading") await gate;
      if (usage === "error-then-ok" && usageCalls <= 2) return route.fulfill({ status: 500, contentType: "application/json", body: "{}" });
      const state = usage === "error-then-ok" || usage === "loading" ? "ok" : usage;
      return route.fulfill(json({ ...USAGE[state], reset_at: "2026-11-01T00:00:00Z", breakdown: { chat: 120 } }));
    }
    if (pathname === "/mindmaps") return route.fulfill(json({ mindmaps: withMap ? [MAP] : [] }));
    if (pathname === "/mindmaps/map-a") return route.fulfill(json(MAP));
    if (pathname === "/list-indexed") return route.fulfill(json({ sources: [{ video: "sample-doc", video_stem: "sample-doc", filename: "sample-doc.txt", status: "index_ready" }] }));
    if (pathname === "/api/documents") return route.fulfill(json({ documents: [{ document_id: "d1", title: "sample-doc.txt", status: "completed", ingest_status: "index_ready", progress: 1 }] }));
    return route.fulfill(json({}));
  });
  await page.goto("/app");
  await waitForModeControl(page);
  if (dark) await page.evaluate(() => document.documentElement.classList.add("dark"));
  return { release: () => release() };
}

// Center point of a control must hit the control itself or one of its descendants.
const hitOwnership = (page, selector) => page.evaluate((sel) => {
  const el = document.querySelector(sel);
  if (!el) return { found: false };
  const b = el.getBoundingClientRect();
  const x = b.left + b.width / 2, y = b.top + b.height / 2;
  const top = document.elementFromPoint(x, y);
  return {
    found: true,
    w: Math.round(b.width),
    h: Math.round(b.height),
    ok: !!top && (top === el || el.contains(top)),
    at: top ? top.tagName + "." + String(top.getAttribute("class") || "").slice(0, 40) : null,
  };
}, selector);

// V9.3 P4b/P5a: at <=700px the workspace tabs become one labelled "Chế độ học" select.
// V9.3 laptop header: the labelled select below 1600px, five labelled tabs from 1600px.
// V7 (owner reference, 2026-12-07): tabs from 1366px; from 1024px the app sidebar holds the home
// link and the app top bar holds theme and account (MainLayout `desktopFrame`).
const SELECT_MAX = 1365;
const FRAME_MIN = 1024;
const homeSel = (width) => (width >= FRAME_MIN ? "aside.app-sidebar a.app-sidebar__brand" : 'header a[aria-label^="StudyMap"]');
const accountSel = (width) => `${width >= FRAME_MIN ? ".app-topbar" : "header"} button[aria-haspopup="menu"][aria-label^="Tài khoản"]`;
const controlsFor = (width) => [
  homeSel(width),
  ...(width <= SELECT_MAX ? [`header ${MODE_SELECT}`] : [
    'nav[role="tablist"] [role="tab"][title="Trò chuyện"]',
    'nav[role="tablist"] [role="tab"][title="Đọc nguồn"]',
    'nav[role="tablist"] [role="tab"][title="Sơ đồ tư duy"]',
    'nav[role="tablist"] [role="tab"][title="Tóm tắt"]',
    'nav[role="tablist"] [role="tab"][title="Ghi chú"]',
  ]),
  'header button[aria-label="Mở công cụ học"]',
  'header button[aria-label^="Mức sử dụng AI"]',
  accountSel(width),
];

// Round 8.1 release-gate widths: every constrained boundary uses the compact
// composition; 1280/1440 retain the full desktop header.
const COMPACT = [
  { width: 320, height: 720 },
  { width: 375, height: 812 },
  { width: 390, height: 844 },
  { width: 768, height: 1024 },
  { width: 780, height: 1024 },
  { width: 800, height: 1024 },
  { width: 820, height: 1180 },
  { width: 1023, height: 768 },
  { width: 1024, height: 768 },
];

for (const vp of COMPACT) {
  for (const dark of [false, true]) {
    test.describe(`compact header ${vp.width}x${vp.height} ${dark ? "dark" : "light"}`, () => {
      test("one 56px row, no horizontal overflow, mode switch never scrolls", async ({ page }) => {
        await openApp(page, { ...vp, dark });
        const h = await page.evaluate(() => {
          const nav = document.querySelector('nav[role="tablist"]');
          const header = document.querySelector(".workspace-global-header");
          return {
            height: Math.round(header.getBoundingClientRect().height),
            headerScroll: header.scrollWidth, headerClient: header.clientWidth,
            docScroll: document.documentElement.scrollWidth, docClient: document.documentElement.clientWidth,
            navScroll: nav.scrollWidth, navClient: nav.clientWidth, navOverflowX: getComputedStyle(nav).overflowX,
          };
        });
        expect(h.height).toBe(56);
        expect(h.headerScroll).toBeLessThanOrEqual(h.headerClient);
        expect(h.docScroll).toBeLessThanOrEqual(h.docClient);
        expect(h.navScroll).toBeLessThanOrEqual(h.navClient);
        expect(h.navOverflowX).not.toBe("auto");
      });

      test("home, mode control, tools, usage and account are each at least 40x40 and hit their own centre", async ({ page }) => {
        await openApp(page, { ...vp, dark });
        for (const sel of controlsFor(vp.width)) {
          // The usage chip renders a placeholder until /usage/me answers; openApp only waits for
          // the mode control, so wait for each control itself before measuring it (#360 flake).
          await page.locator(sel).first().waitFor({ state: "visible" });
          const r = await hitOwnership(page, sel);
          expect(r.found, `${sel} present`).toBe(true);
          expect(r.w, `${sel} width`).toBeGreaterThanOrEqual(MIN);
          expect(r.h, `${sel} height`).toBeGreaterThanOrEqual(MIN);
          expect(r.ok, `${sel} centre hit at ${r.at}`).toBe(true);
        }
      });

      test("mode control shows no clipped label (the labelled select below 1600px)", async ({ page }) => {
        await openApp(page, { ...vp, dark });
        if (vp.width <= SELECT_MAX) {
          // Spec 06: no long tabs squeezed into the row and no unlabelled icons.
          await expect(page.getByRole("tablist", { name: "Chế độ Workspace" })).toBeHidden();
          const select = page.getByLabel("Chế độ học");
          await expect(select).toBeVisible();
          await expect(select.locator("option")).toHaveText(["Trò chuyện", "Đọc nguồn", "Sơ đồ tư duy", "Tóm tắt", "Ghi chú"]);
          const box = await select.boundingBox();
          expect(box.x).toBeGreaterThanOrEqual(0);
          expect(box.x + box.width).toBeLessThanOrEqual(vp.width);
          return;
        }
        for (const name of ["Trò chuyện", "Đọc nguồn", "Sơ đồ tư duy", "Tóm tắt", "Ghi chú"]) {
          const label = await page.locator(`nav[role="tablist"] [role="tab"][title="${name}"] span`).first();
          await expect(label).toBeHidden();
        }
      });

      test("the mode switch is the same width in every global mode and one tap changes aria-selected once", async ({ page }) => {
        await openApp(page, { ...vp, dark });
        const widths = [];
        const control = vp.width <= SELECT_MAX ? MODE_SELECT : 'nav[role="tablist"]';
        const tab = (name) => page.locator(`nav[role="tablist"] [role="tab"][title="${name}"]`);
        for (const mode of ["Trò chuyện", "Đọc nguồn", "Sơ đồ tư duy", "Tóm tắt", "Ghi chú"]) {
          await chooseMode(page, mode);
          widths.push(await page.evaluate((sel) => Math.round(document.querySelector(sel).getBoundingClientRect().width), control));
        }
        expect(new Set(widths).size).toBe(1);
        await chooseMode(page, "Sơ đồ tư duy");
        await expect(tab("Sơ đồ tư duy")).toHaveAttribute("aria-selected", "true");
        await expect(tab("Trò chuyện")).toHaveAttribute("aria-selected", "false");
      });

      test("exactly one workspace-tools owner; source library and inspector live inside its menu", async ({ page }) => {
        await openApp(page, { ...vp, dark });
        await expect(page.locator('header button[aria-label="Mở công cụ học"]')).toHaveCount(1);
        await expect(page.locator('header button[aria-label="Mở công cụ"]')).toHaveCount(0);
        await expect(page.locator('header button[aria-label="Mở thư mục nguồn"]')).toHaveCount(0);
        await page.locator('header button[aria-label="Mở công cụ học"]').click();
        const menu = page.getByRole("menu", { name: "Công cụ học" });
        await expect(menu).toBeVisible();
        const box = await menu.boundingBox();
        expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x + box.width).toBeLessThanOrEqual(vp.width + 1);
        await expect(menu.getByRole("menuitem", { name: /Gia sư AI/ })).toBeVisible();
        // V9.3 P4b: the two side panels, named like the header buttons, with their state.
        await expect(menu.getByRole("menuitemcheckbox", { name: "Nguồn" })).toHaveAttribute("aria-checked", /true|false/);
        await expect(menu.getByRole("menuitemcheckbox", { name: "Dẫn chứng" })).toHaveAttribute("aria-checked", /true|false/);
      });
    });
  }
}

test.describe("full desktop header above the compact danger zone", () => {
  for (const vp of [
    { width: 1280, height: 800 }, { width: 1440, height: 1024 },
    { width: 1600, height: 1000 }, { width: 1920, height: 1080 },
  ]) {
    test(`${vp.width}x${vp.height}: one 56px row, >=40px five-mode budget, no overflow`, async ({ page }) => {
      await openApp(page, vp);
      const h = await page.evaluate(() => {
        const header = document.querySelector(".workspace-global-header");
        const naturalSlack = () => {
          const style = getComputedStyle(header);
          const visible = [...header.children].filter((node) => getComputedStyle(node).display !== "none");
          const widths = visible.reduce((sum, node) => sum + node.getBoundingClientRect().width, 0);
          const gap = Number.parseFloat(style.columnGap || style.gap) || 0;
          return header.clientWidth
            - (Number.parseFloat(style.paddingLeft) || 0)
            - (Number.parseFloat(style.paddingRight) || 0)
            - widths - gap * Math.max(0, visible.length - 1);
        };
        const currentSlack = naturalSlack();
        // P5a + P5b merged: the five real mode tabs are on the page now (no clone needed).
        const modeTabs = header.querySelectorAll('nav[role="tablist"] [role="tab"]').length;
        const fiveModeSlack = currentSlack;
        return {
          height: Math.round(header.getBoundingClientRect().height),
          headerScroll: header.scrollWidth, headerClient: header.clientWidth,
          docScroll: document.documentElement.scrollWidth, docClient: document.documentElement.clientWidth,
          currentSlack, fiveModeSlack, modeTabs,
        };
      });
      expect(h.height).toBe(56);
      expect(h.headerScroll).toBeLessThanOrEqual(h.headerClient);
      expect(h.docScroll).toBeLessThanOrEqual(h.docClient);
      expect(h.modeTabs).toBe(5);
      expect(h.currentSlack).toBeGreaterThanOrEqual(40);
      expect(h.fiveModeSlack).toBeGreaterThanOrEqual(40);
      const modeLabel = page.locator('nav[role="tablist"] [role="tab"][title="Sơ đồ tư duy"] span').first();
      // V9.3 laptop header: five labelled tabs from 1600px; below that the labelled select.
      if (vp.width > SELECT_MAX) {
        await expect(page.getByRole("tab", { name: "Sơ đồ tư duy" })).toBeVisible();
        await expect(modeLabel).toBeVisible();
      } else {
        await expect(page.locator(MODE_SELECT)).toBeVisible();
        await expect(page.getByRole("tablist", { name: "Chế độ Workspace" })).toBeHidden();
      }
      // V6 header: shortcut help lives in the account menu, not in its own header button.
      await expect(page.locator('header button[aria-label="Xem phím tắt"]')).toHaveCount(0);
      const home = await hitOwnership(page, homeSel(vp.width));
      expect(home.h, "home link height at full header").toBeGreaterThanOrEqual(MIN);
      expect(home.ok, `home centre hit at ${home.at}`).toBe(true);
      // V6 header: one theme control instead of the two-button group.
      await expect(page.locator(".app-topbar button[aria-label^=\"Chuyển sang nền\"]")).toBeVisible();
      await expect(page.getByRole("group", { name: "Chế độ sáng/tối" })).toHaveCount(0);
      await expect(page.locator('header button[aria-label^="Mức sử dụng AI"] span').last()).toBeVisible();

      // The shortcut help is still one menu away, and the theme button names its next action.
      // (Reachability at 768 / 1024 / 1100 is checked in its own test below.)
      await page.locator(accountSel(vp.width)).click();
      await page.getByRole("menuitem", { name: /Phím tắt/ }).click();
      await expect(page.getByRole("dialog", { name: "Phím tắt" })).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog", { name: "Phím tắt" })).toHaveCount(0);
      const theme = page.locator(".app-topbar button[aria-label^=\"Chuyển sang nền\"]");
      const before = await theme.getAttribute("aria-label");
      await theme.click();
      await expect(theme).not.toHaveAttribute("aria-label", before);
    });
  }
});

test.describe("contextual Mind Map row does not overlap the global header", () => {
  for (const vp of [{ width: 390, height: 844 }, { width: 768, height: 1024 }, { width: 1024, height: 768 }]) {
    test(`${vp.width}x${vp.height}: header bottom <= contextual row top, and tab centres hit only the tab`, async ({ page }) => {
      await openApp(page, { ...vp, withMap: true });
      await chooseMode(page, "Sơ đồ tư duy");
      const library = page.locator('button[aria-label="Mở thư viện sơ đồ"]');
      await expect(library).toBeVisible();
      const rows = await page.evaluate(() => {
        const header = document.querySelector(".workspace-global-header").getBoundingClientRect();
        const lib = document.querySelector('button[aria-label="Mở thư viện sơ đồ"]').getBoundingClientRect();
        const tabs = [...document.querySelectorAll('nav[role="tablist"] [role="tab"], #workspace-mode-select')].map((t) => t.getBoundingClientRect().bottom);
        return { headerBottom: header.bottom, contextualTop: lib.top, tabBottom: Math.max(...tabs) };
      });
      expect(rows.headerBottom).toBeLessThanOrEqual(rows.contextualTop);
      expect(rows.tabBottom).toBeLessThanOrEqual(rows.contextualTop);
      for (const sel of controlsFor(vp.width)) {
        await page.locator(sel).first().waitFor({ state: "visible" });
        const r = await hitOwnership(page, sel);
        expect(r.ok, `${sel} centre hit in Mind Map at ${r.at}`).toBe(true);
      }
    });
  }
});

test.describe("compact usage control states", () => {
  test("default (12%): 40x40 icon, status dot, percentage in the accessible name", async ({ page }) => {
    await openApp(page, { width: 390, height: 844 });
    const btn = page.locator('header button[aria-label^="Mức sử dụng AI"]');
    await expect(btn).toHaveAttribute("aria-label", "Mức sử dụng AI 12%");
    const r = await hitOwnership(page, 'header button[aria-label^="Mức sử dụng AI"]');
    expect(r.w).toBeGreaterThanOrEqual(MIN);
    expect(r.h).toBeGreaterThanOrEqual(MIN);
  });

  test("loading placeholder is visible before the usage response", async ({ page }) => {
    const { release } = await openApp(page, { width: 390, height: 844, usage: "loading" });
    await expect(page.getByLabel("Đang tải mức sử dụng")).toBeVisible();
    release();
    await expect(page.locator('header button[aria-label^="Mức sử dụng AI"]')).toBeVisible();
  });

  test("error shows a retry button; retry loads the usage", async ({ page }) => {
    await openApp(page, { width: 390, height: 844, usage: "error-then-ok" });
    const retry = page.getByRole("button", { name: "Thử lại mức sử dụng AI" });
    await expect(retry).toBeVisible();
    await retry.click();
    await expect(page.locator('header button[aria-label^="Mức sử dụng AI"]')).toHaveAttribute("aria-label", "Mức sử dụng AI 12%");
  });

  for (const dark of [false, true]) {
    test(`warning (85%) and exhausted (100%) are named and use distinct dot colours (${dark ? "dark" : "light"})`, async ({ page }) => {
      const dotFor = async (usage) => {
        await openApp(page, { width: 390, height: 844, usage, dark });
        const btn = page.locator('header button[aria-label^="Mức sử dụng AI"]');
        const pct = usage === "warn" ? 85 : usage === "exhausted" ? 100 : 12;
        await expect(btn).toHaveAttribute("aria-label", `Mức sử dụng AI ${pct}%`);
        return btn.locator("span[aria-hidden]").evaluate((el) => getComputedStyle(el).backgroundColor);
      };
      const ok = await dotFor("ok");
      const warn = await dotFor("warn");
      const bad = await dotFor("exhausted");
      expect(warn, "warning dot is coloured").not.toBe("rgba(0, 0, 0, 0)");
      expect(bad, "exhausted dot is coloured").not.toBe("rgba(0, 0, 0, 0)");
      expect(new Set([ok, warn, bad]).size, `ok/warning/exhausted dots distinct (${ok} / ${warn} / ${bad})`).toBe(3);
    });
  }

  test("popover fits the viewport at 320px and closes on Escape, outside click; inside click keeps it open", async ({ page }) => {
    await openApp(page, { width: 320, height: 720 });
    const btn = page.locator('header button[aria-label^="Mức sử dụng AI"]');
    await btn.click();
    const pop = page.getByRole("dialog", { name: "Mức sử dụng AI" });
    await expect(pop).toBeVisible();
    const box = await pop.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(321);
    await pop.getByText(/Gói/).click();
    await expect(pop).toBeVisible();
    // Outside click on a blank spot of the page. A fixed (160, 690) landed on the bottom nav
    // (added in V9.3 P1b), so the "outside click" navigated away and the test raced the route.
    const main = await page.locator("main#main-content").boundingBox();
    await page.mouse.click(main.x + 6, main.y + main.height / 2);
    await expect(pop).toHaveCount(0);
    await btn.click();
    await expect(pop).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(pop).toHaveCount(0);
  });
});

test.describe("menu dismissal", () => {
  test("320px keeps the hidden standalone Library destination in the tools menu", async ({ page }) => {
    await openApp(page, { width: 320, height: 720 });
    await expect(page.locator("header .study-library-link")).toBeHidden();
    await page.locator('header button[aria-label="Mở công cụ học"]').click();
    const library = page.getByRole("menuitem", { name: "Thư viện học tập" });
    await expect(library).toBeVisible();
    await library.click();
    await expect(page).toHaveURL(/\/app\/study$/);
  });

  test("tools menu: Escape and outside click close it; a click inside keeps it open", async ({ page }) => {
    await openApp(page, { width: 390, height: 844 });
    const trigger = page.locator('header button[aria-label="Mở công cụ học"]');
    const menu = page.getByRole("menu", { name: "Công cụ học" });
    await trigger.click();
    await expect(menu).toBeVisible();
    await menu.getByText("Công cụ học").click();
    await expect(menu).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(menu).toHaveCount(0);
    await trigger.click();
    await page.mouse.click(190, 700);
    await expect(menu).toHaveCount(0);
  });

  test("opening usage or account while tools is open closes the tools menu", async ({ page }) => {
    await openApp(page, { width: 390, height: 844 });
    const menu = page.getByRole("menu", { name: "Công cụ học" });
    await page.locator('header button[aria-label="Mở công cụ học"]').click();
    await expect(menu).toBeVisible();
    await page.locator('header button[aria-label^="Mức sử dụng AI"]').click();
    await expect(menu).toHaveCount(0);
    await page.keyboard.press("Escape");
    await page.locator('header button[aria-label="Mở công cụ học"]').click();
    await expect(menu).toBeVisible();
    await page.locator(accountSel(390)).click();
    await expect(menu).toHaveCount(0);
  });

  test("a source-library action from the tools menu runs and the menu closes", async ({ page }) => {
    await openApp(page, { width: 390, height: 844 });
    const menu = page.getByRole("menu", { name: "Công cụ học" });
    await page.locator('header button[aria-label="Mở công cụ học"]').click();
    await menu.getByRole("menuitemcheckbox", { name: "Nguồn" }).click();
    await expect(menu).toHaveCount(0);
  });

  test("account menu: outside click and Escape close it; profile and logout stay present (no password dialog)", async ({ page }) => {
    await openApp(page, { width: 390, height: 844 });
    const acct = page.locator('header button[aria-haspopup="menu"][aria-label^="Tài khoản"]');
    const menu = page.getByRole("menu").filter({ hasText: "qa@example.test" });
    await acct.click();
    await expect(menu.getByRole("menuitem", { name: /Hồ sơ tài khoản/ })).toBeVisible();
    await expect(menu.getByRole("menuitem", { name: /Đăng xuất/ })).toBeVisible();
    await expect(menu.getByRole("menuitem", { name: /Đổi mật khẩu/ })).toHaveCount(0);
    await page.mouse.click(190, 700);
    await expect(menu).toHaveCount(0);
    await acct.click();
    await expect(menu).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(menu).toHaveCount(0);
  });
});

test.describe("mode-switch lifecycle invariants", () => {
  test("chat pane is not remounted and the Mind Map canvas keeps its node and transform through round trips", async ({ page }) => {
    await openApp(page, { width: 390, height: 844, withMap: true });
    await chooseMode(page, "Trò chuyện");
    await page.evaluate(() => { window.__chat = document.querySelector("textarea"); });
    await chooseMode(page, "Sơ đồ tư duy");
    await expect(page.locator("me-root").first()).toBeAttached();
    const before = await page.evaluate(() => ({
      root: document.querySelector("me-root")?.outerHTML.length ?? 0,
      transform: document.querySelector(".map-canvas, .mm-canvas-wrap > div")?.style.transform || "",
      tpc: document.querySelectorAll("me-tpc").length,
    }));
    await chooseMode(page, "Tóm tắt");
    await chooseMode(page, "Sơ đồ tư duy");
    await chooseMode(page, "Trò chuyện");
    const after = await page.evaluate(() => ({
      sameTextarea: document.querySelector("textarea") === window.__chat,
      transform: document.querySelector(".map-canvas, .mm-canvas-wrap > div")?.style.transform || "",
      tpc: document.querySelectorAll("me-tpc").length,
    }));
    expect(after.sameTextarea, "ChatArea not remounted").toBe(true);
    expect(after.transform, "canvas transform unchanged across round trip").toBe(before.transform);
    expect(after.tpc, "topic count unchanged").toBe(before.tpc);
  });

  test("Mind Elixir instance (me-root element) survives Mind Map → Summary → Mind Map", async ({ page }) => {
    await openApp(page, { width: 390, height: 844, withMap: true });
    await chooseMode(page, "Sơ đồ tư duy");
    await expect(page.locator("me-root").first()).toBeAttached();
    await page.evaluate(() => { window.__root = document.querySelector("me-root"); });
    await chooseMode(page, "Tóm tắt");
    await chooseMode(page, "Sơ đồ tư duy");
    const same = await page.evaluate(() => document.querySelector("me-root") === window.__root);
    expect(same, "same Mind Elixir root element after the round trip").toBe(true);
  });

  test("Export Studio opens from the Mind Map header", async ({ page }) => {
    await openApp(page, { width: 390, height: 844, withMap: true });
    await chooseMode(page, "Sơ đồ tư duy");
    await page.getByRole("button", { name: "Xuất sơ đồ" }).click();
    await expect(page.getByRole("dialog").filter({ hasText: "Xuất sơ đồ" }).first()).toBeVisible();
  });

  test("the map library opens from the compact header and offers the create action", async ({ page }) => {
    // Guided itself is verified on production (aria-modal, Escape, no generation POST).
    // This fixture cannot open it: the create action needs a selected source.
    await openApp(page, { width: 390, height: 844, withMap: true });
    await chooseMode(page, "Sơ đồ tư duy");
    await page.locator('button[aria-label="Mở thư viện sơ đồ"]').click();
    const listbox = page.getByRole("listbox", { name: "Chọn sơ đồ" });
    await expect(listbox).toBeVisible();
    await expect(listbox.getByRole("button", { name: /Tạo sơ đồ mới/ })).toBeVisible();
  });
});

// V6 header: with the header's own keyboard button gone, the account menu item is the only
// visible way to the shortcut help. It must exist wherever a keyboard is likely.
for (const vp of [{ width: 768, height: 1024 }, { width: 1024, height: 768 }, { width: 1100, height: 800 }]) {
  test(`${vp.width}px: shortcut help is reachable from the account menu`, async ({ page }) => {
    await openApp(page, vp);
    await page.locator(accountSel(vp.width)).click();
    const item = page.getByRole("menuitem", { name: /Phím tắt/ });
    await expect(item).toBeVisible();
    await item.click();
    await expect(page.getByRole("dialog", { name: "Phím tắt" })).toBeVisible();
  });
}

test("390px: the account menu has no shortcut-help item (no keyboard to use it with)", async ({ page }) => {
  await openApp(page, { width: 390, height: 844 });
  await page.locator('header button[aria-haspopup="menu"][aria-label^="Tài khoản"]').click();
  await expect(page.getByRole("menuitem", { name: /Hồ sơ tài khoản/ })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: /Phím tắt/ })).toBeHidden();
});
