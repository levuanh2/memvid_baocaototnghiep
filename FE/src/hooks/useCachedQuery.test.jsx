// @vitest-environment jsdom
// Codex review #281 (2026-12-10), rounds 1 and 2: what is shown belongs to the token it was
// loaded with, and an answer that crossed an account switch or a write is never drawn.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { clearToken, setToken } from "../auth/tokenStore";
import { cachedEndpoint, markAllStale } from "../utils/apiCache";
import { OutdatedAnswerError, useCachedQuery } from "./useCachedQuery";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
afterEach(() => { act(() => root?.unmount()); host?.remove(); localStorage.clear(); });

const flush = () => act(async () => { for (let i = 0; i < 5; i += 1) await new Promise((r) => setTimeout(r, 0)); });

function setup() {
  const answers = [];
  const load = vi.fn(() => new Promise((resolve) => answers.push(resolve)));
  const read = cachedEndpoint(() => "/api/x", load);
  let seen;
  function Probe() { seen = useCachedQuery(read); return null; }
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  return { answers, load, render: () => act(async () => root.render(<Probe />)), seen: () => seen };
}

it("account A's answer on screen is dropped as soon as the token becomes B", async () => {
  setToken("token-a");
  const t = setup();
  await t.render();
  await act(async () => { t.answers[0]({ owner: "a" }); });
  await flush();
  expect(t.seen().data).toEqual({ owner: "a" });

  await act(async () => { setToken("token-b"); });
  expect(t.seen().data).toBeUndefined(); // same render as the switch, before B's answer
  expect(t.seen().loading).toBe(true);
  await flush();
  expect(t.load).toHaveBeenCalledTimes(2);
  await act(async () => { t.answers[1]({ owner: "b" }); });
  await flush();
  expect(t.seen().data).toEqual({ owner: "b" });
});

it("logout drops what is shown", async () => {
  setToken("token-a");
  const t = setup();
  await t.render();
  await act(async () => { t.answers[0]({ owner: "a" }); });
  await flush();
  await act(async () => { clearToken(); });
  expect(t.seen().data).toBeUndefined();
});

it("another tab switching the account drops what is shown", async () => {
  setToken("token-a");
  const t = setup();
  await t.render();
  await act(async () => { t.answers[0]({ owner: "a" }); });
  await flush();
  await act(async () => {
    localStorage.setItem("memvid-token", "token-b");
    window.dispatchEvent(new StorageEvent("storage", { key: "memvid-token" }));
  });
  expect(t.seen().data).toBeUndefined();
});

it("an answer that crossed an account switch is not drawn; B's is", async () => {
  setToken("token-a");
  const t = setup();
  await t.render();
  await act(async () => { setToken("token-b"); });
  await act(async () => { t.answers[0]({ owner: "a" }); });
  await flush();
  expect(t.seen().data).toBeUndefined();
  const last = t.answers.length - 1;
  await act(async () => { t.answers[last]({ owner: "b" }); });
  await flush();
  expect(t.seen().data).toEqual({ owner: "b" });
});

it("an answer that crossed a write is replaced by a fresh read", async () => {
  setToken("token-a");
  const t = setup();
  await t.render();
  markAllStale();
  await act(async () => { t.answers[0]({ v: "before write" }); });
  await flush();
  expect(t.seen().data).toBeUndefined();
  await act(async () => { t.answers[1]({ v: "after write" }); });
  await flush();
  expect(t.seen().data).toEqual({ v: "after write" });
});

it("after two outdated answers it shows an error, never the outdated answer", async () => {
  setToken("token-a");
  const t = setup();
  await t.render();
  for (let i = 0; i < 3; i += 1) {
    markAllStale();
    await act(async () => { t.answers[i]({ v: `outdated ${i}` }); });
    await flush();
  }
  expect(t.load).toHaveBeenCalledTimes(3);
  expect(t.seen().data).toBeUndefined();
  expect(t.seen().error).toBeInstanceOf(OutdatedAnswerError);
});
