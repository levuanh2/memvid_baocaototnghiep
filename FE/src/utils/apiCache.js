// Per-account memory cache for read-only API responses (perf, 2026-12-10).
//
// Why: going back to a page used to wait for every request again (Dashboard 5.5 s on a menu
// round trip). A page now draws the last answer at once and asks the server again in the
// background (stale-while-revalidate, see useCachedQuery).
//
// Rules:
// - Memory only. Nothing goes to localStorage or a shared CDN; a reload starts empty.
// - Scoped to the signed-in account: every access compares the current token with the one the
//   cache was filled under. A different token (login, logout, another tab) empties the cache and
//   drops in-flight reads, and a response that comes back after that is not stored. The token is
//   never part of a key, a log line or a report.
// - Any write (`apiFetch` with a method other than GET) marks every entry stale and stops reads
//   already in flight from storing their now-older answer. Stale data is still shown, then
//   replaced by the fresh answer.
// - `cachedGet` always asks the network (overlapping identical reads share one request). Only
//   `peek` reads the cache, so imperative callers keep their old "fresh answer" behaviour.
//
// ponytail: one global generation counter, so a write anywhere re-fetches every page once.
// Per-endpoint invalidation if that ever shows up as real load.
import { getToken } from "../auth/tokenStore";

export const FRESH_MS = 15_000; // within this a mounted page does not ask again
export const MAX_AGE_MS = 10 * 60_000; // older than this is never shown
export const MAX_ENTRIES = 60;

const entries = new Map(); // path -> { data, at }  (Map order = least recently used first)
const inflight = new Map(); // path -> Promise
let scope; // token the cache belongs to; undefined = not yet bound
let gen = 0;

function checkScope() {
  const token = getToken() || null;
  if (token !== scope) {
    entries.clear();
    inflight.clear();
    gen += 1;
    scope = token;
  }
}

/** Fetch `path` with `load(path)`, share overlapping calls, store the answer for `peek`. */
export function cachedGet(path, load) {
  checkScope();
  const running = inflight.get(path);
  if (running) return running;
  const g = gen;
  const p = load(path)
    .then((data) => {
      if (g === gen) {
        entries.delete(path);
        entries.set(path, { data, at: Date.now() });
        while (entries.size > MAX_ENTRIES) entries.delete(entries.keys().next().value);
      }
      return data;
    })
    .finally(() => { if (inflight.get(path) === p) inflight.delete(path); });
  inflight.set(path, p);
  return p;
}

/** Last stored answer for `path` (undefined if none or too old). Never touches the network. */
export function peek(path) {
  checkScope();
  const e = entries.get(path);
  if (!e) return undefined;
  if (Date.now() - e.at > MAX_AGE_MS) { entries.delete(path); return undefined; }
  return e.data;
}

/**
 * Changes on every write and every account switch. A page that applies a read's answer to state
 * it also edits locally compares this before and after: a change means the answer predates a
 * write and must not overwrite the local edit.
 */
export function cacheGeneration() {
  checkScope();
  return gen;
}

/** True when `path` has an answer younger than FRESH_MS that no write has outdated. */
export function isFresh(path) {
  checkScope();
  const e = entries.get(path);
  return !!e && Date.now() - e.at < FRESH_MS;
}

/**
 * A write happened: keep showing old answers but treat all of them as stale. With `drop`
 * (a delete, a bulk change), forget them instead: a deleted document must not flash back on
 * the next page as a card that opens "not found".
 */
export function markAllStale({ drop = false } = {}) {
  gen += 1;
  inflight.clear();
  if (drop) { entries.clear(); return; }
  for (const e of entries.values()) e.at = Math.min(e.at, Date.now() - FRESH_MS);
}

/**
 * A cached read: `f(...args)` fetches (shared, stored), `f.peek(...args)` returns the stored
 * answer or undefined, `f.isFresh(...args)`. `select` shapes the raw body the same way for both.
 */
export function cachedEndpoint(pathOf, load, select = (body) => body) {
  const f = (...a) => cachedGet(pathOf(...a), load).then((body) => select(body, ...a));
  f.peek = (...a) => {
    const body = peek(pathOf(...a));
    return body === undefined ? undefined : select(body, ...a);
  };
  f.isFresh = (...a) => isFresh(pathOf(...a));
  return f;
}

/** Forget everything (logout). */
export function clearApiCache() {
  entries.clear();
  inflight.clear();
  gen += 1;
  scope = undefined;
}
