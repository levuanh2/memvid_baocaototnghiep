// V7 gap (docs/v7/TASKS-gap.md C1, C2): four-stat row and mastery chart on Tiến độ, the
// flip-card session and "Điều chỉnh lịch" on Ôn tập. Real response shapes, no overflow.
import { test, expect } from "@playwright/test";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
const SHOTS = process.env.V7_SHOTS_DIR;

const ATTEMPTS = [
  { attempt_id: "a3", quiz_title: "Ôn lập lịch", status: "graded", percentage: 80, submitted_at: "2026-12-06T09:00:00Z" },
  { attempt_id: "a1", quiz_title: "Kiểm tra chương 1", status: "graded", percentage: 45, submitted_at: "2026-12-01T09:00:00Z" },
  { attempt_id: "a2", quiz_title: "Kiểm tra chương 2", status: "graded", percentage: 62.5, submitted_at: "2026-12-03T09:00:00Z" },
];
const QUEUE = [
  { id: "i1", topic: "Lập lịch CPU", document_title: "Hệ điều hành", status: "critical_gap", est_minutes: 10,
    attempt_id: "a1", reason: "Sai 3/4 câu về Round Robin.", review_tasks: ["Vẽ lại sơ đồ Gantt", "So sánh FCFS và SJF"] },
  { id: "i2", topic: "Bộ nhớ ảo", document_title: "Hệ điều hành", status: "review_needed", est_minutes: 5, attempt_id: "a1" },
];
const WEEK = { days: Array.from({ length: 7 }, (_, i) => ({ date: `2026-12-0${i + 1}`, minutes: i === 2 ? 12 : i === 4 ? 8 : 0, events: 0 })) };

async function open(page, path, width) {
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => localStorage.setItem("memvid-token", "fixture-token"));
  const posts = [];
  await page.route(/localhost:8080\//, (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (req.method() === "POST") posts.push({ p, body: req.postData() });
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "qa@example.test", display_name: "QA", provider: "local" } }));
    if (p === "/api/progress/overview") return route.fulfill(json({ document_count: 4, average_percentage: 62.5 }));
    if (p === "/api/progress/concepts") return route.fulfill(json({ concepts: [] }));
    if (p === "/api/progress/attempts") return route.fulfill(json({ attempts: ATTEMPTS }));
    if (p === "/api/progress/weekly") return route.fulfill(json(WEEK));
    if (p === "/api/review/queue") return route.fulfill(json({ items: QUEUE }));
    if (p === "/api/review/calendar") return route.fulfill(json({ days: [] }));
    if (p === "/api/library") return route.fulfill(json({ documents: [], collections: [] }));
    return route.fulfill(json({}));
  });
  await page.goto(path);
  return posts;
}

const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

for (const width of [390, 1440]) {
  test(`${width}px: progress shows the four real numbers and the mastery chart`, async ({ page }) => {
    await open(page, "/app/study/progress", width);
    const row = page.locator(".stat-row");
    await expect(row.locator('[data-stat="documents"] dd')).toHaveText("4");
    await expect(row.locator('[data-stat="week"] dd')).toHaveText("20 phút");
    await expect(row.locator('[data-stat="due"] dd')).toHaveText("2");
    await expect(row.locator('[data-stat="mastery"] dd')).toHaveText("63%");
    const chart = page.getByRole("img", { name: "Điểm qua 3 bài đã chấm: từ 45% đến 80%" });
    await expect(chart).toBeVisible();
    await expect(chart.locator("circle")).toHaveCount(3);
    expect(await noOverflow(page)).toBe(true);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/progress-${width}.png`, fullPage: true });
  });

  test(`${width}px: review session flips a card, then moves on after "Đã ôn"`, async ({ page }) => {
    const posts = await open(page, "/app/study/review", width);
    await page.getByRole("button", { name: "Bắt đầu phiên ôn" }).click();
    const session = page.locator("#rv-session");
    await expect(session.getByRole("heading", { name: "Lập lịch CPU" })).toBeFocused();
    await session.getByRole("button", { name: "Lật thẻ" }).click();
    await expect(session.getByRole("group", { name: "Mặt sau: Lập lịch CPU" })).toBeFocused();
    await expect(session.getByText("Sai 3/4 câu về Round Robin.")).toBeVisible();
    expect(await noOverflow(page)).toBe(true);
    if (SHOTS) {
      await page.waitForTimeout(600); // let the flip finish before the picture
      await page.screenshot({ path: `${SHOTS}/review-flipped-${width}.png`, fullPage: true });
    }
    await session.getByRole("button", { name: "Đã ôn" }).click();
    await expect(session.getByRole("heading", { name: "Bộ nhớ ảo" })).toBeVisible();
    expect(posts.some((x) => x.p === "/api/review/items/i1/reviewed")).toBe(true);
  });

  test(`${width}px: "Điều chỉnh lịch" posts the chosen day`, async ({ page }) => {
    const posts = await open(page, "/app/study/review", width);
    await page.getByRole("button", { name: "Điều chỉnh lịch Lập lịch CPU" }).click();
    const date = page.getByLabel("Ôn lại vào ngày");
    await expect(date).toBeVisible();
    expect(await noOverflow(page)).toBe(true);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/review-move-${width}.png`, fullPage: true });
    const day = await date.getAttribute("min");
    await page.getByRole("button", { name: "Lưu lịch" }).click();
    await expect(page.locator("#rv-queue")).not.toContainText("Lập lịch CPU");
    const sent = posts.find((x) => x.p === "/api/review/items/i1/reschedule");
    expect(JSON.parse(sent.body)).toEqual({ due_date: day });
  });
}
