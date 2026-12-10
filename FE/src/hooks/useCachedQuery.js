import { useCallback, useEffect, useRef, useState } from "react";
import { cacheGeneration } from "../utils/apiCache";

// Stale-while-revalidate for one cached read (perf, 2026-12-10). See utils/apiCache.js.
//
// `fn` is a read made with `cachedEndpoint` (getLibrary, getReviewQueue, ...). On mount the last
// stored answer is drawn at once; unless it is fresh (FRESH_MS), the network is asked again and
// its answer replaces it. A plain function (a test double without `.peek`) just loads.
//
// State: `data` (undefined until a first answer), `loading` (no data yet and a request running),
// `refreshing` (data shown and a newer answer on its way), `error` (the last request failed; any
// earlier data stays on screen). `reload()` asks the network again.
//
// Unmounting or changing `args` never aborts the request: other consumers may share it. The
// answer of an outdated run is simply not applied. Nor is an answer that was in flight while the
// account changed or a write went out (cache generation moved): it may be the other account's or
// older than the write, so the read is made again (at most twice, then the last answer stands).
const peekOf = (fn, args) => (typeof fn.peek === "function" ? fn.peek(...args) : undefined);
const freshOf = (fn, args) => (typeof fn.isFresh === "function" ? fn.isFresh(...args) : false);

export function useCachedQuery(fn, ...args) {
  const key = JSON.stringify(args);
  const argsRef = useRef(args);
  argsRef.current = args;
  const run = useRef(0);
  const [state, setState] = useState(() => {
    const data = peekOf(fn, args);
    return { key, data, error: null, loading: data === undefined, refreshing: false };
  });

  const load = useCallback((force, again = 0) => {
    const a = argsRef.current;
    const k = JSON.stringify(a);
    const cached = peekOf(fn, a);
    const id = ++run.current;
    if (!force && cached !== undefined && freshOf(fn, a)) {
      setState({ key: k, data: cached, error: null, loading: false, refreshing: false });
      return;
    }
    setState((s) => {
      const data = s.key === k && s.data !== undefined ? s.data : cached;
      return { key: k, data, error: null, loading: data === undefined, refreshing: data !== undefined };
    });
    const g = cacheGeneration();
    Promise.resolve()
      .then(() => fn(...a))
      .then(
        (data) => {
          if (id !== run.current) return;
          if (cacheGeneration() !== g && again < 2) { load(true, again + 1); return; }
          setState({ key: k, data, error: null, loading: false, refreshing: false });
        },
        (error) => {
          if (id === run.current) setState((s) => ({ ...s, error, loading: false, refreshing: false }));
        },
      );
  }, [fn]);

  useEffect(() => {
    load(false);
    return () => { run.current += 1; };
  }, [key, load]);

  const reload = useCallback(() => load(true), [load]);
  // Until the effect for new `args` runs, never show the previous args' answer.
  if (state.key !== key) {
    const data = peekOf(fn, args);
    return { data, error: null, loading: data === undefined, refreshing: data !== undefined, reload };
  }
  return { data: state.data, error: state.error, loading: state.loading, refreshing: state.refreshing, reload };
}
