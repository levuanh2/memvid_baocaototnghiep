## Every deploy after the first stopped at step 3 on a stray `__pycache__` (fixed 2026-12-09)

**Symptom (production, V7 deploy, run 48105678198 attempt 1):** `deploy.sh` step 3 refused with
"build inputs under BE/ ... are not exactly the checked-out commit" and listed one ignored file,
`BE/scripts/__pycache__/storage_backup.cpython-314.pyc`, dated 2026-12-07 09:24 UTC: the V9.6
deploy. Nothing migrated and the old backend kept serving. Removing the file and rerunning
deployed. The rerun wrote the file again.

**Root cause:** step 5a runs `python3 scripts/backup_gate.py` on the host from the app checkout.
The gate imports `BE/scripts/storage_backup.py`, so host python (3.14) wrote bytecode into the
tree. Step 3 of the next deploy treats any ignored file under `BE/` as a build input that is not
the commit, which is correct, so the deploy after any successful gate run always failed.

**Fix:** `python3 -B` for the gate call. **Regression:** `scripts/tests/test_deploy_pinning.sh`
asserts the gate is called with `-B`. **Prevention:** any host-side python run from the release
checkout must not write into it (`-B`, or run from a copy such as `/opt/memvid/release-tools`).

**Operator note:** the V7 deploy ran the old `deploy.sh` and wrote the file again; it was removed
by hand on 2026-12-09. Until this fix is deployed, check
`git status --porcelain --ignored -- BE` in `/opt/memvid/app` before a deploy.
