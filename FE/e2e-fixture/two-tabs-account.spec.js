// PR 281 (2026-12-10): two tabs of the real app (Vite dev server, API mocked). What the user sees
// in tab 1 when tab 2 signs out, signs back in as the same person, or signs in as someone else.
// A marker on `window` tells "same page kept" (marker still there) from "page reloaded" (gone).
import { test, expect } from "@playwright/test";

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });
const USERS = { a: { id: "u-a", email: "a@example.test", display_name: "An" }, b: { id: "u-b", email: "b@example.test", display_name: "Bình" } };

async function twoTabs(context) {
  await context.route(/localhost:8080\//, (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    const token = (req.headers().authorization || "").replace(/^Bearer /, "");
    const who = token.startsWith("token-a") ? USERS.a : token.startsWith("token-b") ? USERS.b : null;
    if (p === "/auth/me") return route.fulfill(who ? json({ user: { ...who, provider: "local" } }) : json({ detail: "unauthorized" }, 401));
    if (p === "/usage/me") return route.fulfill(json({ plan: "free", used: 0, reserved: 0, limit: 10000, remaining: 10000, percentage: 0, breakdown: {} }));
    return route.fulfill(json({}));
  });
  const tab1 = await context.newPage();
  await tab1.goto("/");
  await tab1.evaluate(() => localStorage.setItem("memvid-token", "token-a1"));
  await tab1.goto("/app/profile");
  await expect(tab1.getByRole("heading", { level: 1 })).toBeVisible();
  await tab1.evaluate(() => { window.__samePage = true; });
  const tab2 = await context.newPage();
  await tab2.goto("/");
  return { tab1, tab2 };
}
const samePage = (tab) => tab.evaluate(() => window.__samePage === true);
const setToken = (tab, t) => tab.evaluate((v) => (v ? localStorage.setItem("memvid-token", v) : localStorage.removeItem("memvid-token")), t);

test("sign out in tab 2, then back in as the same person: tab 1 is covered, then returns unchanged", async ({ context }) => {
  const { tab1, tab2 } = await twoTabs(context);
  await setToken(tab2, null);
  await expect(tab1.getByText("Bạn đã đăng xuất ở một tab khác")).toBeVisible();
  await expect(tab1.getByRole("button", { name: "Đăng nhập ở tab này" })).toBeVisible();
  expect(await samePage(tab1)).toBe(true);
  await setToken(tab2, "token-a2");
  await expect(tab1.getByText("Bạn đã đăng xuất ở một tab khác")).toBeHidden();
  expect(await samePage(tab1)).toBe(true);
});

test("tab 2 signs in as someone else: tab 1 reloads as that person", async ({ context }) => {
  const { tab1, tab2 } = await twoTabs(context);
  await setToken(tab2, null);
  await expect(tab1.getByText("Bạn đã đăng xuất ở một tab khác")).toBeVisible();
  await Promise.all([tab1.waitForEvent("load"), setToken(tab2, "token-b")]);
  expect(await samePage(tab1)).toBe(false);
  await expect(tab1.getByText("Bạn đã đăng xuất ở một tab khác")).toBeHidden();
});

test("signed out in tab 2 and never back: 'Đăng nhập ở tab này' goes to the login page", async ({ context }) => {
  const { tab1, tab2 } = await twoTabs(context);
  await setToken(tab2, null);
  await tab1.getByRole("button", { name: "Đăng nhập ở tab này" }).click();
  await expect(tab1).toHaveURL(/\/login/);
});
