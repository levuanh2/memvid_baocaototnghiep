import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { getToken, onTokenChange } from "../auth/tokenStore";
import { cacheGeneration } from "../utils/apiCache";

// Stale-while-revalidate for one cached read (perf, 2026-12-10). See utils/apiCache.js.
//
// `fn` is a read made with `cachedEndpoint` (getLibrary, getReviewQueue, ...). On mount the last
// stored answer is drawn at once; unless it is fresh (FRESH_MS), the network is asked again and
// its answer replaces it. A plain function (a test double without `.peek`) just loads.
//
// State: `data` (undefined until a first answer), `loading` (no data yet and a request running),
// `refreshing` (data shown and a newer answer on its way), `error` (the last request failed; any
// earlier data of the same account stays on screen). `reload()` asks the network again.
//
// Account isolation (Codex review #281): what is shown belongs to the token it was loaded with.
// When the token changes (login, logout, another tab), the view drops it in the same render and
// loads for the new token. An answer that was in flight while the token changed or a write went
// out (cache generation moved) is never drawn: the read is made again, twice at most; after that
// the view shows an error with "Thử lại" rather than an answer that may be outdated.
//
// Unmounting or changing `args` never aborts the request: other consumers may share it. The
// answer of an outdated run is simply not applied.
const peekOf = (fn, args) => (typeof fn.peek === "function" ? fn.peek(...args) : undefined);
const freshOf = (fn, args) => (typeof fn.isFresh === "function" ? fn.isFresh(...args) : false);
const getServerToken = () => null;

export class OutdatedAnswerError extends Error {
  constructor() {
    super("Dữ liệu vừa thay đổi trong lúc tải. Hãy tải lại.");
    this.name = "OutdatedAnswerError";
  }
}

export function useCachedQuery(fn, ...args) {
  const key = JSON.stringify(args);
  const token = useSyncExternalStore(onTokenChange, getToken, getServerToken);
  const argsRef = useRef(args);
  argsRef.current = args;
  const run = useRef(0);
  const [state, setState] = useState(() => {
    const data = peekOf(fn, args);
    return { key, scope: token, data, error: null, loading: data === undefined, refreshing: false };
  });

  const load = useCallback((force, again = 0) => {
    const a = argsRef.current;
    const k = JSON.stringify(a);
    const scope = getToken();
    const cached = peekOf(fn, a);
    const id = ++run.current;
    if (!force && cached !== undefined && freshOf(fn, a)) {
      setState({ key: k, scope, data: cached, error: null, loading: false, refreshing: false });
      return;
    }
    setState((s) => {
      const data = s.key === k && s.scope === scope && s.data !== undefined ? s.data : cached;
      return { key: k, scope, data, error: null, loading: data === undefined, refreshing: data !== undefined };
    });
    const g = cacheGeneration();
    Promise.resolve()
      .then(() => fn(...a))
      .then(
        (data) => {
          if (id !== run.current) return;
          if (cacheGeneration() === g) {
            setState({ key: k, scope, data, error: null, loading: false, refreshing: false });
          } else if (again < 2) {
            load(true, again + 1);
          } else {
            setState((s) => ({ ...s, error: new OutdatedAnswerError(), loading: false, refreshing: false }));
          }
        },
        (error) => {
          if (id === run.current) setState((s) => ({ ...s, error, loading: false, refreshing: false }));
        },
      );
  }, [fn]);

  useEffect(() => {
    load(false);
    return () => { run.current += 1; };
  }, [key, token, load]);

  const reload = useCallback(() => load(true), [load]);
  // Until the effect for new args or a new token runs, never show the previous answer. (peek
  // checks the token first, so after an account change it finds the cache empty.)
  if (state.key !== key || state.scope !== token) {
    const data = peekOf(fn, args);
    return { data, error: null, loading: data === undefined, refreshing: data !== undefined, reload };
  }
  return { data: state.data, error: state.error, loading: state.loading, refreshing: state.refreshing, reload };
}
