# RG-01 container rehearsal on the locally adjusted candidate image

Asked by Dot Business on #330 (7724473476), with Personal Dot's container requirements
(6345038144). **Result: pass, as test evidence only.** It runs on a **locally adjusted
candidate build** of `f82f3c6c` (see `RG01-PACKAGING-AVAILABILITY.md` and `packaging/`). That
build is not the reproducible release artifact, and this rehearsal is not release approval.
M1 stays BLOCKED, and production stays NO-GO.

Script: `BE/scripts/m1_rg01_container_rehearsal.py`. Contract tests:
`BE/tests/test_m1_rg01_container_contract.py` (139 offline cases, no Docker).

## Inputs, pinned in `evidence/rg01-container-f82f3c6c-expected.json`

| Input | Value |
|---|---|
| App commit / tree | `f82f3c6c…` / `a1feacaf…` |
| Candidate image (locally adjusted build) | `sha256:55643cfd6aac7e05369d4d959a2718679c0f91cfffc0284174aa6f92fe33eb06` |
| Wrapper commit and files | `747f81bb…`, `guarded_entry.py` and `posture.py` blobs and sha256s |
| Test-only wrapper layer | `FROM` the candidate id, copies the two files, `ENTRYPOINT ["python", "/opt/rg01/guarded_entry.py"]`; Dockerfile sha256 `f45e200d…`; built with `--network none`, `SOURCE_DATE_EPOCH=0`, `rewrite-timestamp`, no attestations, so the output id is reproducible: `sha256:6b052b1a6f405b0c3c341a101b0944dfbc825e4858055bc9f213a8651e3e1024` |
| PostgreSQL | `postgres:16@sha256:ce811508…`, data on tmpfs, database `m1_rg01_worker_test` |
| Scripts | rehearsal and activation-check sha256s |

A live run whose identity differs from that file stops before any network or container
starts (`evidence/rg01-container-refused-wrong-wrapper.json`: expected wrapper id changed,
exit 1, no network, no scenario).

## What runs

One Docker network created with `--internal` and removed at the end. No container publishes
a port. The database is reached through the network alias `db`, which the candidate's own
test-database guard accepts. The candidate image itself runs the migrations
(`20261208_v7_preferences`). HTTP probes come from a throwaway container on the same internal
network, and outbound connects from inside each role's network namespace (to `1.1.1.1:443`
and `8.8.8.8:53`) fail with `ENETUNREACH`.

## How each container is bound to its observations

The verdict records only raw observations and recomputes every check from them:

- the immutable container id, and the image id the container runs. The image id is compared
  with the independently expected wrapper image id, never with what the harness meant to
  start;
- the inspected entrypoint and arguments (`python /opt/rg01/guarded_entry.py <role>`);
- the process read from the host at that container's `State.Pid`, after exec: cmdline,
  posture and launch environment, `NSpid` (it must end in 1, so it is PID 1 in its own
  namespace), and a cgroup that names that container id.

Both roles are PID 1 in separate containers, so the process harness's parent-PID rule is not
reused. The binding is container id → `State.Pid` → namespace PID and cgroup. A missing or
mismatched observation fails that role even when `/health` or the heartbeat is green.

Two cross-checks were added after Personal Dot's review (6345782678):

- **M1-PD-007:** when both role rows are present, they must name different containers and
  processes: full container id, host PID, the first `NSpid` entry and the cgroup binding.
  This is reported under `pair.distinct_roles`. A receipt where both rows describe the same
  container or process fails with exactly that check, even though each row alone is consistent.
- **M1-PD-008:** the receipt records the two raw heartbeat observations (worker identity to
  epoch seconds, new rows only). Worker liveness is recomputed from them: exactly one worker
  identity, the same in both observations, with a strictly later time. Disjoint identities,
  an extra worker, an unchanged time or a summary boolean do not pass.

## Results (`evidence/rg01-container-f82f3c6c.json`)

| Scenario | Verdict | Web `/health` | Anonymous `/list-indexed` | Notes |
|---|---|---|---|---|
| candidate (both roles through the wrapper image) | pass | 200 | 401 | worker writes one advancing heartbeat; both stop on SIGTERM with exit 0 |
| web_bypass_auth_unset (candidate image's own default command, auth unset) | fail, as expected | 200 | **200** | image, entrypoint, exec plan, posture, anonymous access and clean stop fail |
| web_bypass_posture_set (default command, posture set) | fail, as expected | 200 | 401 | image, entrypoint, exec plan and clean stop fail |
| worker_absent | fail, as expected | 200 | 401 | every worker check fails |

No job rows were touched, and no container or network was left behind.

## Findings

- **The image's own default command does not stop cleanly.** `CMD ["sh", "-c", "gunicorn …"]`
  leaves `sh` as PID 1. It does not pass SIGTERM on, so Docker kills the container after the
  20 s grace period (exit 137). The guarded entry execs gunicorn as PID 1 and stops with exit 0.
  Whatever runs the candidate should not rely on the default command as it stands.
- `/ready` answers 200 in every scenario, including without auth and without a worker. This
  matches the earlier activation-check finding.
- Without auth, anonymous `/list-indexed` answers 200 from the unguarded image, as before.

## Not covered

The release artifact itself (this is a changed recipe), any registry push, restore-to-cutoff,
code-only rollback, cross-version rollback (still BLOCKED until a trusted prior release
exists), production state, deployment wiring, public ingress, and independent review.

Start order is not Compose order. Here the worker starts first and its heartbeat is seen
before web starts; `docker-compose.prod.yml` starts the worker only after `backend` is healthy.
The rehearsal is not evidence for the composed startup or for any re-entry after deploy,
rollback or restore (RG-12, RG-13 in `RELEASE-GATE-REVIEW.md`).
