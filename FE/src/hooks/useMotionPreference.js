import { useCallback, useEffect, useState } from "react";
import { MOTION_KEY, applyMotionPreference, readMotionPreference, watchSystemMotion, writeMotionPreference } from "../utils/motionPreference";

const EVENT = "studymap:motion";

/**
 * V93-F4 (P13): the motion preference for this browser. App calls it once so the page is marked
 * on every route; the account page's Appearance section calls it to change it. Instances stay in
 * sync through a window event (and the `storage` event for other tabs).
 */
export function useMotionPreference() {
  const [pref, setPref] = useState(readMotionPreference);
  const [saved, setSaved] = useState(true);

  useEffect(() => { applyMotionPreference(pref); }, [pref]);
  useEffect(() => watchSystemMotion(readMotionPreference), []);
  useEffect(() => {
    const sync = () => setPref(readMotionPreference());
    const onStorage = (e) => { if (e.key === MOTION_KEY || e.key === null) sync(); };
    window.addEventListener(EVENT, sync);
    window.addEventListener("storage", onStorage);
    return () => { window.removeEventListener(EVENT, sync); window.removeEventListener("storage", onStorage); };
  }, []);

  const choose = useCallback((value) => {
    const ok = writeMotionPreference(value);
    setSaved(ok);
    setPref(value);
    applyMotionPreference(value);
    // Announce even when storage refused it: readMotionPreference() returns the unsaved choice.
    window.dispatchEvent(new Event(EVENT));
  }, []);

  return { pref, choose, saved };
}
