// @vitest-environment jsdom
// Codex review #281 (2026-12-10): an answer that was in flight while the account changed or a write
// went out must not be drawn; the read is made again.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { cachedEndpoint, markAllStale } from "../utils/apiCache";
import { useCachedQuery } from "./useCachedQuery";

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

it("an answer that crossed an account switch is not drawn; the read is made again", async () => {
  localStorage.setItem("memvid-token", "token-a");
  const t = setup();
  await t.render();
  expect(t.load).toHaveBeenCalledTimes(1);
  localStorage.setItem("memvid-token", "token-b");
  await act(async () => { t.answers[0]({ owner: "a" }); });
  await flush();
  expect(t.seen().data).toBeUndefined();
  expect(t.load).toHaveBeenCalledTimes(2);
  await act(async () => { t.answers[1]({ owner: "b" }); });
  await flush();
  expect(t.seen().data).toEqual({ owner: "b" });
});

it("an answer that crossed a write is replaced by a fresh read", async () => {
  localStorage.setItem("memvid-token", "token-a");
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
