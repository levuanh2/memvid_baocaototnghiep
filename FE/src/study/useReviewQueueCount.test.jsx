// @vitest-environment jsdom
// Perf (2026-12-10): the sidebar badge reuses a fresh cached queue instead of asking again,
// and a review change still asks the network.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { getReviewQueue } from "../utils/v7Api";
import { REVIEW_CHANGED, useReviewQueueCount } from "./useReviewQueueCount";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
afterEach(() => { act(() => root?.unmount()); host?.remove(); vi.unstubAllGlobals(); localStorage.clear(); });

const flush = () => act(async () => { for (let i = 0; i < 5; i += 1) await new Promise((r) => setTimeout(r, 0)); });

it("uses a fresh cached queue, asks again on a review change", async () => {
  localStorage.setItem("memvid-token", "token-a");
  const fetchMock = vi.fn(async () => new Response(JSON.stringify({ items: [{ id: 1 }, { id: 2 }] }), { status: 200, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  await getReviewQueue(); // prefetch / page already asked
  expect(fetchMock).toHaveBeenCalledTimes(1);

  let seen;
  function Probe() { seen = useReviewQueueCount(true); return null; }
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(<Probe />));
  await flush();
  expect(seen).toBe(2);
  expect(fetchMock).toHaveBeenCalledTimes(1);

  await act(async () => { window.dispatchEvent(new Event(REVIEW_CHANGED)); });
  await flush();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
