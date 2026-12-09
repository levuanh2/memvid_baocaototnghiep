# Cache policy: Cloudflare, Render static site, API (2026-12-08)

Scope: free plans only, no new Cloudflare rules in this change. Everything is set by origin
headers that live in the repo (`render.yaml`, `BE/app/main.py`), so it is reviewed and rolled
back like code.

## Observed before this change (production `842da517`)

| Resource | Origin header | Cloudflare |
|---|---|---|
| SPA HTML (`/`, any `/app/...` via rewrite) | `public, max-age=0, s-maxage=300` (Render default) | DYNAMIC (not cached) |
| Hashed `/assets/*.js|css|woff2` | `public, max-age=14400, s-maxage=300` | REVALIDATED after 5 min at the edge; browser revalidates after 4 h |
| Unhashed `FE/public` files | `public, max-age=14400, s-maxage=300` | HIT |
| `api.studymap.space/*` | **no Cache-Control** | DYNAMIC (Cloudflare does not cache JSON by default) |
| Missing `/assets/*` | 404 `text/plain`, `max-age=14400` | MISS |

The SPA rewrite does not catch missing `/assets/*` files: they 404, they are never answered
with `index.html`. That is what makes a long `immutable` lifetime safe for that path.

## Policy

| Path | Cache-Control | Why |
|---|---|---|
| `studymap.space/assets/*` | `public, max-age=31536000, immutable` (render.yaml `headers`) | Vite names every file there by content hash; a URL never changes content |
| `studymap.space/` and SPA routes | unchanged (`max-age=0`, revalidate) | must pick up a release at once |
| `FE/public` files (favicon, `studymap-mark.svg`) | unchanged (4 h) | no hash in the name |
| `api.studymap.space/*` | `no-store` unless the handler sets its own (SSE keeps `no-cache`) | every response is per-user or live state |

What is deliberately **not** done:
- No "Cache Everything" rule, no Edge TTL override, no API cache exception. No endpoint was
  found that is both public and worth caching; `/health` must stay live.
- No Rocket Loader, no Auto Minify (both rewrite JS), no paid features.
- No purge step in the release: HTML is never edge-cached and hashed assets change URL. If a
  Cloudflare rule ever starts caching HTML, add a purge of `/` (exact URL, not the zone) to
  `scripts/deploy_frontend.sh` after the frontend is live.

## Stale tabs after a release

Old tabs request chunk URLs the new build no longer has, get 404, and Vite fires
`vite:preloadError`. The frontend reloads once (guarded, see the bundle PR) instead of showing
the error screen.

## How it reaches production

- `render.yaml` is synced by the Render Blueprint `membaocaototnghiep` (`autoSync: true`,
  branch `main`): the header applies when the change lands on `main`, independent of the
  release deploy. It is safe to apply before the backend: it only lengthens caching of
  content-addressed files.
- The backend header ships with the normal release (backup gate, migration, health).

## Verify after release

```bash
curl -sI https://studymap.space/assets/<current index-*.js> | grep -i cache-control
# public, max-age=31536000, immutable
curl -sI https://api.studymap.space/health | grep -i cache-control
# no-store
curl -sI https://api.studymap.space/api/me/preferences | grep -i cache-control   # 401 also
# no-store
```

## Rollback

- Assets: delete the `headers:` block in `render.yaml` and merge; the Blueprint sync restores
  Render's default. Browsers that already stored a file keep it up to a year, which is harmless
  because that URL's content never changes.
- API: revert `_private_by_default` in `BE/app/main.py` (release as usual). There is no reason to:
  `no-store` only removes caching that never happened.
