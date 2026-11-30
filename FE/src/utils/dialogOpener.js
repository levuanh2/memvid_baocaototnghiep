// A11Y-5 (V9.3 final QA): the control that opened a dialog or a file chooser, so focus can go back
// to it on close. `document.activeElement` alone is not enough: in Safari/WebKit a mouse click does
// not focus a <button> (a mousedown on it even blurs what had focus), so at open time it is <body>
// or a focusable ancestor such as <main tabIndex={-1}>.
// Then the control under the last pointerdown is the opener.
const CONTROL = 'button, a[href], input, select, textarea, summary, [role="button"], [role="tab"], [role="menuitem"], [tabindex]:not([tabindex="-1"])';

let lastPointerControl = null;
let forgetTimer = 0;
if (typeof document !== "undefined") {
  document.addEventListener("pointerdown", (event) => {
    lastPointerControl = event.target?.closest?.(CONTROL) || null;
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
  // ponytail: a touch whose click is suppressed after pointerup on the control keeps it until the
  // next pointerdown/keydown/dialog; add an expiry tied to that pointerup if that case appears.
  document.addEventListener("pointercancel", () => { lastPointerControl = null; }, true);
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
