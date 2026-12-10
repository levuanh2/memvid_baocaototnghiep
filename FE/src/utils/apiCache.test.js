// @vitest-environment jsdom
// Per-account read cache (perf, 2026-12-10): what a page may draw before the network answers.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MAX_ENTRIES, cachedGet, peek } from "./apiCache";
import { deleteDocument, getLibrary, patchDocument } from "./studyApi";
import { getReviewQueue } from "./v7Api";

let pending;
const body = (docs) => JSON.stringify({ documents: docs, items: [{ id: "r1" }] });
beforeEach(() => {
  pending = [];
  vi.stubGlobal("fetch", vi.fn((url) => new Promise((resolve) => {
    pending.push({ url: String(url), resolve: (docs = [{ document_id: "d1" }]) => resolve(new Response(body(docs), { status: 200 })) });
  })));
  localStorage.setItem("memvid-token", "token-a");
});
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });
const flush = () => new Promise((r) => setTimeout(r, 0));

it("stores the last answer so a page can draw it without the network", async () => {
  expect(getLibrary.peek()).toBeUndefined();
  const p = getLibrary();
  pending[0].resolve();
  await p;
  expect(getLibrary.peek()).toEqual([{ document_id: "d1" }]);
  expect(getLibrary.peek({ kemBoSuuTap: true }).documents).toEqual([{ document_id: "d1" }]);
  expect(getLibrary.isFresh()).toBe(true);
});

it("a call still asks the network even when an answer is stored", async () => {
  const a = getReviewQueue();
  pending[0].resolve();
  await a;
  const b = getReviewQueue();
  expect(fetch).toHaveBeenCalledTimes(2);
  pending[1].resolve();
  await b;
});

it("another account never sees the first account's answers", async () => {
  const p = getLibrary();
  pending[0].resolve();
  await p;
  localStorage.setItem("memvid-token", "token-b");
  expect(getLibrary.peek()).toBeUndefined();
  localStorage.setItem("memvid-token", "token-a");
  expect(getLibrary.peek()).toBeUndefined(); // the switch emptied it; nothing comes back
});

it("an answer for the previous account that arrives after the switch is not stored", async () => {
  const late = getLibrary();
  localStorage.setItem("memvid-token", "token-b");
  const fresh = getLibrary(); // token-b's own request
  expect(fetch).toHaveBeenCalledTimes(2);
  pending[0].resolve([{ document_id: "a-secret" }]);
  await late;
  expect(getLibrary.peek()).toBeUndefined();
  pending[1].resolve([{ document_id: "b1" }]);
  await fresh;
  expect(getLibrary.peek()).toEqual([{ document_id: "b1" }]);
});

it("a logout (no token) empties the cache", async () => {
  const p = getLibrary();
  pending[0].resolve();
  await p;
  localStorage.removeItem("memvid-token");
  expect(getLibrary.peek()).toBeUndefined();
});

it("an edit keeps the old answer on screen but marks it stale", async () => {
  const p = getLibrary();
  pending[0].resolve();
  await p;
  const edit = patchDocument("d1", { display_name: "Mới" });
  pending[1].resolve();
  await edit;
  expect(getLibrary.peek()).toEqual([{ document_id: "d1" }]);
  expect(getLibrary.isFresh()).toBe(false);
});

it("a delete forgets stored answers so a removed document cannot flash back", async () => {
  const p = getLibrary();
  pending[0].resolve();
  await p;
  const del = deleteDocument("d1");
  pending[1].resolve();
  await del;
  expect(getLibrary.peek()).toBeUndefined();
});

it("a read that was in flight during a write does not store its older answer", async () => {
  const before = getLibrary();
  const edit = patchDocument("d1", { pinned: true });
  pending[1].resolve();
  await edit;
  pending[0].resolve([{ document_id: "old" }]);
  await before;
  expect(getLibrary.peek()).toBeUndefined();
});

it("keeps at most MAX_ENTRIES answers, dropping the least recently stored", async () => {
  const load = (path) => Promise.resolve(path);
  for (let i = 0; i <= MAX_ENTRIES; i += 1) await cachedGet(`/x/${i}`, load);
  await flush();
  expect(peek("/x/0")).toBeUndefined();
  expect(peek(`/x/${MAX_ENTRIES}`)).toBe(`/x/${MAX_ENTRIES}`);
});
