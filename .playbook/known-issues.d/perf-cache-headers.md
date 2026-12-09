## API responses carried no Cache-Control; hashed assets expired after 4 h (fixed 2026-12-08)

**Symptom:** `api.studymap.space` answered private JSON (profile, preferences, documents) with no
`Cache-Control`. Cloudflare passed it through only because it does not cache JSON by default;
one "Cache Everything" rule would have stored user A's data for user B. Separately, content-hashed
`/assets/*` got Render's `max-age=14400`, so returning visitors revalidated every chunk after 4 h.

**Root cause:** no header was ever set on purpose; both were defaults.

**Fix:** Flask `after_request` sets `no-store` unless a handler set its own; `render.yaml`
sets `public, max-age=31536000, immutable` on `/assets/*` only. **Regression:**
`BE/tests/test_health.py::test_responses_are_never_cacheable_by_default`. **Prevention:** cache
lifetime is a decision written in the repo (`docs/perf/CLOUDFLARE_CACHE_POLICY.md`), never a
dashboard default; never put `immutable` on a path whose files lack a content hash.

## Regression (Codex review of #272, 2026-12-09)

- Root cause: the hook used `setdefault`, so a handler's own `Cache-Control: no-cache` won. The
  SSE stream (`/query-stream/<job_id>`) and `send_file` (export downloads) both set `no-cache`,
  which allows a cache to store the body and only forces revalidation.
- Fix: the hook overwrites with `no-store`. No backend response is meant to be cached.
- Prevention: `test_handler_no_cache_is_replaced_by_no_store` checks both shapes.
