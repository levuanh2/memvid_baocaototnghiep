# M1 no-publish staging verification plan (two-role image and configuration)

Answer to Dot Business comment 7766171016 on #330, 2026-12-16. **This is a plan, not a run.**
Nothing in it has been executed. It pushes to no registry, uses no production host, data,
configuration or secret, and is no permission to merge, deploy or enable anything. Draft
#338 stays off. M1 stays BLOCKED and cross-version rollback stays BLOCKED.

Kept separate from the accepted isolated recovery evidence (`COMMON-CUTOFF-RESTORE.md` and the
RG-12 rehearsals): that work shows recovery of the stores, this plan is about the image and
configuration records.

## Inventory recheck (2026-12-16, read-only)

Repeated the repository-scoped checks of `ARTIFACT-INVENTORY.md`. Nothing new exists.

| Checked | Result |
| --- | --- |
| Releases and tags | None. |
| Deployments | Newest is `dd3427e1` (2026-12-10, `production` and `main - studymap-web`), then `bc67fb7b` and `085d1eb4`. No payload records an image, digest or configuration. |
| Deploy workflow runs | Newest is run 48609444260 (`dd3427e1`, 2026-12-10). No deploy since. |
| Actions artifacts | `backend-junit-report`, `frontend-dist`, `playwright-fixture-*`. No image, build record or release-image record. |
| Container registry | Account-level packages are outside this session's repository scope, so not checked. Nothing on `main` pushes to one; #338's publish job is a draft and off. |

So neither record can be identified:

- **Candidate two-role record.** Does not exist. No image of a reviewed candidate has ever
  been built by a pinned recipe and kept. The only candidate image ever built is the locally
  adjusted test build `sha256:55643cfd…` (`RG01-PACKAGING-AVAILABILITY.md`), which is not
  eligible.
- **Eligible rollback record.** Cannot be retrieved from here. The `dd3427e1` deploy log
  names local build digests for both roles, but the images were never pushed, and the
  runtime configuration and worker readiness were not recorded.

**Who can provide them.**

| Missing | Who | How |
| --- | --- | --- |
| The `dd3427e1` backend and worker images, if still on the host | Anh (owner, host access) | `docker image inspect` and `docker save` of the two local digests on the production host, plus the ledger line and the Compose file revision. Without them, there is no prior release to qualify. |
| The runtime configuration those images ran with | Anh | The effective Compose configuration and both roles' environment keys with secrets removed. |
| A retrievable record for future releases | Anh decides; Dot Business and Personal Dot review | #338 (draft, off): build once, publish by digest, deploy and roll back by digest. The first release built that way is the first that can become an eligible rollback target. |
| A reproducible recipe | Anh decides | Base image pinned by digest and Python dependencies locked. Not in #338; a follow-up. |

## The plan (if no artifact can be provided)

Goal: show, before anything is published, that a reviewed candidate can be turned into a
**two-role image and configuration record** that is complete and checkable, and that the
#338 deploy and rollback lanes behave on such records. The output is staging evidence about
the mechanism. It does not make any release eligible as a rollback target.

### Ground rules

- A disposable machine with Docker that is not the production host, with no production
  secrets, and egress limited to package and base-image hosts.
- Synthetic data only, loopback `_test` PostgreSQL, a throwaway data directory and the
  labelled local object-store stand-in, as in the accepted rehearsals.
- No `docker login`, no push, no registry of any kind. Images move only as `docker save`
  tarballs on that machine.
- Two staging SHAs chosen by Anh or the reviewers, called **P** (older) and **C** (the
  candidate), both reviewed `integ/modular-rag` heads. `main`, `dd3427e1` and `bc67fb7b` are
  not used as P, because a rebuild of an old SHA is not the image that ran.
- Every step writes a JSON receipt with the hashes of the harness that wrote it.

### Steps

1. **Build each SHA once with the #338 recipe.** For P and C: build `BE/Dockerfile` with the
   `org.opencontainers.image.revision` label, `docker save`, record image id, tarball
   sha256, SHA and builder, the same fields as #338's `build-record.json`. Build each SHA a
   second time and record whether the image id matches. Today it is expected not to match
   (unpinned base, unlocked dependencies); that result is evidence for the follow-up, not a
   failure to hide.
2. **Record both roles' configuration.** At each SHA: the git blob hash of
   `docker-compose.prod.yml`, the output of `docker compose config` with secrets replaced by
   key names, and for `memvid_backend` and `memvid_mindmap_worker` the image id, entrypoint,
   command and the environment posture that matters to M1 (`AUTH_PROTECT_APP_APIS` and
   whether the RG-01 wrapper is the entrypoint). A record is complete only when every field
   is present for both roles.
3. **Load and check identity.** On a fresh Docker state, `docker load` each tarball and refuse
   unless the tarball sha256, image id and revision label match the record. This is the same
   check #338's publish job makes before login, run without any login.
4. **Both roles ready, before traffic.** Start C's two roles on an internal network with no
   published ports. Pass only when the backend health check passes, the worker heartbeat
   advances (RG-01 worker smoke), both containers run the recorded image id, and anonymous
   requests to protected routes get 401. Web healthy with a missing or stopped worker is a
   failure.
4a. **Upload executor (added for Dot Business comment 7773109734; status: web-thread and RQ-consumer modes rehearsed in an isolated sandbox on a surrogate image, both PASS; production queue mode UNKNOWN; stock-candidate staging run PENDING).**
   A healthy web process and an advancing Guided heartbeat do not show that an upload
   completes, because ingest does not run in the Guided worker. On integration `fd8ee088`:
   - `docker-compose.prod.yml` runs `python -m app.jobs.guided_worker` as
     `memvid_mindmap_worker`, the Guided Mind Map worker only.
   - `BE/app/jobs/queue.py` `enqueue_job` sends ingest to a daemon thread in the web process
     when `QUEUE_ENABLED` is false, and to the RQ `ingest` queue when it is true. The upload
     route calls it with `fail_closed=True`, so with the queue on and enqueue failing, the
     upload is refused (503 in the rehearsal's negative control) instead of running in the
     web process.
   - `docker-compose.prod.yml` defines no RQ consumer and no Redis service. The RQ consumer
     (`app.jobs.worker`) exists only as the optional `rq-worker` service in
     `docker-compose.yml`. `QUEUE_ENABLED` for production comes from the host env file, which
     is not read here, so the effective production mode is unknown from this repository.

   In the rehearsal:
   - Record, separately from the Guided check, the effective non-secret queue mode
     (`QUEUE_ENABLED`, whether `REDIS_URL` is set, `WORKER_CONCURRENCY`) and the intended ingest
     executor: the web thread, or a named RQ consumer container with its image id. The intended
     executor is the owner's decision; the rehearsal records it and does not pick one.
   - Send one synthetic authenticated upload with fake providers (no network, no paid API).
     Follow it through that executor to a persisted terminal status for both the job and the
     document, read back by the owner through the app's own routes; another user and anonymous
     are refused.
   - If the intended path is RQ, show that an ingest consumer took the job: the job leaves the
     `ingest` queue, the consumer's log names its id, and the web process did not run it. A job
     that waits with no consumer, or a document that goes to error because enqueue failed, is a
     failure. Do not change the queue mode to get a pass.
   - Record what a pass shows for #341 (stop upload processing when usage is over budget):
     only that, on the executor the rehearsal used and with synthetic data, an upload within
     budget reaches a terminal ready status, and, if an over-budget fake-provider case is run,
     that it stops with the quota error and no incomplete index. It says nothing about
     production's queue mode, the production incident or past uploads.
   - **Local preflight by Dot Business (comment 7780611232, not staging).** On `fd8ee088`, in a
     network-isolated runner, Dot Business called the unchanged `_trigger_background_ingest`
     with the real dispatcher, a disposable SQLite job store, an invented owner and a
     fixture-only ingest callable. Two dispatch controls passed: with the queue off the callable
     ran on a daemon thread, no RQ lookup was made, and the owner's terminal test job persisted;
     with the queue on, one submission went to a recording RQ stub with the same job id, the job
     stayed pending, and nothing ran locally. That preflight had no authenticated HTTP upload,
     no real consumer, no owner status route and no app or production topology, so it does not
     complete this step.
   - **Isolated rehearsal (Dot Business comment 7780640305), see `UPLOAD-EXECUTOR-REHEARSAL.md`.**
     On a locally adjusted image built from `fd8ee088` in Claude's own sandbox Docker, with an
     internal network, disposable Postgres, invented users and fake providers: in web-thread
     mode an authenticated upload ran on the web thread, not the Guided worker, and reached
     source `ready` and job `done`, read back by the owner, with another user and anonymous
     refused. In RQ mode, with a real local Redis and one `python -m app.jobs.worker` container
     from the same image, the consumer ran the same upload to the same terminal statuses and
     the `ingest` queue drained. Two negative controls: with Redis unreachable the upload was
     refused with 503 and one fail-closed event, no web-thread fallback; with Redis reachable
     and no consumer the upload was accepted, enqueued and still waiting after 30 s.
     The verdict requires HTTP 200 well-formed owner and other-user reads over the exact route set, and the stall control requires pre-terminal states and the same job in the queue (M1-PD-015, review 6378749603). The Guided worker's heartbeat was checked separately and advanced.
     `ready` did not prove queryability: with fake embeddings the vector store skips its write,
     the index root stayed empty, the chunks have no vector id, and a same-owner query found
     nothing from the source.
     Production's queue mode stays unknown (its compose has no Redis or RQ consumer); the image
     is a surrogate, not the stock candidate or a release artifact.
   - No production inspection, upload retry for the owner, flag change, image publication or
     release approval.

5. **Deploy and roll back on records.** On the staging stack: start P, write marker A, deploy
   C, write marker B, roll back to P. After each step observe both roles on the recorded
   image id. Then run the existing reader compatibility harness
   (`ROLLBACK-COMPAT-HARNESS-VALIDATION.md`, `ROLLBACK-READER-HARNESS-VALIDATION.md`) with P's
   image against data written by C. Any read difference is a STOP and is recorded.
6. **Negative controls.** Each must refuse and write no success line: a tarball with one byte
   changed, a record naming another SHA, a worker on another image id, a stopped worker, a
   missing configuration field, and a rollback target with no record.
7. **What #338 still cannot show here.** Its deploy and rollback scripts accept only
   `ghcr.io/levuanh2/memvid-backend@sha256:…`, and `docker pull` needs a registry. Without
   publishing, steps 3 to 6 show the records and the checks, not the pull and read-back. The
   pull path needs Anh's separate decision on a disposable registry package, as in
   `docs/release/RELEASE-IMAGE-DIGEST.md` (#338), step 2.

### Stop conditions

Stop and record the reason, without retrying around it, when: a build needs a host the
machine cannot reach; any identity check fails; either role is not ready; a read difference
appears; or a step would need a login, a push, a production host or a real secret.

### What a pass would and would not mean

- **Would mean:** a candidate can be described by a complete two-role image and
  configuration record; tampered or incomplete records are refused; both roles are ready
  before traffic; a synthetic upload completes on the recorded ingest executor; and deploy
  and rollback between two staged records keep both roles on the recorded images.
- **Would not mean:** that any production release is a rollback target; that the images are
  retrievable from a registry; that the build is reproducible; any production RTO or RPO; or
  M1 GO. Cross-version rollback for the first release stays BLOCKED until a real prior
  release record exists or a separately reviewed recovery strategy replaces it.
