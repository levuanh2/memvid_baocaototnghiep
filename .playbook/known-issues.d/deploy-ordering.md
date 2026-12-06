## Frontend deployed itself independently of the backend release gates (fixed V9.6, D17, P0)

**Symptom:** Render `studymap-web` had `autoDeployTrigger: checksPass` on main, so it went live
minutes after each merge whether or not `deploy.yml` later accepted the same commit (backup
gate, migration, health, superseded). A refused backend + new frontend was possible.

**Root cause:** two independent deploy triggers on one commit; nothing ordered them.

**Fix:** `render.yaml` `autoDeployTrigger: "off"`; `deploy.yml` runs `scripts/deploy_frontend.sh`
only when the backend step printed `outcome=deployed`; the script waits for the public `/health`
to report `status: ok` and `revision == SHA`, then calls the Render deploy hook with `ref=SHA`.
`scripts/tests/test_deploy_frontend.sh` + 7 mutations in `test_deploy_guard_mutations.sh`.

**Also found:** the suspended old Render service `studymap-api` still has auto-deploy on and a
build command that migrates production without the backup gate. Owner must turn it off or
delete it (docs/release/v9.6/DEPLOY_ORDERING.md).

**Prevention:** one workflow owns the release order; no service may deploy itself from main.
