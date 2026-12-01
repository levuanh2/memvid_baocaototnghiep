// V93-F4 (P13): motion preference, saved only in this browser. "system" (default, no key stored)
// follows the OS `prefers-reduced-motion`; "reduce" always reduces. There is no "full" override:
// existing CSS honours the OS through @media (prefers-reduced-motion), which a page cannot undo.
// Applied as <html data-motion="reduce|full">; index.css stops animations under "reduce".

export const MOTION_KEY = "studymap.motion.v1";
const VALUES = new Set(["system", "reduce"]);
const QUERY = "(prefers-reduced-motion: reduce)";

// A choice the browser refused to store still holds for this page (#232 review P2): readers (the
// OS change listener, other hook instances) get it from here instead of the empty storage.
let unsaved = null;

export function readMotionPreference() {
  if (unsaved) return unsaved;
  try {
    const v = window.localStorage.getItem(MOTION_KEY);
    return VALUES.has(v) ? v : "system";
  } catch {
    return "system";
  }
}

/** true when saved; false when the browser refused (the choice still applies to this page). */
export function writeMotionPreference(value) {
  const v = VALUES.has(value) ? value : "system";
  try {
    if (v === "system") window.localStorage.removeItem(MOTION_KEY);
    else window.localStorage.setItem(MOTION_KEY, v);
    unsaved = null;
    return true;
  } catch {
    unsaved = v;
    return false;
  }
}

export function reducedMotionActive(pref) {
  if (pref === "reduce") return true;
  return Boolean(window.matchMedia?.(QUERY)?.matches);
}

export function applyMotionPreference(pref) {
  document.documentElement.dataset.motion = reducedMotionActive(pref) ? "reduce" : "full";
}

/** Keep "system" in step with the OS setting while the page is open. Returns an unsubscribe. */
export function watchSystemMotion(getPref) {
  const mq = window.matchMedia?.(QUERY);
  if (!mq?.addEventListener) return () => {};
  const onChange = () => applyMotionPreference(getPref());
  mq.addEventListener("change", onChange);
  return () => mq.removeEventListener("change", onChange);
}
