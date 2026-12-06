#!/usr/bin/env bash
# Deploy the Render frontend at exactly the commit the backend now serves (V9.6, D17).
#
# Before V9.6 Render's studymap-web deployed itself on every main commit whose checks passed
# (`autoDeployTrigger: checksPass`), racing the backend: the frontend could go live while the
# backend's backup gate, migration or health check had refused the same commit. render.yaml now
# turns auto-deploy off and .github/workflows/deploy.yml runs this script only after
# scripts/deploy_remote.sh reported "deployed".
#
# Order enforced here:
#   1. DEPLOY_SHA is a full commit id (the one CI verified and the backend deployed).
#   2. The public API reports status "ok" and revision == DEPLOY_SHA (it polls; the container
#      may still be starting).
#   3. Only then is the Render deploy hook called with ref=DEPLOY_SHA.
# Any failure leaves the previous frontend live and exits non-zero, so the workflow is red.
#
# Env: DEPLOY_SHA (required), RENDER_WEB_DEPLOY_HOOK (secret, required), API_HEALTH_URL,
#      HEALTH_TRIES (default 30), HEALTH_SLEEP (seconds, default 10).
# The hook URL contains Render's key: it is never printed.
set -euo pipefail

sha="${DEPLOY_SHA:-}"
url="${API_HEALTH_URL:-https://api.studymap.space/health}"
tries="${HEALTH_TRIES:-30}"
pause="${HEALTH_SLEEP:-10}"

if ! [[ "$sha" =~ ^[0-9a-f]{40}$ ]]; then
  echo "::error::DEPLOY_SHA must be a full 40-character commit id; frontend NOT deployed." >&2
  exit 64
fi
if [ -z "${RENDER_WEB_DEPLOY_HOOK:-}" ]; then
  echo "::error::RENDER_WEB_DEPLOY_HOOK is not set. Backend is live at $sha; frontend NOT deployed." >&2
  exit 65
fi

seen=""
for _ in $(seq 1 "$tries"); do
  body="$(curl -fsS --max-time 10 "$url" 2>/dev/null || true)"
  if printf '%s' "$body" | grep -Eq '"status": *"ok"'; then
    seen="$(printf '%s' "$body" | grep -Eo '"revision": *"[0-9a-f]{40}"' | grep -Eo '[0-9a-f]{40}' || true)"
    [ "$seen" = "$sha" ] && break
  fi
  sleep "$pause"
done
if [ "$seen" != "$sha" ]; then
  echo "::error::Backend does not report revision $sha with status ok (last seen: ${seen:-none}); frontend NOT deployed." >&2
  exit 66
fi

sep='&'
case "$RENDER_WEB_DEPLOY_HOOK" in *\?*) ;; *) sep='?' ;; esac
code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 30 -X POST \
  "${RENDER_WEB_DEPLOY_HOOK}${sep}ref=${sha}" 2>/dev/null || true)"
if ! [[ "$code" =~ ^2[0-9][0-9]$ ]]; then
  echo "::error::Render deploy hook answered HTTP ${code:-none}; frontend NOT deployed. Backend is live at $sha." >&2
  exit 67
fi
echo "Frontend deploy requested at $sha (HTTP $code). Render builds it now; check its status in the dashboard."
