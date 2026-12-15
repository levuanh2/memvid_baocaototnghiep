# RG-12 / RG-13 re-entry lifecycle rehearsal on a disposable Compose project

Asked on #330 (7728588876) after Personal Dot's addendum (6347057619). This is test evidence
only, on the **locally adjusted** candidate build of `f82f3c6c` (`packaging/`). It is not the
release artifact, not release approval, and not a rollback qualification.

It does not run or change `deploy.sh`, `rollback.sh`, `restore.sh`, `docker-compose.prod.yml`
or any production configuration. Instead it shows, in a throwaway project, the order of events
that the acceptance asks of each re-entry. The real scripts still do not meet RG-12: they start
Compose with the port published and judge success by `up -d` or by `/health` alone.

## Three states, kept apart

1. **Live.** `backend` answers `/health`. This is only what lets Compose start the worker
   (`depends_on: service_healthy`, as in production). Worker readiness is not part of web
   liveness.
2. **Application-ready.** The exact guarded pair is checked from raw observations, per intended
   role:
   - the image id, compared with the independently pinned id;
   - the entrypoint, the exec'd command line and the posture, read from the host's `/proc` at
     the container's `State.Pid`, namespace PID and cgroup;
   - no egress;
   - for web, `/health` 200 and anonymous `/list-indexed` 401;
   - for the worker, a new heartbeat identity that advances;
   - distinct containers;
   - after a restore, the restored data marker read through each role's own filesystem.
3. **Admitted.** Only then is the separately controlled `ingress` started.

## Topology

The generated compose text is pinned by `compose_sha256`:

- `db`: PostgreSQL on tmpfs, database `m1_rg01_worker_test`, migrated by the candidate image.
- `backend` and `mindmap-worker`: the RG-01 wrapper, with production-shaped environment and
  bind mounts of a synthetic data dir.
- `ingress`: a stdlib reverse proxy (`proxy_sha256`) in profile `ingress`. It is the only
  service also on the `edge` network.

Both networks are `internal`, and no port is published anywhere. Probes come from a throwaway
client on `edge` only, which cannot reach `backend` directly. Ingress counts as closed when
the client cannot reach it at all (curl exit 6, no HTTP code).

## Images

| Name | Image id | What it is |
| --- | --- | --- |
| candidate | `sha256:6b052b1a…` | RG-01 wrapper layer on the adjusted image, same as the container rehearsal |
| target | `sha256:5bd926cb…` | The same wrapper plus one label (`TARGET_DOCKERFILE`), so it has a different immutable id. Same code: it proves ordering only, not compatibility, and no earlier revision is named |

Both builds are reproducible. Two separate identity builds gave byte-identical identity files.

## Re-entries and controls (`evidence/rg12-lifecycle-f82f3c6c.json`, result `pass`)

| Re-entry | What happens | Ingress | Label, success |
| --- | --- | --- | --- |
| activation | Both roles start on candidate | admitted after readiness | `activated`, true |
| code_rollback | Images switched to target; Compose recreates web, waits healthy, then starts the worker | admitted after readiness | `rolled_back`, true |
| restore_activation | Stop, swap the data dir for synthetic archive B, start | admitted after readiness; both roles read marker B | `restored_active`, true |
| restore_recovery | Stop, move the current data aside, the swap fails, previous data put back, start | admitted only after the previous state is ready again | `restore_failed_previous_data_restored`, **false** |
| data_only_restore | Stop, swap the data to C, nothing started | stays closed | `data_only_not_activated`, **false** |
| neg_missing_worker | Web healthy (`/health` and `/ready` 200), no worker | stays closed | `blocked`; only the worker checks fail |
| neg_unexpected_web_image | Web runs candidate where target is intended; worker on target | stays closed | `blocked`; only web `identity_bound` and `launched_via_guard` fail |

Each re-entry follows the same recorded order:

1. ingress removed;
2. probe shows it closed;
3. action start and done;
4. observation;
5. admit request;
6. ingress start;
7. probe through ingress (200 on `/health`, 401 anonymous);
8. completion.

The controls stop after the observation and add a final probe that is still closed.

**RG-13:** in every activating re-entry, Docker's own records show this order:

1. `backend` started;
2. its first successful health check after that start;
3. the worker's start.

The first healthy time is read from the health log straight after `compose up` returns, before
the five-entry log rotates.

`/ready` answered 200 in both negative controls. It does not gate on the worker or on the
image, so the gate in state 2 has to sit outside the app's own readiness, as the RG-01 finding
already said.

## Refusal

`evidence/rg12-lifecycle-refused-wrong-target.json`: with a different expected target id, the
run stops at identity (`mismatched: target_image_id`) before any container, network or data dir
exists. The verdict is recomputed from raw events by `--verify` against the expected file. The
first live run (r1, before the `action_outcome` check was added) now fails under the current
verifier because its script hash differs. The committed receipt is r2.

## Contract

`BE/tests/test_m1_rg12_lifecycle_contract.py` covers 315 offline cases (14 skips are the
correct value of a parametrised label or flag). It checks that:

- every re-entry fails when ingress was not seen closed first, or when it is admitted before
  readiness or without a request;
- every re-entry fails when readiness is recomputed false, whether from a static heartbeat, a
  missing worker, a wrong image, auth off, HITL on, a shared container, a published port, or a
  wrong or missing restored marker;
- the composed start order is violated, the label or exact boolean is wrong, or the action
  outcome contradicts what happened, such as a recovery reported as swapped;
- a control is admitted or blocked for another reason, data-only leaves anything running, a
  scenario is missing or out of order, or any report-level identity, network, database or
  cleanup field is off.

## Not covered

- The real deploy, rollback and restore scripts, and their changes.
- Production compose and host paths.
- The `checkpoints.sqlite` single-file mount, excluded with HITL under RG-02.
- The release artifact and registry.
- Rollback compatibility, and any earlier revision.
- Public ingress, TLS and load balancers.
- Production state and RTO/RPO.
