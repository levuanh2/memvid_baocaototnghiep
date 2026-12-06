# Release order: backend first, frontend only at the same commit (V9.6, D17)

## Problem (measured 2026-12-06, read-only via the Render API)

- `studymap-web` (static site) has `autoDeploy: yes` and `autoDeployTrigger: checksPass` on `main`.
  Its last deploys ran a few minutes after each merge (`trigger: new_commit`).
- The backend deploys through `.github/workflows/deploy.yml`, which starts **after** CI
  completes. It runs the backup gate (#255), the migration, the health check, and finally the
  activation.
- Nothing linked the two. The frontend could go live at commit X while the backend had refused
  X: gate refused, migration failed, health failed, or main moved on.
- **Second finding:** `studymap-api` (the old Render backend) still exists. It is suspended by
  the user, with no deploy since 2026-09-15. But it still has `autoDeploy: yes / checksPass`,
  and its build command runs **production migrations** (`ALEMBIC_ALLOW_PRODUCTION=1 ...
  run_migrations --moi-truong production`) with no backup gate. Resuming it would migrate
  production outside the release sequence.

## Sequence after this change

| Step | Where | Refuses when |
|---|---|---|
| 1. CI green on the `push` to main | ci.yml | any required job fails |
| 2. Verified SHA = current main | deploy.yml, `deploy_gate.sh` | not a push to main, wrong repo or workflow, main moved (skip) |
| 3. Backup gate | `deploy.sh` (#255) | backup missing, stale, wrong project, unreadable |
| 4. Migration + schema verify | `deploy.sh` | migration or verify fails |
| 5. Activation + health on the box | `deploy.sh` / `deploy_remote.sh` | health fails, HEAD moved (exit 75 = superseded) |
| 6. Public health reports `status: ok` and `revision == SHA` | `deploy_frontend.sh` | any other revision or status after 30 tries x 10 s |
| 7. Render deploy hook with `ref=SHA` | `deploy_frontend.sh` | hook missing, or HTTP not 2xx |
| 8. Smoke test | owner/operator | — |

Steps 6 and 7 run only if step 5 printed `outcome=deployed`. Any refusal earlier leaves the
previous frontend live, and the workflow is red.

`concurrency: production-deployment` (no cancel) serializes deploys. A newer commit's run
waits, then deploys both halves itself.

**Merge commit vs RC SHA:** the deployed SHA is the `head_sha` of the **push** CI run on main.
That is the merge commit of #198, not the integ RC SHA. The backup gate (#255) and the
frontend hook both use this same `steps.gate.outputs.sha`.

## Tests (no network)

`scripts/tests/test_deploy_frontend.sh` covers these cases:

- success with `ref` pinned;
- a hook URL with and without a query string;
- a backend that is still starting (old revision twice, then the right one);
- a backend on another revision;
- the right revision but not ok;
- health unreachable;
- a revision that only has the SHA as a prefix;
- the hook secret missing;
- a short or non-hex SHA;
- the hook answering HTTP 500 or not reachable;
- the hook key never printed.

`test_deploy_guard_mutations.sh` removes each of the 7 guards in a copy and requires the
harness to fail.

Local run: **NOT RUN**. This machine's shell allowlist refuses nested `bash`. CI runs both
scripts in the "Deploy script tests" job.

## Owner actions before the release merge (production Render settings; the agent changes none)

1. **studymap-web:** set Auto-Deploy to **Off** in the Render dashboard *before* merging #198.
   - `render.yaml` now says `autoDeployTrigger: "off"`.
   - If the Blueprint syncs on merge, a sync could itself start a deploy at the merge commit.
     Turning it off first removes that window.
2. Create a **deploy hook** for studymap-web (Settings → Deploy Hook). Store it as the GitHub
   Actions secret `RENDER_WEB_DEPLOY_HOOK` in the `production` environment, and do not paste it
   anywhere else.
   - Check in Render's docs that the hook honours `ref=<commit>` on your plan.
   - If it does not, the hook deploys the branch head. That is still main at this SHA, because
     deploys are serialized and main cannot have moved without a newer run queued behind this
     one.
3. **studymap-api** (suspended old backend): set Auto-Deploy to Off, or delete the service. It
   must never run its migrating build again.
4. First release: watch the Deploy run. Steps 6 and 7 must print `Frontend deploy requested at
   <sha>`. Then confirm on Render that the deploy's commit is that SHA.

## Limits

- Render builds the frontend after the hook. A Render build failure leaves the old frontend
  live, with a newer backend. That is safe only if every backend change stays compatible with
  the previous frontend for one release. This is the existing roll-forward rule.
- Frontend deploy status is not polled. That would need the Render API key in CI, which is not
  set up. The owner checks it in the dashboard (step 4).
