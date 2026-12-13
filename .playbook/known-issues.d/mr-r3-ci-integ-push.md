# Round 3 PR-R3-01 — merged integration SHAs had no CI run of their own (2026-12-12)

- **Symptom:** PRs #295 and #297 had green CI, but the merge commit `62673b2d` on
  `integ/modular-rag` had no workflow run. A PR run tests the PR head merged with the base
  *at the time of the run*; if the base moved after that run, the commit that actually
  landed was never tested. Round 2 cited PR runs as integration evidence.
- **Root cause:** `ci.yml` ran `on.push` for `main` only. For the integration branch it had
  only `pull_request`.
- **Fix:** `on.push.branches` is `["main", "integ/modular-rag"]`. Every job `if:` gets the
  same full-run escape hatch as `main`, so a path filter cannot skip the backend
  integration suite on an integ push. Concurrency uses one group per SHA for integ pushes,
  so two merges in a row never cancel the first run. `scripts/ci_required_gate.py` models
  both refs as full runs (`FULL_RUN_REFS`).
- **Not changed:** `deploy.yml` (`workflow_run` on `branches: [main]`, job `if:`
  `head_branch == 'main' && event == 'push'`) and `scripts/deploy_gate.sh`
  (`branch_not_main`). No `continue-on-error` was added. `main` behaviour is unchanged.
- **Regression:** `scripts/tests/test_ci_required_gate.py` — integ full-run scenarios, the
  drift check against both refs, and `IntegPushNeverDeploys` (push trigger list, deploy
  trigger, `deploy_gate.sh` rejects an integ run).
- **Prevention:** integration evidence is the CI run whose `head_sha` equals the merged
  commit, never a PR run on an older base.
