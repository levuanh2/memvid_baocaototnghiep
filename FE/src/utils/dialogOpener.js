// A11Y-5 (V9.3 final QA): the control that opened a dialog or a file chooser, so focus can go back
// to it on close. `document.activeElement` alone is not enough: in Safari/WebKit a mouse click does
// not focus a <button> (a mousedown on it even blurs what had focus), so at open time it is <body>
// or a focusable ancestor such as <main tabIndex={-1}>.
// Then the control under the last pointerdown is the opener.
const CONTROL = 'button, a[href], input, select, textarea, summary, [role="button"], [role="tab"], [role="menuitem"], [tabindex]:not([tabindex="-1"])';

let lastPointerControl = null;
let forgetTimer = 0;
if (typeof document !== "undefined") {
  // Only a primary press can activate a control: a right-click or a pen barrel button (button 2)
  // never clicks it, nor does a second finger in a multi-touch (isPrimary false, button 0).
  document.addEventListener("pointerdown", (event) => {
    const primary = event.button === 0 && event.isPrimary;
    lastPointerControl = primary ? event.target?.closest?.(CONTROL) || null : null;
  }, true);
  // Only the gesture that opens a dialog may be its opener. A dialog opened by a click captures it
  // in the same task (React flushes the click's render and effects in a microtask), so forget the
  // control once that click's task is over; a later programmatic dialog must not inherit it.
  // Not a timing workaround: setTimeout(0) runs after every microtask of the click's task.
  document.addEventListener("click", () => {
    clearTimeout(forgetTimer);
    forgetTimer = setTimeout(() => { lastPointerControl = null; }, 0);
  }, true);
  // A gesture that never becomes a click on the control ends here: a touch turned into a scroll
  // (pointercancel), or a press released outside the control (its click, if any, goes to an
  // ancestor and opens nothing from this control).
  // ponytail: a primary touch whose click is suppressed after pointerup on the control keeps it
  // until the next pointerdown/keydown/dialog. Not expired at the pointerup's task boundary: on
  // iOS Safari and Android a tap's click arrives in a later task, so that would lose the opener in
  // exactly the browser this fallback exists for.
  // A primary press that opens the context menu (Ctrl+click on macOS, long press) is not a click.
  document.addEventListener("pointercancel", () => { lastPointerControl = null; }, true);
  document.addEventListener("contextmenu", () => { lastPointerControl = null; }, true);
  document.addEventListener("pointerup", (event) => {
    if (lastPointerControl && !lastPointerControl.contains(event.target)) lastPointerControl = null;
  }, true);
  document.addEventListener("keydown", () => { lastPointerControl = null; }, true);
}

export function captureOpener() {
  const active = document.activeElement;
  const pointer = lastPointerControl?.isConnected ? lastPointerControl : null;
  lastPointerControl = null; // one dialog per gesture
  // WebKit leaves focus on <body> or moves it to the nearest focusable ancestor of the clicked
  // control (the app's <main id="main-content" tabIndex={-1}>); either contains the control.
  if (pointer && (!active || active.contains(pointer))) return pointer;
  return active && active !== document.body && active !== document.documentElement ? active : null;
}

export function restoreFocusTo(el) {
  if (el && typeof el.focus === "function" && el.isConnected) el.focus();
}
