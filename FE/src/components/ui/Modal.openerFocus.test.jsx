// @vitest-environment jsdom
//
// A11Y-5 (V9.3 final QA): closing a dialog returns focus to the control that opened it, also in
// Safari/WebKit, where a mouse click does not focus a <button> (and a mousedown on it even blurs
// whatever had focus). The dialog used to remember `document.activeElement` at open, which there is
// <body>. This simulates WebKit: pointerdown on the trigger, no focus, then open and close.
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";
import Modal from "./Modal";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container, root;
afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove(); container = null; root = null;
});

function Harness() {
  const [open, setOpen] = useState(false);
  window.__openModalProgrammatically = () => setOpen(true); // e.g. a timer or a server event
  return (
    <>
      <button type="button" id="other">Khác</button>
      <button type="button" id="trigger" onClick={() => setOpen(true)}>Mở</button>
      <Modal open={open} title="Hộp thoại" onClose={() => setOpen(false)}><button type="button">Bên trong</button></Modal>
    </>
  );
}

async function mount() {
  container = document.createElement("div"); document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(<Harness />));
  return container.querySelector("#trigger");
}

// WebKit: pointerdown does not focus a button; the click still fires.
const webkitClick = (el) => act(async () => {
  el.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true }));
  el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
  el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
  el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
});
const pressEscape = () => act(async () => { window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });

describe("A11Y-5: focus returns to the dialog's opener", () => {
  it("after a pointer click that did not focus the trigger (WebKit/Safari)", async () => {
    const trigger = await mount();
    document.activeElement?.blur?.();
    expect(document.activeElement).toBe(document.body);
    await webkitClick(trigger);
    expect(document.body.querySelector('[role="dialog"]')).toBeTruthy();
    await pressEscape();
    expect(document.body.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  // WebKit moves focus to the nearest focusable ancestor instead: in the app that is
  // <main id="main-content" tabIndex={-1}> (the skip-link target), not <body>.
  it("after a pointer click whose focus went to a focusable ancestor (WebKit, <main tabindex=-1>)", async () => {
    const trigger = await mount();
    container.tabIndex = -1;
    await act(async () => {
      trigger.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true }));
      container.focus();
      trigger.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(document.body.querySelector('[role="dialog"]')).toBeTruthy();
    await pressEscape();
    expect(document.activeElement).toBe(trigger);
  });

  it("keyboard opening still returns to the focused trigger", async () => {
    const trigger = await mount();
    trigger.focus();
    await act(async () => { trigger.click(); });
    await pressEscape();
    expect(document.activeElement).toBe(trigger);
  });

  it("a stale pointer target is not used once focus has moved elsewhere by keyboard", async () => {
    const trigger = await mount();
    await webkitClick(container.querySelector("#other"));
    trigger.focus();
    await act(async () => { trigger.click(); });
    await pressEscape();
    expect(document.activeElement).toBe(trigger);
  });

  it("a pointer click on an unrelated control is not taken as the opener of a later programmatic dialog", async () => {
    await mount();
    const other = container.querySelector("#other");
    await webkitClick(other); // WebKit: no focus; this click opens nothing
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); // that click's task is over
    expect(document.activeElement).toBe(document.body);
    await act(async () => { window.__openModalProgrammatically(); });
    await pressEscape();
    expect(document.activeElement).not.toBe(other);
  });

  // A pointer gesture that never becomes a click (touch turned into a scroll, or a press dragged
  // off the control and released elsewhere) must not leave that control as a later dialog's opener.
  it.each([
    ["a canceled touch (pointercancel)", (el) => el.dispatchEvent(new PointerEvent("pointercancel", { bubbles: true }))],
    ["a press released outside the control", () => document.body.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }))],
    ["a primary press that opens the context menu (Ctrl+click, long press)", (el) => {
      el.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
      el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true }));
    }],
    ["a right-click on the control", (el) => el.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, button: 2 })), { button: 2 }],
    ["a pen barrel-button press on the control", (el) => el.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, button: 2, pointerType: "pen" })), { button: 2, pointerType: "pen" }],
    // A second finger (multi-touch) also reports button 0; only the primary contact activates.
    ["a second touch contact on the control", (el) => el.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerType: "touch" })), { pointerType: "touch", isPrimary: false }],
  ])("%s is not taken as the opener of a later programmatic dialog", async (_name, endGesture, down = {}) => {
    await mount();
    const other = container.querySelector("#other");
    await act(async () => {
      other.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true, ...down }));
      endGesture(other); // no primary click follows
    });
    expect(document.activeElement).toBe(document.body);
    await act(async () => { window.__openModalProgrammatically(); });
    await pressEscape();
    expect(document.activeElement).not.toBe(other);
  });
});
