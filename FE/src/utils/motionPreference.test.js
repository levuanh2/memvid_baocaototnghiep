// @vitest-environment jsdom
// V93-F4 (P13): a motion preference saved in this browser, which also follows the OS setting.
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { MOTION_KEY, readMotionPreference, writeMotionPreference, applyMotionPreference, reducedMotionActive } from "./motionPreference";

let osReduce = false;
const listeners = new Set();
beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-motion");
  osReduce = false;
  window.matchMedia = vi.fn(() => ({
    get matches() { return osReduce; },
    addEventListener: (_t, fn) => listeners.add(fn),
    removeEventListener: (_t, fn) => listeners.delete(fn),
  }));
});
afterEach(() => { vi.restoreAllMocks(); listeners.clear(); });

describe("motion preference", () => {
  it("defaults to following the system, and the system decides", () => {
    expect(readMotionPreference()).toBe("system");
    expect(reducedMotionActive("system")).toBe(false);
    osReduce = true;
    expect(reducedMotionActive("system")).toBe(true);
  });

  it("'reduce' reduces whatever the system says; there is no override that undoes the OS setting", () => {
    osReduce = false;
    expect(reducedMotionActive("reduce")).toBe(true);
    localStorage.setItem(MOTION_KEY, "full");
    expect(readMotionPreference()).toBe("system");
  });

  it("is saved in this browser and read back; unknown values fall back to system", () => {
    expect(writeMotionPreference("reduce")).toBe(true);
    expect(localStorage.getItem(MOTION_KEY)).toBe("reduce");
    expect(readMotionPreference()).toBe("reduce");
    localStorage.setItem(MOTION_KEY, "weird");
    expect(readMotionPreference()).toBe("system");
    expect(writeMotionPreference("system")).toBe(true);
    expect(localStorage.getItem(MOTION_KEY)).toBeNull();
  });

  it("reports a refused save instead of claiming it", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("blocked", "SecurityError"); });
    expect(writeMotionPreference("reduce")).toBe(false);
  });

  it("keeps a refused choice for this page, so the OS change listener and other readers still see it (#232 review P2)", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("blocked", "SecurityError"); });
    writeMotionPreference("reduce");
    expect(readMotionPreference()).toBe("reduce");
    osReduce = false;
    applyMotionPreference(readMotionPreference());
    expect(document.documentElement.dataset.motion).toBe("reduce");
  });

  it("marks the document so CSS can stop animations", () => {
    applyMotionPreference("reduce");
    expect(document.documentElement.dataset.motion).toBe("reduce");
    applyMotionPreference("system");
    expect(document.documentElement.dataset.motion).toBe("full");
    osReduce = true;
    applyMotionPreference("system");
    expect(document.documentElement.dataset.motion).toBe("reduce");
  });
});
