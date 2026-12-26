#!/usr/bin/env bash
# M1-PD-004: reproducible test-only composition of exact source commits.
#
#   m1_compose_candidate.sh BASE WRITER GUARD OVERLAY_REF WORKTREE_DIR
#
# Builds, in a new detached worktree, BASE + merge WRITER + merge GUARD (the app tree under
# test), then one overlay commit that adds only the test helper and acceptance test taken
# byte for byte from OVERLAY_REF. Author, committer, dates and messages are fixed, so the same
# inputs give the same commit ids on any machine. Prints the ids, trees and blob ids.
# Test-only: never a release, never merged anywhere.
set -euo pipefail
base=$1 writer=$2 guard=$3 overlay_ref=$4 dir=$5
[ ! -e "$dir" ] || { echo "refusing: $dir exists" >&2; exit 2; }
export GIT_AUTHOR_NAME="M1 test composition" GIT_AUTHOR_EMAIL="m1-composition@invalid"
export GIT_COMMITTER_NAME="M1 test composition" GIT_COMMITTER_EMAIL="m1-composition@invalid"
export GIT_AUTHOR_DATE="2026-12-14T00:00:00+0000" GIT_COMMITTER_DATE="2026-12-14T00:00:00+0000"
git worktree add -q --detach "$dir" "$base"
git -C "$dir" -c commit.gpgsign=false merge -q --no-ff --no-edit -m "test-only: merge writer $writer" "$writer"
git -C "$dir" -c commit.gpgsign=false merge -q --no-ff --no-edit -m "test-only: merge guard $guard" "$guard"
composed=$(git -C "$dir" rev-parse HEAD)
overlay_files="BE/tests/_m1_release.py BE/tests/test_m1_stored_publication_acceptance.py"
for f in $overlay_files; do
  git -C "$dir" show "$overlay_ref:$f" > "$dir/$f"
  git -C "$dir" add "$f"
done
git -C "$dir" -c commit.gpgsign=false commit -q -m "test-only: overlay acceptance tests from $(git rev-parse "$overlay_ref")"
echo "base=$(git rev-parse "$base^{commit}")"
echo "writer=$(git rev-parse "$writer^{commit}")"
echo "guard=$(git rev-parse "$guard^{commit}")"
echo "overlay_source=$(git rev-parse "$overlay_ref^{commit}")"
echo "composed_commit=$composed"
echo "composed_tree=$(git -C "$dir" rev-parse "$composed^{tree}")"
echo "overlay_commit=$(git -C "$dir" rev-parse HEAD)"
echo "overlay_tree=$(git -C "$dir" rev-parse 'HEAD^{tree}')"
for f in $overlay_files; do
  echo "blob $f=$(git -C "$dir" rev-parse "HEAD:$f") sha256=$(sha256sum "$dir/$f" | cut -d' ' -f1)"
done
