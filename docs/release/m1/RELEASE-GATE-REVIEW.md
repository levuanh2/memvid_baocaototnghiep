# M1 release gate review (authenticated-only candidate)

Reviewer: Claude Duet (self-review; not independent approval). Base:
`integ/modular-rag` `3d8e1b7ea7d2422350ac218ca1142865387badd6`. Read-only review of
`.github/workflows/deploy.yml`, `scripts/deploy_gate.sh`, `scripts/deploy_remote.sh`,
`scripts/deploy.sh`, `scripts/_lib.sh`, `scripts/backup_gate.py`, `scripts/backup_signers`,
`scripts/rollback.sh`, `scripts/restore.sh`, `docker-compose.prod.yml`. No pipeline file,
branch protection or production setting was changed. Production stays NO-GO.

## What the gate already enforces

| Check | Where | Holds? |
| --- | --- | --- |
| Exact release SHA: CI success for a `push` on `main`, same repo and workflow path, remote `main` still equals the run SHA | `deploy_gate.sh`, `deploy.sh` `verify_ci_success`, `require_current_main` before build and before migration | Yes |
| Signed backup manifest bound to project, release SHA and content hashes (dump, Storage run, EC2 archive) | `backup_gate.py check` before migration, no override flag, break-glass included | Yes |
| Signature trust root committed and reviewed (`scripts/backup_signers`, principal `studymap-backup`, namespace `studymap-backup-manifest`) | `ssh-keygen -Y verify` | Yes, one owner key |
| Validity window | `created_utc` within 24 h (`--max-age-hours` default) | Yes, on the manifest, not on the key |
| Migration ordering: backup gate → `run_migrations` → `verify_db_schema` → `up -d` → `health.sh` → ledger | `deploy.sh` steps 5a–7 | Yes |
| Rollback target must be ledgered or break-glass; archive-floor preflight | `rollback.sh` | Yes |
| Frontend only after backend deploy | `deploy.yml` | Yes |

## Findings

| ID | Severity for M1 | Finding | Proposal (separate patch, owner decides) |
| --- | --- | --- | --- |
| RG-01 | **Blocker** for an authenticated-only claim | `AUTH_PROTECT_APP_APIS` is not pinned by the deploy. Code default is `false` (`main.py` `_auth_protect_enabled`), `.env.example` says `false`, `docker-compose.prod.yml` does not set it and `validate_env` does not require it. The posture rests on the host `.env` alone, and `/health` does not report it. A missing or misspelled line silently opens every app route (open mode is the documented behaviour of the flag). | (a) Pin `AUTH_PROTECT_APP_APIS: "true"` in the `backend` service `environment:` block next to `PROCESS_ROLE: web`. (b) Make `/ready` fail with reason `auth_off_in_production` when `PROCESS_ROLE` is `web` and the flag is off, mirroring the existing `skip_model_load_in_production` guard. (c) Optional: add a boolean `auth_protect_app_apis` to `/api/config/status` and have `health.sh` probe one protected route for 401. Strict xfail `test_production_compose_pins_authenticated_only_posture` flips when (a) lands. |
| RG-02 | High (decide before release) | `HITL_ENABLED` defaults to **on** in `shared/config.py` and `.env.example`; the runbook assumes HITL is off in production. Nothing in the deploy pins it. With HITL on, paused reviews live in `checkpoints.sqlite`, which makes M1-RB-01 a data-loss path for pending work. | Owner states the release value. If off: pin `HITL_ENABLED: "0"` in prod compose. If on: M1-RB-01 must be fixed before release. |
| RG-03 (= M1-RB-01) | Blocker for checkpoint-dependent paths | `backup.sh` archives the host path of a single-file bind mount; commits still in the container's WAL are missed. | Capture checkpoints with SQLite's backup API inside the container (or stop writers first), then archive. Strict xfail already in `test_m1_restore_rehearsal.py`. |
| RG-04 | Medium | Signer key has no `valid-before`; one owner key, no rotation record. A leaked key stays valid until a reviewed PR removes it. | Add `valid-after`/`valid-before` options to the signers line and a rotation note in the runbook. |
| RG-05 | Medium | Rollback rebuilds the known-good image from `requirements.txt` ranges with no lock file and no retained image. The rolled-back process can run different LangGraph/LangChain versions than the ones that wrote checkpoints and caches. | Keep the previous image tagged by SHA and roll back to it, or add a lock/constraints file. |
| RG-06 | Medium | `rollback.sh` and `deploy.sh` accept `/health` 200 without checking that `/health` reports the expected `APP_BUILD_SHA`. A stale container answering 200 passes. | Compare the revision in `/health` with `APP_BUILD_SHA` in `health.sh`. |
| RG-07 | Medium (rollback limitation) | Candidate stores query results with `_publication` metadata and blocks unproved payloads at egress (`_query_delivery_result`). Known-good `main` (`dd3427e`) returns `jobs.sqlite` results raw. After a code-only rollback, results the candidate withheld become visible to their owner until the rows expire, and `_publication` (cache scope, stems, versions) is returned in the poll body. Owner-scoped, not cross-user. | Either never roll back past the publication contract (known-good must already filter), or a backward-compatible change: store the unproved payload apart from `result`. Decide per release. Not fixed by deleting rows. |
| RG-08 | Low | Migrations run while the old backend still serves (step 5 before `up -d`). Any non-additive migration breaks the running old code and any code-only rollback alike. | Keep the expand-only rule explicit in the release checklist; `m1_rollback_compat.py` lists candidate-only revisions. |
| RG-09 | Low (scope) | Backups are three separate captures (Postgres snapshot, Storage run, EC2 tar), not one point in time. Writes between them can be split. Redis, RQ and the worker container's checkpoints are not captured. | Accept and record as the defined cutoff for this release; revisit before enabling Redis or queue mode. |
| RG-10 | **Blocker (M1-PD-001)** for the authenticated-only scope | Under enforcement, an export with no recorded owner (a legacy row written while auth was off) is served to any signed-in user on all four channels: status (which also mints a download token), cancel, bearer download and signed-token download. Reproduced in isolation by `BE/tests/test_m1_export_ownership.py` (4 strict xfails; the routes return 200 and the file). Signing in is not ownership. Separately, the download route answers 404 for an unknown job before checking identity; that is inert (no file, no existence detail beyond what a uuid4 guess gives) and stays in the acceptance allowlist as `PREAUTH_404`. | Proposed patch `patches/M1-PD-001-export-ownership.patch` (3 lines in `BE/app/main.py`): under enforcement, deny an export whose owner is absent and serve only the owner; auth-off behaviour unchanged. Applied in a scratch worktree only: the 4 checks pass, and `test_mindmap_export_api.py`, `test_m1_auth_only_acceptance.py`, `test_auth_hardening.py` stay green (84 passed, 1 xfailed). Consequence to accept: legacy ownerless exports become unreachable once auth is on; they expire under the existing retention. Not applied to the candidate here; Dot Business owns that change. |
| RG-11 | High if M1 relies on withholding | The candidate's egress withholding (`_query_delivery_result`) is active only with `RAG_EVIDENCE_GATE=1`. The code default is `0`, and neither `docker-compose.prod.yml` nor `.env.example` sets it. With the gate off, a stored result whose proof no longer holds is served as is. In the isolated reader runs (`ROLLBACK-READER-HARNESS-VALIDATION.md`, runs 3 and 4) the candidate withholds the seeded record only with the gate on. | Decide whether M1 runs with the gate on. If it does, pin it the way RG-01 pins auth (readiness refuses without it). If it does not, state that withholding is not a release guarantee. Not changed here. |
| RG-12 | **Blocker** for any recovery claim (Personal Dot review 6347057619) | `restore.sh` reports "restore complete" when `compose up -d` returns, with no health or readiness check at all; its recovery branch (`activation_failed`) also restarts Compose without observing readiness and then exits as failed. `deploy.sh` (step 6 then 7) and `rollback.sh` start Compose before their liveness loop. `docker-compose.prod.yml` publishes `8080:8080` on the backend, so the host port is published at `up -d`, before any gate has run. That alone does not show that outside traffic reaches it (a restriction in front of the host could still block it), but nothing in the stack keeps it closed until readiness. A restored archive plus an accepted start request is not a restored, ready service. | Acceptance, not a patch: for each re-entry (deploy, rollback, completed restore, restore recovery), an isolated end-to-end trace that shows the reviewed image and posture for each retained role and no admitted ingress before the gate passes, and a blocked or unready activation never reported as success. If a mode is meant to be data-only, report it as data-only and keep traffic closed until activation is confirmed separately. Not changed here (production pipeline). The test-only lane in `RG12-LIFECYCLE-REHEARSAL.md` shows the ordering on a disposable Compose project, and `RG12-DB-RESTORE-REHEARSAL.md` shows a freshly restored database bound to both roles and read through the app before admission; neither is evidence for the real scripts. |
| RG-13 | High (evidence scope) | Compose starts `mindmap-worker` only after `backend` is healthy (`depends_on: condition: service_healthy`). The RG-01 container rehearsal starts the worker first and waits for its heartbeat before web. Its start order is a harness choice, not Compose evidence. | If the web check is changed to wait for worker readiness, that needs a startup contract that cannot deadlock against this `depends_on`, shown on the actual composed order. If the worker is out of M1 scope, document and prove the exclusion instead of reusing the two-role rehearsal. |

## Dot Business decisions (PR #330 comment 7693830943) and the acceptance that follows

Dot Business owns candidate implementation and selection; this track owns the isolated acceptance and reader evidence.

| ID | Decision | Acceptance in this PR | Proposal (not applied) |
| --- | --- | --- | --- |
| RG-01 | Hard gate. Startup or activation verifies auth enforcement and refuses readiness when it is absent or off. A test that sets the flag is not deployment evidence. | `BE/tests/test_m1_release_posture.py`: strict xfails for both production roles × flag unset, `false`, `0`, `off`, empty and a misspelling; controls show the same process is ready with auth on and that a non-production box is not held to the posture. Permitted authenticated use stays covered by `test_m1_auth_only_acceptance.py::test_valid_identity_passes_the_gate`. | `patches/M1-RG01-RG02-readiness-posture.patch`: a readiness reason when a production role runs without enforcement. |
| RG-02 | HITL and checkpoint-dependent paths are excluded from M1 unless separately restored and reviewed. Enforce the exclusion; do not infer it from a default; keep the M1-RB-01 strict xfail. | Same file: strict xfails that, in a production role with HITL unset or `1`, HITL resolves off or readiness refuses. Control: explicit `HITL_ENABLED=0` is ready. The M1-RB-01 xfail in `test_m1_restore_rehearsal.py` is unchanged. | Same patch: a readiness reason when a production role has HITL on. |
| RG-07 | No rollback target older than the required publication contract unless a reviewed compatible protection preserves it. `main` is a harness anchor, not a ledgered known-good. An unknown eligible target blocks release. | Unchanged: the compat report flags a known-good without `_PUBLICATION_CONTRACT`; the reader runs only on two exact refs from Dot Business. | None. |
| M1-PD-001 / RG-10 | Fail-closed ownership on every export surface under enforcement, or exclude the surface; no exception for historical exports. | `BE/tests/test_m1_export_ownership.py` (unchanged). | `patches/M1-PD-001-export-ownership.patch`. |

What the readiness patch was checked against (scratch worktree only, not pushed): the 14 posture xfails pass and the 4 controls stay green. Three things go with it, all Dot Business's call:

- `tests/test_overload.py::test_ready_ok_when_production_but_skip_model_load_unset` fails under the patch, because it runs a production role with neither auth nor HITL pinned. It needs `AUTH_PROTECT_APP_APIS=true` and `HITL_ENABLED=0`.
- `docker-compose.prod.yml` sets neither variable, so the patched process would report not ready until the host env pins both.
- The deploy probes `/health` (compose healthcheck and `scripts/health.sh`), never `/ready`. A readiness refusal alone does not stop a deploy or a rollback; the probe has to consult `/ready` (or the posture has to be checked on `/health` too) for RG-01 to be a gate. This touches the production pipeline, so it is reported here, not changed.

## Frontend release receipt (any candidate that changes the frontend artifact)

Added 2026-12-17 from PR #330 comment 7793444981 and review 6384330120. This applies to any candidate whose frontend artifact changes, not only one that includes #342. I checked both claims at exact `dd3427e1`:

- **The script stops at the request.** `scripts/deploy_frontend.sh` checks that the backend
  reports the revision, then POSTs to the Render deploy hook. A 2xx answer ends the script with
  "Frontend deploy requested". Render activation is never observed.
- **Backend rollback leaves the frontend alone.** `docs/AWS_DEPLOYMENT.md` says rollback reverts
  backend code and images only. The frontend is a separate rollback on Render.

What such a candidate needs before frontend credit:

1. **Pinned activated identity.** The Render deploy ID and commit that actually went live, read
   from Render, matching the candidate.
2. **Behavior on that same version.** A smoke check against that live version, including the
   sidebar when #342 is in the candidate.
3. **Rollback identity.** A verified known-good frontend identity to roll back to, or tested
   compatibility for as long as frontend and backend versions differ.

A webhook 2xx is recorded as "frontend requested, not verified". That is not an observed
failure, and it does not change whether #342 can be integrated. Nothing here authorizes a production check,
a hook call, a configuration change or a deploy.

## Not done here, by design

- No merge to `main`, no deploy, no change to `deploy.yml`, `deploy.sh`, compose, branch
  protection or production flags. Every proposal above is text for Dot Business.
- Candidate-specific rollback evidence waits for both exact refs from Dot Business.
- Production RTO/RPO: not claimed. Local timings measure a laptop-sized synthetic set.
