import { useEffect, useState } from "react";
import { getUnreadNotificationCount } from "../utils/v7Api";

// Fired after the notifications page marks something read, so the sidebar count follows.
export const NOTIFICATIONS_CHANGED = "studymap:notifications-changed";
const POLL_MS = 60_000;

/** Unread notification count for the sidebar badge. A failed request shows no badge (0). */
export function useUnreadNotifications(enabled = true) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    const load = () => getUnreadNotificationCount()
      .then((n) => { if (live) setCount(n); })
      .catch(() => { if (live) setCount(0); });
    load();
    // ponytail: 60s poll; switch to push when the backend has one.
    const timer = window.setInterval(load, POLL_MS);
    window.addEventListener(NOTIFICATIONS_CHANGED, load);
    return () => { live = false; window.clearInterval(timer); window.removeEventListener(NOTIFICATIONS_CHANGED, load); };
  }, [enabled]);
  return enabled ? count : 0;
}
