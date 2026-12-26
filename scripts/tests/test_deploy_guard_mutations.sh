#!/usr/bin/env bash
# Prove each safety scenario is capable of failing by removing one guard in a
# temporary copy outside the worktree, then running the real harness against it.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

run_mutation() { # run_mutation <name> <expression> <replacement> [file under scripts/]
  local name="$1" expression="$2" replacement="$3" target="${4:-deploy.sh}" copy status
  copy="$TMP/$name"
  mkdir -p "$copy"
  cp -R "$ROOT/scripts" "$copy/scripts"
  cp "$ROOT/docker-compose.prod.yml" "$copy/docker-compose.prod.yml"
  mkdir -p "$copy/.github"
  cp -R "$ROOT/.github/workflows" "$copy/.github/workflows"
  python3 -c 'from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
old=sys.argv[2]
new=sys.argv[3]
if old not in s:
    raise SystemExit(f"mutation target absent: {old!r}")
p.write_text(s.replace(old,new,1))' "$copy/scripts/$target" "$expression" "$replacement"
  set +e
  MEMVID_TEST_ROOT="$copy" bash "$copy/scripts/tests/test_deploy_pinning.sh" >"$copy/result.log" 2>&1
  status=$?
  set -e
  if [ "$status" -eq 0 ]; then
    printf 'FAIL: mutation %s escaped the harness\n' "$name" >&2
    exit 1
  fi
  printf 'PASS: mutation %-24s made harness fail (exit %s)\n' "$name" "$status"
}

run_mutation current-main-pre-build '    require_current_main "before build"' '    : # guard removed'
run_mutation current-main-pre-migration '  require_current_main "before migration"' '  : # guard removed'
run_mutation current-main-pre-activation '  require_current_main "before activation"' '  : # guard removed'
run_mutation head-recheck '  [ "$ACTIVE_SHA" = "$DEPLOY_SHA" ] \
    || die "activation refused: HEAD moved after build (expected $DEPLOY_SHA, found $ACTIVE_SHA)"' '  : # guard removed'
run_mutation ci-verification 'verify_ci_success() {' $'verify_ci_success() {\n  return 0'
run_mutation status-75-normalization 'trap normalize_reserved_status EXIT' ': # guard removed'
run_mutation build-input-refusal '    refuse_unclean_build_inputs' '    : # guard removed'
run_mutation ignored-build-inputs '--untracked-files=all --ignored --' '--untracked-files=all --' _lib.sh
run_mutation shared-lock $'\nacquire_deploy_lock "$LOCK_FILE"\n' $'\n: # guard removed\n'
run_mutation inherited-fd-check '      || die "MEMVID_LOCK_INHERITED=1 but fd 9 is not $lock; refusing"' '      || true' _lib.sh
run_mutation rollback-lock 'acquire_deploy_lock "$LOCK_FILE"' ': # guard removed' rollback.sh
run_mutation rollback-ledger-check '$2 == sha && ($3 == "deploy"' '1 || ($3 == "deploy"' rollback.sh
run_mutation wrapper-lock 'flock -n 9 || {' 'true || {' deploy_remote.sh
run_mutation wrapper-restore '  git -c advice.detachedHead=false checkout --detach "$prev"' '  : # guard removed' deploy_remote.sh
run_mutation ci-query-head-sha 'head_sha=${DEPLOY_SHA}&' ''
run_mutation ci-query-branch '&branch=main' ''
run_mutation db-verify-removed 'if ! compose_migration backend python -m scripts.verify_db_schema --moi-truong production; then' 'if false; then'
# Owner credential isolation (Codex task60).
run_mutation owner-url-not-passed '    compose run --rm -e ALEMBIC_ALLOW_PRODUCTION=1 -e MIGRATION_DATABASE_URL "$@" )' '    compose run --rm -e ALEMBIC_ALLOW_PRODUCTION=1 "$@" )' _lib.sh
run_mutation owner-url-in-runtime-env '[ -z "$(env_value MIGRATION_DATABASE_URL)" ]' 'true' _lib.sh
run_mutation owner-file-mode '[ "$(stat -c %a "$MIGRATION_ENV_FILE")" = 600 ]' 'true' _lib.sh
run_mutation db-verify-ignored '  die "database verification failed after migration' '  echo "database verification failed after migration'
run_mutation backup-gate-ignored '  || die "pre-migration backup gate refused' '  || echo "pre-migration backup gate refused'
run_mutation ci-query-event '&event=push' ''
run_mutation ci-query-status '&status=success' ''
run_mutation ci-query-workflow 'workflows/ci.yml/runs' 'runs'
run_mutation break-glass-reason '[ -n "${MEMVID_BREAK_GLASS_REASON:-}" ]' 'true' _lib.sh
run_mutation break-glass-attempt-record '  ledger_record "$LEDGER_FILE" "${DEPLOY_SHA:-unpinned}" break-glass-attempt' '  :'
run_mutation break-glass-failure-record '    ledger_record "$LEDGER_FILE" "${APP_BUILD_SHA:-${DEPLOY_SHA:-unpinned}}" break-glass-failed || true' '    :'

run_mutation rollback-archive-floor 'if [ "$SCHEMA" = 1 ] && ! target_supports_archive "$SHA"; then' 'if false; then' rollback.sh
run_mutation rollback-archive-guard-required 'if [ "$SCHEMA" = 1 ] && [ "$GUARD" != 1 ]; then' 'if false; then' rollback.sh
run_mutation rollback-archive-exact-line "FACTS_RE='^archive_schema=" "FACTS_RE='archive_schema=" rollback.sh
run_mutation rollback-archive-unreadable '    || die "rollback refused: the archive preflight' '    || true; : "rollback refused: the archive preflight' rollback.sh
run_mutation rollback-archive-contract "| grep -x 'ARCHIVE_CONTRACT_VERSION = 1' >/dev/null" "| cat >/dev/null" rollback.sh
# Release image by digest (draft, owner decision 2026-12-15).
run_mutation image-digest-only 'RELEASE_IMAGE_RE='"'"'^ghcr\.io/levuanh2/memvid-backend@sha256:[0-9a-f]{64}$'"'" 'RELEASE_IMAGE_RE='"'"'^ghcr\.io/'"'" _lib.sh
run_mutation image-revision-check '  [ "$rev" = "$want" ] || die' '  true || die' _lib.sh
run_mutation image-pull-fallback '|| die "could not pull $ref' '|| true "could not pull $ref' _lib.sh
run_mutation image-no-build-on-deploy '  use_release_image "$RELEASE_IMAGE" "$APP_BUILD_SHA"
else' '  use_release_image "$RELEASE_IMAGE" "$APP_BUILD_SHA"; compose build
else'
run_mutation image-not-ledgered 'ledger_record "$LEDGER_FILE" "$APP_BUILD_SHA" deploy "$RELEASE_IMAGE"' 'ledger_record "$LEDGER_FILE" "$APP_BUILD_SHA" deploy'
run_mutation image-rollback-ignored 'RELEASE_IMAGE="$(ledger_image "$LEDGER_FILE" "$SHA")"' 'RELEASE_IMAGE=""' rollback.sh
run_mutation image-env-reset '  unset MEMVID_BACKEND_IMAGE' '  :' _lib.sh
run_mutation image-env-file 'die "MEMVID_BACKEND_IMAGE must not be set in' 'echo "MEMVID_BACKEND_IMAGE must not be set in' _lib.sh
run_mutation image-wrapper-check '  printf '"'"'invalid release image reference\n'"'"' >&2; exit 1' '  :' deploy_remote.sh
# PD-012/013/014 (Personal Dot review of #338).
run_mutation image-running-check '[ -z "$RELEASE_IMAGE" ] || verify_running_image "$RELEASE_IMAGE"
if [ "$BREAK_GLASS" = "1" ]; then' 'if [ "$BREAK_GLASS" = "1" ]; then'
run_mutation image-worker-observed 'RELEASE_ROLE_CONTAINERS="memvid_backend memvid_mindmap_worker"' 'RELEASE_ROLE_CONTAINERS="memvid_backend"' _lib.sh
run_mutation image-running-state '[ "$got" = "$want true" ]' '[ "${got%% *}" = "$want" ]' _lib.sh
run_mutation image-rollback-running '    [ -z "$RELEASE_IMAGE" ] || verify_running_image "$RELEASE_IMAGE"' '    :' rollback.sh
run_mutation image-preflight-digest '  use_release_image "$LATEST_IMAGE" "$LATEST_SHA"' '  :' rollback.sh
run_mutation image-target-before-db '  use_release_image "$RELEASE_IMAGE" "$SHA"
  use_release_image "$LATEST_IMAGE"' '  use_release_image "$LATEST_IMAGE"' rollback.sh
run_mutation image-lane-no-fallback '    || die "rollback refused: this host runs release images and no release image' '    || log "rollback refused: this host runs release images and no release image' rollback.sh
run_mutation image-lane-head-check '[ "$HEAD_SHA" = "$LATEST_SHA" ]' 'true' rollback.sh
run_mutation gate-workflow-path '[ "${RUN_WORKFLOW_PATH:-}" = .github/workflows/ci.yml ] || reject workflow_path_mismatch' ':' ../.github/workflows/deploy.yml
run_mutation gate-head-repo '[ "${RUN_HEAD_REPO:-}" = "$EXPECTED_REPO" ] || reject head_repository_mismatch' ':' ../.github/workflows/deploy.yml
run_mutation gate-current-main '  if [ "$remote_main_sha" != "$RUN_SHA" ]; then' '  if false; then' ../.github/workflows/deploy.yml
run_mutation gate-no-permissions '    permissions: {}' '    permissions:
      contents: read' ../.github/workflows/deploy.yml
run_mutation build-job-gated "    needs: release-gate
    permissions:
      contents: read
    if: needs.release-gate.outputs.decision == 'deploy'" '    needs: release-gate
    permissions:
      contents: read
    if: always()' ../.github/workflows/deploy.yml
run_mutation token-in-build '        env:
          RUN_SHA: ${{ needs.release-gate.outputs.sha }}
          REPO_URL:' '        env:
          GHCR_TOKEN: ${{ secrets.GITHUB_TOKEN }}
          RUN_SHA: ${{ needs.release-gate.outputs.sha }}
          REPO_URL:' ../.github/workflows/deploy.yml
run_mutation build-job-write '    permissions:
      contents: read
    if: needs.release-gate.outputs.decision' '    permissions:
      contents: read
      packages: write
    if: needs.release-gate.outputs.decision' ../.github/workflows/deploy.yml
run_mutation publish-checksum '          echo "$WANT_TAR_SHA256  release-build/image.tar" | sha256sum -c - \
            || { echo "::error::the saved image does not match the build job'"'"'s checksum"; exit 1; }' '          :' ../.github/workflows/deploy.yml
run_mutation publish-image-id '          [ "$(docker image inspect --format '"'"'{{.Id}}'"'"' "$tag")" = "$WANT_IMAGE_ID" ] \
            || { echo "::error::the loaded image id is not the built one"; exit 1; }' '          :' ../.github/workflows/deploy.yml
run_mutation publish-checkout '      - name: Download the saved image' '      - name: Checkout
        uses: actions/checkout@v4

      - name: Download the saved image' ../.github/workflows/deploy.yml
run_mutation publish-after-build "needs.release-build.result == 'success'" 'true' ../.github/workflows/deploy.yml
run_mutation deploy-needs-gate "      needs.release-gate.result != 'failure' &&" '' ../.github/workflows/deploy.yml
run_mutation deploy-needs-publish "      needs.release-publish.result != 'failure' &&" '' ../.github/workflows/deploy.yml
run_mutation image-unknown-facts-stop '    || die "rollback refused: the archive preflight could not read the database (or its output was not exactly one facts line) on the release-image lane' '    || log "rollback refused: the archive preflight could not read the database (or its output was not exactly one facts line) on the release-image lane' rollback.sh


# Frontend ordering (V9.6, D17): each guard in deploy_frontend.sh must be able to fail its harness.
run_fe_mutation() { # run_fe_mutation <name> <expression> <replacement>
  local name="fe-$1" copy status
  copy="$TMP/$name"
  mkdir -p "$copy"
  cp -R "$ROOT/scripts" "$copy/scripts"
  python3 -c 'from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text(); old=sys.argv[2]
if old not in s:
    raise SystemExit(f"mutation target absent: {old!r}")
p.write_text(s.replace(old,sys.argv[3],1))' "$copy/scripts/deploy_frontend.sh" "$2" "$3"
  set +e
  MEMVID_TEST_ROOT="$copy" bash "$copy/scripts/tests/test_deploy_frontend.sh" >"$copy/result.log" 2>&1
  status=$?
  set -e
  if [ "$status" -eq 0 ]; then
    printf 'FAIL: mutation %s escaped the harness\n' "$name" >&2
    exit 1
  fi
  printf 'PASS: mutation %-24s made harness fail (exit %s)\n' "$name" "$status"
}
run_fe_mutation revision-check '[ "$seen" = "$sha" ] && break' 'break'
run_fe_mutation final-revision-check 'if [ "$seen" != "$sha" ]; then' 'if false; then'
run_fe_mutation status-ok-check "grep -Eq '\"status\": *\"ok\"'" 'true'
run_fe_mutation full-sha-check 'if ! [[ "$sha" =~ ^[0-9a-f]{40}$ ]]; then' 'if false; then'
run_fe_mutation hook-required 'if [ -z "${RENDER_WEB_DEPLOY_HOOK:-}" ]; then' 'if false; then'
run_fe_mutation ref-pinned '${sep}ref=${sha}' ''
run_fe_mutation hook-status 'if ! [[ "$code" =~ ^2[0-9][0-9]$ ]]; then' 'if false; then'

printf 'All guard mutations were detected by the harness.\n'
