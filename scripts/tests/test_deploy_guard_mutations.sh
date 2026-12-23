#!/usr/bin/env bash
# Prove each safety scenario is capable of failing by removing one guard in a
# temporary copy outside the worktree, then running the real harness against it.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Each mutation runs the harness in its own copy, so they run side by side (MUT_JOBS at a time,
# default: the CPU count); a mutation that escapes still fails the whole script.
MUT_JOBS="${MUT_JOBS:-$(nproc 2>/dev/null || echo 2)}"
MUT_NAMES=()

harness() { # harness <name>: run the real harness against the mutated copy, record the status
  local copy="$TMP/$1" status
  set +e
  MEMVID_TEST_ROOT="$copy" bash "$copy/scripts/tests/test_deploy_pinning.sh" >"$copy/result.log" 2>&1
  status=$?
  set -e
  printf '%s\n' "$status" >"$copy/status"
}

run_mutation() { # run_mutation <name> <expression> <replacement> [file under scripts/]
  local name="$1" expression="$2" replacement="$3" target="${4:-deploy.sh}" copy
  copy="$TMP/$name"
  mkdir -p "$copy"
  cp -R "$ROOT/scripts" "$copy/scripts"
  cp "$ROOT/docker-compose.prod.yml" "$copy/docker-compose.prod.yml"
  python3 -c 'from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
old=sys.argv[2]
new=sys.argv[3]
if old not in s:
    raise SystemExit(f"mutation target absent: {old!r}")
p.write_text(s.replace(old,new,1))' "$copy/scripts/$target" "$expression" "$replacement"
  while [ "$(jobs -rp | wc -l)" -ge "$MUT_JOBS" ]; do sleep 0.2; done
  harness "$name" &
  MUT_NAMES+=("$name")
}

finish_mutations() {
  local name status escaped=0
  wait
  for name in "${MUT_NAMES[@]}"; do
    status="$(cat "$TMP/$name/status" 2>/dev/null || echo missing)"
    if [ "$status" = 0 ]; then
      printf 'FAIL: mutation %s escaped the harness\n' "$name" >&2
      escaped=1
    elif [ "$status" = missing ]; then
      printf 'FAIL: mutation %s did not record a result\n' "$name" >&2
      escaped=1
    else
      printf 'PASS: mutation %-24s made harness fail (exit %s)\n' "$name" "$status"
    fi
  done
  [ "$escaped" = 0 ] || exit 1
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

# M1 controller (365-PD-001/002/003)
run_mutation m1-withdraw-before-migration $'\nwithdraw_before_mutation\n' $'\n: # guard removed\n'
run_mutation m1-closed-identity "      && printf '%s\\n' \"\$out\" | grep -qi '^retry-after: *5\$' \\" '      && true \' _lib.sh
run_mutation m1-hold-after-failure '    hold_after_failure || true' '    :'
run_mutation m1-worker-image '        && [ "$b_img" = "$want_img" ] && [ "$w_img" = "$want_img" ] \' '        && [ "$b_img" = "$want_img" ] \' _lib.sh
run_mutation m1-worker-running '    if running "$BACKEND_CONTAINER" && running "$WORKER_CONTAINER" \' '    if running "$BACKEND_CONTAINER" \' _lib.sh
run_mutation m1-docker-unknown "  docker info >/dev/null 2>&1 || { printf 'unknown\\n'; return; }" '  :' _lib.sh
run_mutation m1-cstate-unknown $'  printf \'unknown\\n\'\n}\nrunning()' $'  printf \'absent\\n\'\n}\nrunning()' _lib.sh
run_mutation m1-roles-drained '  roles_stopped_cleanly || die' '  true || die' _lib.sh
run_mutation m1-armed-until-records '    log "ingress forwarding to the replacement again"' $'    log "ingress forwarding to the replacement again"\n    CONTROLLED=0' _lib.sh
run_mutation m1-port-listing '2>/dev/null)" || die "cannot list who publishes 8080' '2>/dev/null)" || true "cannot list who publishes 8080' _lib.sh
run_mutation m1-cutover-hold-claim $'      && ! running "$BACKEND_CONTAINER" && ! running "$WORKER_CONTAINER" \\\n' '' _lib.sh
# The recorded-image checks moved into select_recorded_image (shared by restart.sh and restore.sh).
run_mutation m1-restart-identity '[ "$r_sha" = "$head_sha" ] && [ -n "$run_img" ] && [ "$r_img" = "$run_img" ]' 'true' _lib.sh
run_mutation m1-rollback-artifact '[ -n "$ROLLBACK_REF" ] \' 'true \' rollback.sh
run_mutation m1-first-cutover-authorization 'first_cutover_authorized() {' $'first_cutover_authorized() {\n  return 0' _lib.sh
run_mutation m1-incident-refusal '  if [ -e "$INCIDENT_FILE" ]; then' '  if false; then' _lib.sh
# Personal Dot 6468831704 / 7968472561: complete states only, unclean stops remembered, identity,
# interrupted records, the worker in restart.
run_mutation m1-cstate-complete "      *) printf 'unknown\\n' ;;" "      *) printf 'stopped\\n' ;;" _lib.sh
run_mutation m1-handover-required ' && handover_recorded && printf '"'"'ingress' ' && printf '"'"'ingress' _lib.sh
run_mutation m1-unclean-durable '  if [ -e "$UNCLEAN_FILE" ]; then' '  if false; then' _lib.sh
run_mutation m1-unclean-before-run '        if [ "$code" != 0 ] && ! reconciled "$id"; then' '        if false; then' _lib.sh
run_mutation m1-role-present '    if [ "$st" != stopped ]; then' '    if false; then' _lib.sh
run_mutation m1-role-identity '    if [ "$id" != "${WAS_ID[$k]}" ]; then' '    if false; then' _lib.sh
run_mutation m1-records-pending '  if [ -e "$PENDING_FILE" ]; then' '  if false; then' _lib.sh
run_mutation m1-pending-written '"${MEMVID_BACKEND_IMAGE:-local-build}" >"$PENDING_FILE" \' '"${MEMVID_BACKEND_IMAGE:-local-build}" >/dev/null \' _lib.sh
run_mutation m1-pending-cleared '  rm -f "$PENDING_FILE" 2>/dev/null;' '  true;' _lib.sh
run_mutation m1-restart-worker '[ -z "$w_img" ] || [ "$w_img" = "$r_img" ]' 'true' _lib.sh
# Personal Dot 6470427875 / 7971897689: the stop recorded before it starts and verified after a
# failed or interrupted run; absent roles; the handover record's own form.
run_mutation m1-verify-intent $'  refuse_on_incident\n  verify_stop_intent\n' $'  refuse_on_incident\n' _lib.sh
run_mutation m1-intent-record '"${WAS_RUNNING[$k]}" "${WAS_ID[$k]}" >>"$STOP_INTENT_FILE"' '"${WAS_RUNNING[$k]}" "${WAS_ID[$k]}" >/dev/null' _lib.sh
run_mutation m1-stop-rc 'compose stop backend mindmap-worker || stop_rc=$?' 'compose stop backend mindmap-worker || true' _lib.sh
run_mutation m1-absent-reconcile '        if [ "$topo" = down ]; then' '        if true; then' _lib.sh
run_mutation m1-handover-form "    && grep -qxE '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z' \"\$CUTOVER_FILE\"" '    && true' _lib.sh
run_mutation m1-stop-event "stop_event() { docker inspect --format '{{.Id}}@{{.State.FinishedAt}}'" "stop_event() { docker inspect --format '{{.Id}}'" _lib.sh
run_mutation m1-handover-one-line '[ "$(wc -c <"$CUTOVER_FILE")" -eq 21 ]' 'true' _lib.sh
run_mutation m1-registry-required '  die "no selected image' '  compose build; : "no selected image'
run_mutation m1-rollback-floor "grep -qx '  ingress:'" 'true' rollback.sh
run_mutation m1-restart-controller $'\nwithdraw_before_mutation\ncompose up -d' $'\ncompose stop backend mindmap-worker\ncompose up -d' restart.sh
run_mutation rollback-archive-floor 'if [ "$SCHEMA" = 1 ] && ! target_supports_archive "$SHA"; then' 'if false; then' rollback.sh
run_mutation rollback-archive-guard-required 'if [ "$SCHEMA" = 1 ] && [ "$GUARD" != 1 ]; then' 'if false; then' rollback.sh
run_mutation rollback-archive-exact-line "FACTS_RE='^archive_schema=" "FACTS_RE='archive_schema=" rollback.sh
run_mutation rollback-archive-unreadable '    || die "rollback refused: the archive preflight' '    || true; : "rollback refused: the archive preflight' rollback.sh
run_mutation rollback-archive-contract "| grep -x 'ARCHIVE_CONTRACT_VERSION = 1' >/dev/null" "| cat >/dev/null" rollback.sh


# Frontend ordering (V9.6, D17): each guard in deploy_frontend.sh must be able to fail its harness.
finish_mutations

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
