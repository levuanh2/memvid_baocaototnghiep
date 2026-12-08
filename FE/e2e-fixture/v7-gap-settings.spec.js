// V7 gap F1-F5: 5 settings tabs + ?tab=, notifications category filter + link,
// forgot-password link & page, sidebar guide card + /app/guide, and Library sort labels.
import { test, expect } from "@playwright/test";

const json = (body, status = 200) => ({
  status,
  contentType: "application/json",
  body: JSON.stringify(body),
});

async function noHorizontalOverflow(page, width) {
  const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(scrollWidth, `no horizontal overflow at ${width}px`).toBeLessThanOrEqual(width);
}

async function setupAuthAndCommonRoutes(page, { signedIn = true, provider = "local", prefs: initialPrefs = null, onApiCall = null } = {}) {
  let prefs = initialPrefs || {
    major: "Khoa học máy tính",
    goal: "Ôn thi cuối kỳ",
    notify: { review_due: true, ingest: true, jobs: true },
  };
  let failGoalWith400 = false;

  if (signedIn) {
    await page.addInitScript(() => localStorage.setItem("memvid-token", "fixture-token"));
  }

  await page.route(/localhost:8080\//, async (route) => {
    const req = route.request();
    const u = new URL(req.url());
    const p = u.pathname;
    onApiCall?.({ method: req.method(), path: p, search: u.search });

    if (p === "/auth/me") {
      if (!signedIn) return route.fulfill(json({ error: "unauthorized" }, 401));
      return route.fulfill(json({
        user: {
          id: "u1",
          email: "u1@example.test",
          display_name: "Nguyễn An",
          provider,
          role: "learner",
        },
      }));
    }
    if (p === "/usage/me") {
      return route.fulfill(json({
        plan: "free", used: 1200, reserved: 0, limit: 10000, remaining: 8800, percentage: 12,
        reset_at: "2026-12-31T00:00:00Z", breakdown: { answer: 800, summary: 400 },
      }));
    }
    if (p === "/api/me/preferences") {
      if (req.method() === "GET") return route.fulfill(json(prefs));
      if (req.method() === "PUT") {
        const patch = JSON.parse(req.postData() || "{}");
        if (failGoalWith400 || (typeof patch.goal === "string" && patch.goal.length > 120)) {
          return route.fulfill(json({ error: "Mục tiêu tối đa 120 ký tự" }, 400));
        }
        prefs = {
          major: "major" in patch ? (String(patch.major || "").trim() || null) : prefs.major,
          goal: "goal" in patch ? (String(patch.goal || "").trim() || null) : prefs.goal,
          notify: { ...prefs.notify, ...(patch.notify || {}) },
        };
        return route.fulfill(json(prefs));
      }
    }
    if (p === "/api/notifications") {
      const unreadOnly = u.searchParams.get("unread_only") === "true";
      const all = [
        {
          id: "n-study-1", kind: "review_due", category: "study",
          title: "Đến hạn ôn Hệ điều hành", body: "Chương 3",
          link: "/app/study/review", created_at: "2026-12-08T08:00:00Z", read_at: null,
        },
        {
          id: "n-sys-1", kind: "ingest_completed", category: "system",
          title: "Đã xử lý xong tài liệu", body: "Mạng máy tính.pdf",
          link: "/app/study", created_at: "2026-12-08T07:00:00Z", read_at: "2026-12-08T07:10:00Z",
        },
      ];
      return route.fulfill(json({ items: unreadOnly ? all.filter((i) => !i.read_at) : all }));
    }
    if (p === "/api/notifications/unread-count") return route.fulfill(json({ count: 1 }));
    if (p === "/api/review/queue") return route.fulfill(json({ items: [] }));
    if (p === "/api/library") {
      return route.fulfill(json({
        documents: [{
          document_id: "d1", title: "Hệ điều hành.pdf", file_type: "pdf", status: "completed",
          ingest_status: "ready", ai: { index: "ready", chat_ready: "ready", summary: { state: "not_generated" }, mindmap: { state: "not_generated" }, studymap: { state: "not_generated" }, quiz: { ready: false, count: 0 }, review: { ready: false, count: 0 } },
        }],
        collections: [],
      }));
    }
    return route.fulfill(json({}));
  });

  return {
    setFailGoal400: (v) => { failGoalWith400 = v; },
    getPrefs: () => prefs,
  };
}

for (const width of [390, 1440]) {
  test(`${width}px: settings has 5 tabs, ?tab= deep-link, preferences PUT, and touch/overflow budgets`, async ({ page }) => {
    const api = await setupAuthAndCommonRoutes(page, { signedIn: true, provider: "nks" });
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/app/profile");

    const tabs = page.getByRole("tab");
    await expect(tabs).toHaveCount(5);
    for (const label of ["Hồ sơ cá nhân", "Giao diện", "Thông báo", "Mức dùng AI", "Dữ liệu và bảo mật"]) {
      const tab = page.getByRole("tab", { name: label });
      await expect(tab).toBeVisible();
      const box = await tab.boundingBox();
      expect(box?.height || 0).toBeGreaterThanOrEqual(44);
    }
    await noHorizontalOverflow(page, width);

    // Tab 1: Hồ sơ cá nhân
    await expect(page.getByLabel("Ngành / lĩnh vực học")).toHaveValue("Khoa học máy tính");
    await expect(page.getByLabel("Mục tiêu hiện tại")).toHaveValue("Ôn thi cuối kỳ");
    await expect(page.getByRole("button", { name: /Chỉnh sửa hồ sơ/ })).toBeVisible();
    await page.getByLabel("Mục tiêu hiện tại").fill("Qua môn Hệ điều hành");
    await page.getByRole("button", { name: "Lưu thay đổi" }).click();
    await expect(page.getByText("Đã lưu")).toBeVisible();
    expect(api.getPrefs().goal).toBe("Qua môn Hệ điều hành");

    // 400 error displays server reason
    api.setFailGoal400(true);
    await page.getByLabel("Mục tiêu hiện tại").fill("Quá giới hạn");
    await page.getByRole("button", { name: "Lưu thay đổi" }).click();
    await expect(page.getByRole("alert")).toContainText("Mục tiêu tối đa 120 ký tự");
    api.setFailGoal400(false);

    // Tab switching updates ?tab= in URL
    await page.getByRole("tab", { name: "Thông báo" }).click();
    await expect(page).toHaveURL(/\/app\/profile\?tab=thong-bao/);
    const sw = page.getByRole("switch", { name: "Tài liệu xử lý xong hoặc lỗi" });
    await expect(sw).toHaveAttribute("aria-checked", "true");
    await sw.click();
    await expect(sw).toHaveAttribute("aria-checked", "false");
    expect(api.getPrefs().notify.ingest).toBe(false);

    await page.getByRole("tab", { name: "Mức dùng AI" }).click();
    await expect(page).toHaveURL(/\/app\/profile\?tab=muc-dung-ai/);
    await expect(page.getByRole("heading", { name: "Mức sử dụng AI" })).toBeVisible();

    await page.getByRole("tab", { name: "Dữ liệu và bảo mật" }).click();
    await expect(page).toHaveURL(/\/app\/profile\?tab=du-lieu-bao-mat/);
    await expect(page.getByRole("button", { name: "Đổi mật khẩu" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Dữ liệu và bảo mật" })).toBeVisible();
    await noHorizontalOverflow(page, width);

    // Direct navigation to ?tab=thong-bao
    await page.goto("/app/profile?tab=thong-bao");
    await expect(page.getByRole("tab", { name: "Thông báo" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("switch", { name: "Nhắc lịch ôn" })).toBeVisible();
    await noHorizontalOverflow(page, width);
  });

  test(`${width}px: notifications category filters and Tùy chọn thông báo link`, async ({ page }) => {
    await setupAuthAndCommonRoutes(page, { signedIn: true });
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/app/notifications");

    const studyTitle = page.locator(".nt-item__title", { hasText: "Đến hạn ôn Hệ điều hành" });
    const sysTitle = page.locator(".nt-item__title", { hasText: "Đã xử lý xong tài liệu" });
    await expect(studyTitle).toBeVisible();
    await expect(sysTitle).toBeVisible();
    await noHorizontalOverflow(page, width);

    await page.getByRole("button", { name: "Học tập", exact: true }).click();
    await expect(studyTitle).toBeVisible();
    await expect(sysTitle).toHaveCount(0);

    await page.getByRole("button", { name: "Hệ thống", exact: true }).click();
    await expect(sysTitle).toBeVisible();
    await expect(studyTitle).toHaveCount(0);

    await page.getByRole("button", { name: "Tất cả", exact: true }).click();
    await expect(studyTitle).toBeVisible();

    await page.getByRole("button", { name: "Chưa đọc", exact: true }).click();
    await expect(studyTitle).toBeVisible();
    await expect(sysTitle).toHaveCount(0);

    await page.getByRole("link", { name: "Tùy chọn thông báo" }).click();
    await expect(page).toHaveURL(/\/app\/profile\?tab=thong-bao/);
    await expect(page.getByRole("tab", { name: "Thông báo" })).toHaveAttribute("aria-selected", "true");
  });

  test(`${width}px: forgot-password link & page has no email form and no overflow`, async ({ page }) => {
    const calls = [];
    await setupAuthAndCommonRoutes(page, { signedIn: false, onApiCall: (c) => calls.push(c) });
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/login");

    const forgot = page.getByRole("link", { name: "Quên mật khẩu?" });
    await expect(forgot).toBeVisible();
    await noHorizontalOverflow(page, width);

    calls.length = 0;
    await forgot.click();
    await expect(page).toHaveURL(/\/forgot-password/);
    await expect(page.getByRole("heading", { name: "Quên mật khẩu" })).toBeVisible();
    await expect(page.locator("input")).toHaveCount(0);
    await expect(page.locator("body")).toContainText("quản trị viên");
    await expect(page.locator("body")).toContainText("/reset-password");
    expect(calls).toEqual([]);
    await noHorizontalOverflow(page, width);

    await page.getByRole("link", { name: "Quay lại đăng nhập" }).click();
    await expect(page).toHaveURL(/\/login/);
  });

  test(`${width}px: sidebar card opens /app/guide cleanly and Library sort labels match spec`, async ({ page }) => {
    await setupAuthAndCommonRoutes(page, { signedIn: true });
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/app/study");

    // Verify F5 sort labels while keeping values
    await expect(page.locator("#che-do-sap")).toBeVisible();
    const options = await page.locator("#che-do-sap option").evaluateAll((els) =>
      els.map((el) => [el.value, el.textContent]),
    );
    expect(options).toContainEqual(["az", "Tên A–Z"]);
    expect(options).toContainEqual(["za", "Tên Z–A"]);
    expect(options).toContainEqual(["recently_opened", "Gần đây nhất"]);
    await noHorizontalOverflow(page, width);

    if (width < 1024) {
      await page.getByRole("button", { name: "Mở menu điều hướng" }).click();
    }
    const sidebar = page.locator("aside.app-sidebar");
    await expect(sidebar.locator(".app-sidebar__tip")).toContainText("Làm quen với StudyMap");
    await sidebar.getByRole("link", { name: "Xem hướng dẫn" }).click();
    await expect(page).toHaveURL(/\/app\/guide/);
    await expect(page.getByRole("heading", { name: "Hướng dẫn bắt đầu" })).toBeVisible();
    await expect(page.locator("main ol li")).toHaveCount(5);
    await noHorizontalOverflow(page, width);
  });
}

// Codex cross-review P2s: unsaved Hồ sơ edits survive a tab switch, and the notification
// switches stay disabled until the saved preferences have loaded.
test("an unsaved goal survives switching tabs and back", async ({ page }) => {
  await setupAuthAndCommonRoutes(page);
  await page.goto("/app/profile");
  await page.getByLabel("Mục tiêu hiện tại").fill("Bản nháp chưa lưu");
  await page.getByRole("tab", { name: "Giao diện" }).click();
  await page.getByRole("tab", { name: "Hồ sơ cá nhân" }).click();
  await expect(page.getByLabel("Mục tiêu hiện tại")).toHaveValue("Bản nháp chưa lưu");
});

test("notification switches wait for the saved preferences", async ({ page }) => {
  await setupAuthAndCommonRoutes(page, { prefs: { major: null, goal: null, notify: { review_due: false, ingest: true, jobs: true } } });
  let release;
  const gate = new Promise((r) => { release = r; });
  await page.route("**/api/me/preferences", async (route) => {
    if (route.request().method() === "GET") await gate;
    return route.fallback();
  });
  await page.goto("/app/profile?tab=thong-bao");
  await expect(page.getByRole("switch")).toHaveCount(0);
  release();
  const review = page.getByRole("switch", { name: "Nhắc lịch ôn" });
  await expect(review).toHaveAttribute("aria-checked", "false");
  await expect(review).toBeEnabled();
});
