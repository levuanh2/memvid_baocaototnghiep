import { describe, expect, it, vi } from "vitest";
import { installStaleChunkReload, shouldReloadForStaleChunk } from "./staleChunkReload";

function memoryStorage() {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, v) };
}

describe("stale chunk reload", () => {
  it("reloads once, then not again inside 30 s, then again after", () => {
    const s = memoryStorage();
    expect(shouldReloadForStaleChunk(s, 1_000_000)).toBe(true);
    expect(shouldReloadForStaleChunk(s, 1_010_000)).toBe(false);
    expect(shouldReloadForStaleChunk(s, 1_031_000)).toBe(true);
  });

  it("never reloads when sessionStorage is unusable", () => {
    const broken = { getItem: () => { throw new Error("denied"); }, setItem: () => {} };
    expect(shouldReloadForStaleChunk(broken, 1)).toBe(false);
  });

  it("reloads the page on vite:preloadError", () => {
    const listeners = {};
    const win = {
      sessionStorage: memoryStorage(),
      location: { reload: vi.fn() },
      addEventListener: (name, fn) => { listeners[name] = fn; },
    };
    installStaleChunkReload(win);
    const event = { preventDefault: vi.fn() };
    listeners["vite:preloadError"](event);
    expect(event.preventDefault).toHaveBeenCalled();
    expect(win.location.reload).toHaveBeenCalledTimes(1);
    listeners["vite:preloadError"]({ preventDefault: vi.fn() });
    expect(win.location.reload).toHaveBeenCalledTimes(1);
  });
});
