// @vitest-environment jsdom
// Perf (Phase I, 2026-12-09): overlapping identical GETs share one request, per account, and
// nothing outlives the request (no cache). See the comment above `inflight` in v7Api.js.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getReviewQueue, markReviewed } from "./v7Api";

let pending;
beforeEach(() => {
  pending = [];
  vi.stubGlobal("fetch", vi.fn(() => new Promise((resolve) => {
    pending.push(() => resolve(new Response(JSON.stringify({ items: [{ id: "r1" }] }), { status: 200 })));
  })));
  localStorage.setItem("memvid-token", "token-a");
});
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });
const settle = async () => { pending.splice(0).forEach((f) => f()); await new Promise((r) => setTimeout(r, 0)); };

it("overlapping calls share one request and both get the items", async () => {
  const a = getReviewQueue();
  const b = getReviewQueue();
  expect(fetch).toHaveBeenCalledTimes(1);
  await settle();
  expect(await a).toEqual([{ id: "r1" }]);
  expect(await b).toEqual([{ id: "r1" }]);
});

it("a request made for one account is never shared with another", async () => {
  const a = getReviewQueue();
  localStorage.setItem("memvid-token", "token-b");
  const b = getReviewQueue();
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch.mock.calls[1][1].headers.Authorization).toBe("Bearer token-b");
  await settle();
  await Promise.all([a, b]);
});

it("is not a cache: a call after the first one settled sends a new request", async () => {
  const a = getReviewQueue();
  await settle();
  await a;
  const b = getReviewQueue();
  expect(fetch).toHaveBeenCalledTimes(2);
  await settle();
  await b;
});

it("a read that starts after a mutation finished does not join a read from before it", async () => {
  const before = getReviewQueue();
  const done = markReviewed("r1");
  pending[1](); // the mutation finishes first; the old read is still in flight
  await done;
  const after = getReviewQueue();
  expect(fetch).toHaveBeenCalledTimes(3);
  await settle();
  await Promise.all([before, after]);
});

it("a read issued while a mutation is running does not join a read from before it", async () => {
  const before = getReviewQueue();
  const done = markReviewed("r1"); // still in flight
  const during = getReviewQueue();
  expect(fetch).toHaveBeenCalledTimes(3);
  await settle();
  await Promise.all([before, done, during]);
});
