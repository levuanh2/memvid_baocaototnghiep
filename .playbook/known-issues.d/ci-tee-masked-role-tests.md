## CI: `pytest | tee` hid failing role-contract tests (found V9.6 closeout)

**Symptom (review, not observed as a red run):** the "Role contract tests as the app role" step
ran `python -m pytest ... | tee roles.out` under GitHub's default `bash -e`, which has **no
`pipefail`**. A pipeline's status is `tee`'s, so failing role, guard or archive tests left the
step green. The only check after it caught **skipped** tests, not failed ones.

**Root cause:** `run:` steps without `shell: bash` get `bash -e {0}`. Only an explicit
`shell: bash` gets `-eo pipefail`.

**Fix (#268):** `set -o pipefail` at the top of that step and of the new PostgreSQL 17 drill
step, which uses the same `| tee` pattern.

**Regression note:** if the role tests had been failing silently, the first run with this fix
turns red. That is the fix working; investigate the test, never remove `pipefail`.

**Prevention:** any `run:` step that pipes a test command needs `set -o pipefail` or
`shell: bash`. `grep -n "| tee" .github/workflows/*.yml` should show only steps that have one.
