import { useEffect, useState } from "react";
import { getReviewQueue } from "../utils/v7Api";

export const REVIEW_CHANGED = "studymap:review-changed";

/** Number of review items due now, for the sidebar badge. A failed request shows no badge. */
export function useReviewQueueCount(enabled = true) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    // A fresh cached queue (prefetch, the page) is enough for the badge; a change asks again.
    const load = (force) => (!force && getReviewQueue.isFresh?.() ? Promise.resolve(getReviewQueue.peek()) : getReviewQueue())
      .then((items) => { if (live) setCount(items.length); })
      .catch(() => { if (live) setCount(0); });
    load(false);
    const changed = () => load(true);
    window.addEventListener(REVIEW_CHANGED, changed);
    return () => { live = false; window.removeEventListener(REVIEW_CHANGED, changed); };
  }, [enabled]);
  return enabled ? count : 0;
}
