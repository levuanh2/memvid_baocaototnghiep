# M1 release-safety evidence (authenticated-only candidate)

Owner of this track: Claude Duet (handoff from Dot Business on #325, 2026-12-14). Scope:
Tasks 3–6 of the M1 brief. Production stays NO-GO; benchmark NOT RUN; nothing here touches
production data, `main`, deploy, paid APIs or hosted SQL.

| Part | Files | Status |
| --- | --- | --- |
| Authenticated-only acceptance | `BE/tests/test_m1_auth_only_acceptance.py` | Route sweep over the live url_map with six bad identities, public allowlist pinned, cross-user poll/SSE/resume/timeline, cache scope, adaptive router absent, RG-01 strict xfail |
| Restore rehearsal (A before capture, B after) | `BE/tests/test_m1_restore_rehearsal.py`, `BE/tests/_m1_release.py` | EC2 data dir via `backup.sh`/`restore.sh`, WAL capture, running job → interrupted, Postgres exported snapshot; checkpoint WAL gap as strict xfail (M1-RB-01) |
| Code-only rollback | `BE/scripts/m1_rollback_compat.py`, `BE/scripts/m1_rollback_reader.py`, `ROLLBACK-HARNESS.md` | Static report and reader check both validated on `main` vs `integ` (no read differences; offline mode does not write the vector index). Candidate-specific run waits for both exact refs |
| Isolated rehearsal (790139a) | `REHEARSAL-790139a.md`, `evidence/rehearsal-790139a-*.json` | Same-SHA control on candidate-written marker B: no differences. Fresh PDF export through authorized routes; other user and anonymous refused. RG-11 seen with the gate off. Cross-version rollback stays BLOCKED |
| RG-11 acceptance (#337 + #334) | `RG11-ACCEPTANCE-337-334.md`, `evidence/rg11-acceptance-337-334-*.json`, `BE/tests/test_m1_stored_publication_acceptance.py` | Composed tree `a1feacaf`: protected stored results withheld with the gate off, also after supported writes and capture/restore; legacy and current-proof reads served; other user and anonymous refused; timeline owner-only with observability metadata only; harness `pass`, RG-11 closed, gate off and on. Not release authority |
| RG-01 worker smoke | `RG01-WORKER-SMOKE.md`, `evidence/rg01-worker-smoke-f82f3c6c.json`, `BE/scripts/m1_rg01_worker_smoke.py` | Wrapper `747f81bb` on composed app `f82f3c6c`, no egress, loopback throwaway Postgres: invalid posture refused with no heartbeat; valid posture execs the worker, heartbeat advances, SIGTERM exits 0 cleanly. Not activation, rollback or restore readiness |
| RG-01 activation check | `RG01-ACTIVATION-CHECK.md`, `evidence/rg01-activation-f82f3c6c.json`, `evidence/rg01-activation-f82f3c6c-expected.json`, `BE/scripts/m1_rg01_activation_check.py`, `BE/tests/test_m1_rg01_activation_contract.py` | Verdict bound to separately supplied identities. Both roles through wrapper `747f81bb` on composed app `f82f3c6c`, isolated: candidate passes; web started without the wrapper (auth unset or set) and a missing worker each fail activation while `/health` is 200. Separate from restore and rollback; no earlier revision named as fallback |
| RG-01 disposable packaging | `RG01-PACKAGING-AVAILABILITY.md`, `packaging/` | Unchanged Dockerfile could not build here. Locally adjusted build (separate build file: runner proxy CA as a build secret, https Debian indexes for the install step) of `f82f3c6c`, image `sha256:55643cfd…`, not pushed. Not the reproducible release artifact |
| RG-01 container rehearsal | `RG01-CONTAINER-REHEARSAL.md`, `evidence/rg01-container-f82f3c6c.json`, `evidence/rg01-container-f82f3c6c-expected.json`, `BE/scripts/m1_rg01_container_rehearsal.py`, `BE/tests/test_m1_rg01_container_contract.py` | On the locally adjusted image: reproducible test-only wrapper layer `sha256:6b052b1a…`, internal network, no published ports, tmpfs `_test` Postgres. Candidate passes with per-container id, image, entrypoint and host-side process binding; unguarded web (auth unset or set) and a missing worker fail while `/health` is 200. Finding: the image's default `sh -c` command is killed on stop (exit 137). Test evidence only |
| RG-12/RG-13 lifecycle rehearsal | `RG12-LIFECYCLE-REHEARSAL.md`, `evidence/rg12-lifecycle-f82f3c6c*.json`, `evidence/rg12-lifecycle-refused-wrong-target.json`, `BE/scripts/m1_rg12_lifecycle_rehearsal.py`, `BE/tests/test_m1_rg12_lifecycle_contract.py` | Disposable Compose project on the adjusted image, internal networks, separately controlled ingress: activation, code rollback to a synthetic target image, restore, restore recovery, data-only restore and two negative controls. Ingress closed first, admitted only after recomputed readiness; failed restore and data-only never success; worker starts after web is healthy. Deploy, rollback and restore scripts not run or changed. Test evidence only |
| RG-12 restored database read through the app | `RG12-DB-RESTORE-REHEARSAL.md`, `evidence/rg12-db-restore-f82f3c6c*.json`, `evidence/rg12-db-restore-refused-wrong-wrapper.json`, `BE/scripts/m1_rg12_db_restore_rehearsal.py`, `BE/tests/test_m1_rg12_db_restore_contract.py` | Synthetic A-before/B-after capture on the app's own schema; each re-entry restores into a fresh PostgreSQL target, binds both roles to it (environment and every session by oid, worker heartbeat there) and reads it with a normal authenticated `GET /api/documents` (A present, B absent) before ingress is admitted. Failed restore, data-only restore, wrong target, missing A, unexpected B and a failed read are never admitted and write no success ledger line. Deploy, rollback and restore scripts not run or changed. Test evidence only |
| Store inventory | `STORE-INVENTORY.md` | Per store: capture, cutoff, pending state, rollback concern, evidence |
| Release gate review | `RELEASE-GATE-REVIEW.md` | RG-01 … RG-13; proposals only |
| Release posture (RG-01, RG-02) | `BE/tests/test_m1_release_posture.py`, `patches/M1-RG01-RG02-readiness-posture.patch` | Per Dot Business decisions: 14 strict xfails + 4 controls; patch proposed, checked in a scratch tree, not applied |
| Export ownership (M1-PD-001) | `BE/tests/test_m1_export_ownership.py`, `patches/M1-PD-001-export-ownership.patch` | Gap reproduced (4 strict xfails); patch proposed and checked in a scratch tree, not applied |

Run locally (from `BE/`, as a non-root user for the Postgres case):

```bash
python -m pytest -q tests/test_m1_restore_rehearsal.py tests/test_m1_auth_only_acceptance.py
```

On CI (`GITHUB_ACTIONS=true`) missing tools fail the restore rehearsal instead of skipping.

Self-review only. Independent review by Personal Dot is required before any of this counts.
