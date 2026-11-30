// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { attachBranchSelectionMode } from "./mindmapBranchSelectionMode";

let handle;
afterEach(() => { handle?.detach(); handle = null; document.body.innerHTML = ""; });

function buildParent({ id, topic }) {
  const parent = document.createElement("me-parent");
  const tpc = document.createElement("me-tpc");
  tpc.nodeObj = { id, topic };
  parent.appendChild(tpc);
  return parent;
}

describe("attachBranchSelectionMode", () => {
  // V9.3 Task 6C: a web font that finishes after the markers were placed re-flows the topics
  // without a DOM mutation; the markers must be re-placed on FontFaceSet "loadingdone".
  it("re-places markers when web fonts finish loading, and stops listening on detach", async () => {
    const fonts = new EventTarget();
    const had = Object.getOwnPropertyDescriptor(document, "fonts");
    Object.defineProperty(document, "fonts", { configurable: true, value: fonts });
    try {
      const container = document.createElement("div");
      document.body.appendChild(container);
      const main = document.createElement("me-main");
      main.className = "rhs";
      const parent = buildParent({ id: "a", topic: "Alpha" });
      main.appendChild(parent);
      container.appendChild(main);
      const tpc = parent.querySelector("me-tpc");
      let width = 100;
      Object.defineProperty(tpc, "offsetLeft", { configurable: true, get: () => 0 });
      Object.defineProperty(tpc, "offsetWidth", { configurable: true, get: () => width });
      handle = attachBranchSelectionMode(container, { isActiveRef: { current: true }, isSelectedFn: () => false, onToggle: vi.fn() });
      const check = () => container.querySelector("me-export-check");
      expect(check().style.left).toContain("100px");
      width = 124; // the web font arrived: the topic is wider now
      fonts.dispatchEvent(new Event("loadingdone"));
      expect(check().style.left).toContain("124px");
      handle.detach(); handle = null;
      width = 150;
      fonts.dispatchEvent(new Event("loadingdone")); // no listener left: nothing throws or re-adds
      expect(container.querySelector("me-export-check")).toBeNull();
    } finally {
      if (had) Object.defineProperty(document, "fonts", had); else delete document.fonts;
    }
  });

  // XB-7 review (Codex P3): MindElixir replaces topics inside the same container. Each topic is
  // observed once (re-observing one restarts its observation and re-fires the callback, which
  // calls scan again), and a topic that left the DOM is unobserved instead of piling up.
  it("observes each topic once and unobserves topics that were replaced", async () => {
    const calls = [];
    const Had = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe(el) { calls.push(["observe", el]); }
      unobserve(el) { calls.push(["unobserve", el]); }
      disconnect() { calls.push(["disconnect"]); }
    };
    try {
      const container = document.createElement("div");
      document.body.appendChild(container);
      const first = buildParent({ id: "a", topic: "Alpha" });
      container.appendChild(first);
      const tpcA = first.querySelector("me-tpc");
      handle = attachBranchSelectionMode(container, { isActiveRef: { current: true }, isSelectedFn: () => false, onToggle: vi.fn() });
      handle.resync();
      handle.resync();
      expect(calls.filter(([op, el]) => op === "observe" && el === tpcA)).toHaveLength(1);

      first.replaceWith(buildParent({ id: "b", topic: "Beta" })); // MindElixir re-render
      handle.resync();
      const tpcB = container.querySelector("me-tpc");
      expect(calls).toContainEqual(["unobserve", tpcA]);
      expect(calls.filter(([op, el]) => op === "observe" && el === tpcB)).toHaveLength(1);
    } finally {
      globalThis.ResizeObserver = Had;
    }
  });

  // Codex delta P3: pruning must also run while selection mode is inactive, and a topic that left
  // this container (moved elsewhere, still connected) is no longer ours to observe.
  it.each([
    ["replaced while the mode is inactive", (first, _container, isActiveRef) => {
      isActiveRef.current = false;
      first.replaceWith(buildParent({ id: "b", topic: "Beta" }));
    }],
    ["moved out of this container", (first) => { document.body.appendChild(first); }],
  ])("unobserves a topic %s", async (_name, change) => {
    const calls = [];
    const Had = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe(el) { calls.push(["observe", el]); }
      unobserve(el) { calls.push(["unobserve", el]); }
      disconnect() { calls.push(["disconnect"]); }
    };
    try {
      const container = document.createElement("div");
      document.body.appendChild(container);
      const first = buildParent({ id: "a", topic: "Alpha" });
      container.appendChild(first);
      const tpcA = first.querySelector("me-tpc");
      const isActiveRef = { current: true };
      handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle: vi.fn() });
      change(first, container, isActiveRef);
      handle.resync();
      expect(calls).toContainEqual(["unobserve", tpcA]);
    } finally {
      globalThis.ResizeObserver = Had;
    }
  });

  it("injects no checkbox while inactive", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: false };
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle: vi.fn() });
    await Promise.resolve();
    expect(container.querySelector("me-export-check")).toBeNull();
  });

  it("injects a checkbox per node once active, reflecting current selection", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: true };
    const selected = new Set(["a"]);
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: (id) => selected.has(id), onToggle: vi.fn() });
    await Promise.resolve();
    const check = container.querySelector("me-export-check");
    expect(check).toBeTruthy();
    expect(check.getAttribute("role")).toBe("checkbox");
    expect(check.getAttribute("aria-checked")).toBe("true");
  });

  it("clicking the checkbox calls onToggle with the node id and does not bubble further", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: true };
    const onToggle = vi.fn();
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle });
    await Promise.resolve();

    const outerClick = vi.fn();
    document.body.addEventListener("click", outerClick);
    container.querySelector("me-export-check").dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(onToggle).toHaveBeenCalledWith("a");
    expect(outerClick).not.toHaveBeenCalled();
    document.body.removeEventListener("click", outerClick);
  });

  it("keeps the clicked marker id when the pointer is only inside its hitbox, even if a parent dot is geometrically nearer", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "parent", topic: "Parent" }));
    container.appendChild(buildParent({ id: "child", topic: "Child" }));
    const onToggle = vi.fn();
    handle = attachBranchSelectionMode(container, {
      isActiveRef: { current: true },
      isSelectedFn: () => false,
      onToggle,
    });
    await Promise.resolve();

    const parentCheck = container.querySelector('me-export-check[data-node-id="parent"]');
    const childCheck = container.querySelector('me-export-check[data-node-id="child"]');
    parentCheck.querySelector(".mm-export-check__dot").getBoundingClientRect = () => ({
      left: 55, right: 65, top: 45, bottom: 55, width: 10, height: 10,
    });
    childCheck.querySelector(".mm-export-check__dot").getBoundingClientRect = () => ({
      left: 75, right: 85, top: 45, bottom: 55, width: 10, height: 10,
    });

    // The browser targeted the child's 40px host. The pointer is not inside
    // either visible dot, so proximity to the parent must not rewrite the
    // explicit user pick from child -> parent.
    childCheck.dispatchEvent(new MouseEvent("click", {
      bubbles: true,
      clientX: 68,
      clientY: 50,
    }));

    expect(onToggle).toHaveBeenCalledWith("child");
  });

  it("routes an overlapping host click to the visible dot that actually contains the pointer", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "parent", topic: "Parent" }));
    container.appendChild(buildParent({ id: "child", topic: "Child" }));
    const onToggle = vi.fn();
    handle = attachBranchSelectionMode(container, {
      isActiveRef: { current: true },
      isSelectedFn: () => false,
      onToggle,
    });
    await Promise.resolve();

    const parentCheck = container.querySelector('me-export-check[data-node-id="parent"]');
    const childCheck = container.querySelector('me-export-check[data-node-id="child"]');
    parentCheck.querySelector(".mm-export-check__dot").getBoundingClientRect = () => ({
      left: 55, right: 65, top: 45, bottom: 55, width: 10, height: 10,
    });
    childCheck.querySelector(".mm-export-check__dot").getBoundingClientRect = () => ({
      left: 75, right: 85, top: 45, bottom: 55, width: 10, height: 10,
    });

    // A large child host is on top, but the pointer is visibly inside the
    // parent's dot. This is the only case where host ownership is overridden.
    childCheck.dispatchEvent(new MouseEvent("click", {
      bubbles: true,
      clientX: 60,
      clientY: 50,
    }));

    expect(onToggle).toHaveBeenCalledWith("parent");
  });

  it("clicking the node's own label (me-tpc) ALSO toggles selection, and suppresses the click from reaching mind-elixir's own listeners", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: true };
    const onToggle = vi.fn();
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle });
    await Promise.resolve();

    const outerClick = vi.fn();
    document.body.addEventListener("click", outerClick);
    container.querySelector("me-tpc").dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(onToggle).toHaveBeenCalledWith("a");
    expect(outerClick).not.toHaveBeenCalled(); // stopPropagation reached before mind-elixir's own bubble-phase handler would
    document.body.removeEventListener("click", outerClick);
  });

  it("suppresses pointerdown on the label without toggling (avoids a double-toggle alongside the click)", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: true };
    const onToggle = vi.fn();
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle });
    await Promise.resolve();

    const outerDown = vi.fn();
    document.body.addEventListener("pointerdown", outerDown);
    container.querySelector("me-tpc").dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
    expect(onToggle).not.toHaveBeenCalled();
    expect(outerDown).not.toHaveBeenCalled();
    document.body.removeEventListener("pointerdown", outerDown);
  });

  it("does nothing when inactive — clicking the label does not toggle and does not suppress", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: false };
    const onToggle = vi.fn();
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle });
    await Promise.resolve();

    const outerClick = vi.fn();
    document.body.addEventListener("click", outerClick);
    container.querySelector("me-tpc").dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(onToggle).not.toHaveBeenCalled();
    expect(outerClick).toHaveBeenCalledTimes(1); // not suppressed — reaches normal listeners
    document.body.removeEventListener("click", outerClick);
  });

  it("resync() updates an already-rendered checkbox's aria-checked without any DOM mutation (external selection change, e.g. clear-all)", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: true };
    let selected = new Set(["a"]);
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: (id) => selected.has(id), onToggle: vi.fn() });
    await Promise.resolve();
    expect(container.querySelector("me-export-check").getAttribute("aria-checked")).toBe("true");

    selected = new Set(); // e.g. a "Xóa chọn" button clearing React state — no DOM change at all
    handle.resync();
    expect(container.querySelector("me-export-check").getAttribute("aria-checked")).toBe("false");
  });

  it("resync() after isActiveRef flips to false removes every already-injected checkbox (mode-off cleanup, not just 'no new ones')", async () => {
    // Root cause this guards: `scan()` used to just `return` when inactive,
    // which correctly stopped creating NEW checkboxes but left whatever was
    // already in the DOM untouched — turning selection mode off (the
    // dialog's own "Tiếp tục"/"Hủy" buttons, which flip isActiveRef then
    // call resync()) left every already-rendered `<me-export-check>` sitting
    // on the live canvas, fully clickable once the separate pointer-events
    // bug was fixed. The "injects no checkbox while inactive" test above
    // only covers starting inactive — this covers the actual transition.
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: true };
    handle = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle: vi.fn() });
    await Promise.resolve();
    expect(container.querySelector("me-export-check")).toBeTruthy();

    isActiveRef.current = false; // e.g. "Tiếp tục"/"Hủy" setting selectionModeActive(false)
    handle.resync();
    expect(container.querySelector("me-export-check")).toBeNull();
  });

  it("detach() removes every injected checkbox and stops further decoration", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    container.appendChild(buildParent({ id: "a", topic: "Alpha" }));
    const isActiveRef = { current: true };
    const h = attachBranchSelectionMode(container, { isActiveRef, isSelectedFn: () => false, onToggle: vi.fn() });
    await Promise.resolve();
    expect(container.querySelector("me-export-check")).toBeTruthy();
    h.detach();
    expect(container.querySelector("me-export-check")).toBeNull();
    handle = null;
  });
});
