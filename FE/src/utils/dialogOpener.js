// A11Y-5 (V9.3 final QA): the control that opened a dialog or a file chooser, so focus can go back
// to it on close. `document.activeElement` alone is not enough: in Safari/WebKit a mouse click does
// not focus a <button> (a mousedown on it even blurs what had focus), so at open time it is <body>.
// Then the control under the last pointerdown is the opener.
const CONTROL = 'button, a[href], input, select, textarea, summary, [role="button"], [role="tab"], [role="menuitem"], [tabindex]:not([tabindex="-1"])';

let lastPointerControl = null;
if (typeof document !== "undefined") {
  document.addEventListener("pointerdown", (event) => {
    lastPointerControl = event.target?.closest?.(CONTROL) || null;
  }, true);
}

export function captureOpener() {
  const active = document.activeElement;
  if (active && active !== document.body && active !== document.documentElement) return active;
  return lastPointerControl?.isConnected ? lastPointerControl : null;
}

export function restoreFocusTo(el) {
  if (el && typeof el.focus === "function" && el.isConnected) el.focus();
}
