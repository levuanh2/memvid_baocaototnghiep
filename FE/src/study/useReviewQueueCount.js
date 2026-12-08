import { useEffect, useState } from "react";
import { getReviewQueue } from "../utils/v7Api";

export const REVIEW_CHANGED = "studymap:review-changed";

/** Number of review items due now, for the sidebar badge. A failed request shows no badge. */
export function useReviewQueueCount(enabled = true) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    const load = () => getReviewQueue()
      .then((items) => { if (live) setCount(items.length); })
      .catch(() => { if (live) setCount(0); });
    load();
    window.addEventListener(REVIEW_CHANGED, load);
    return () => { live = false; window.removeEventListener(REVIEW_CHANGED, load); };
  }, [enabled]);
  return enabled ? count : 0;
}
