// @vitest-environment jsdom
// Codex review #281 round 2: a burst of 401s for one expired token signs out once, and a late
// 401 from an earlier session never signs out the account that replaced it.
import { afterEach, expect, it, vi } from "vitest";
import { installUnauthorizedHandler } from "../auth/authEvents";
import { getToken, setToken } from "../auth/tokenStore";
import { apiFetch } from "./api";

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

it("seven 401s for the same token sign out once", async () => {
  setToken("expired");
  const answers = [];
  vi.stubGlobal("fetch", vi.fn(() => new Promise((r) => answers.push(r))));
  const signout = vi.fn();
  const off = installUnauthorizedHandler(signout);
  const calls = Array.from({ length: 7 }, (_, i) => apiFetch(`/api/x${i}`));
  for (const r of answers) r(new Response("{}", { status: 401 }));
  await Promise.all(calls);
  off();
  expect(signout).toHaveBeenCalledTimes(1);
  expect(getToken()).toBeNull();
});

it("a late 401 of account A does not sign out account B", async () => {
  setToken("token-a");
  let answer;
  vi.stubGlobal("fetch", vi.fn(() => new Promise((r) => { answer = r; })));
  const signout = vi.fn();
  const off = installUnauthorizedHandler(signout);
  const call = apiFetch("/api/x");
  setToken("token-b");
  answer(new Response("{}", { status: 401 }));
  await call;
  off();
  expect(signout).not.toHaveBeenCalled();
  expect(getToken()).toBe("token-b");
});

it("a late /auth/me 401 for account A keeps account B's token (round 5)", async () => {
  setToken("token-a");
  let answer;
  vi.stubGlobal("fetch", vi.fn(() => new Promise((r) => { answer = r; })));
  const { getCurrentUser } = await import("./api");
  const call = getCurrentUser();
  setToken("token-b");
  answer(new Response("{}", { status: 401 }));
  expect(await call).toBeNull();
  expect(getToken()).toBe("token-b");
});
