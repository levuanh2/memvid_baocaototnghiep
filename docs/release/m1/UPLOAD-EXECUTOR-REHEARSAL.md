# M1 step 4a: isolated upload-executor rehearsal at `fd8ee088` (web-thread mode)

Status: **web-thread mode PASS in an isolated sandbox; RQ consumer path PENDING; production
queue mode UNKNOWN.** This is test evidence for step 4a of `STAGING-VERIFICATION-PLAN.md`
only. It is not release proof, not rollback proof and not staging. M1 stays BLOCKED and
production stays NO-GO.

Answers Dot Business comment 7780640305 on #330.

## Capability and environment boundary

- Docker client and daemon were both present on Claude's cloud test machine. The daemon is a
  separate instance started for this work with its own data root; it is not a production,
  staging or shared host.
- The candidate image was built locally from integration `fd8ee088`
  (`fd8ee08820a95d96e0b4d893dbf92d6be34fc80d`) with
  `packaging/Dockerfile.local-adjusted-fd8ee088`. That file is `BE/Dockerfile` at
  `fd8ee088` with the same two build-time adjustments as the earlier `f82f3c6c` build (the
  sandbox proxy CA passed as a BuildKit secret, and https Debian sources for the install step
  only). `BE/Dockerfile` and the requirements files are unchanged between `f82f3c6c` and
  `fd8ee088`.
- Image `m1-candidate-fd8ee088:local-adjusted-a`, id
  `sha256:0358601255d103d39a82134d743b09a9e5a230eb8d6fbc9eccab686329051364`, label
  `org.opencontainers.image.revision=fd8ee08820a95d96e0b4d893dbf92d6be34fc80d`. Because of the
  adjustments it is **not** the #338 release artifact and must not be used as one. It was not
  pushed to any registry.
- Postgres `postgres:16@sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a`
  on tmpfs, disposable database `m1_upload_test`, migrated with `alembic upgrade head`.
- All containers ran on an internal bridge network with no route out and no published ports.
  No production host, data, secret or registry was touched. `AUTH_SECRET` was a throwaway
  value; the evidence records key names only.
- Providers: `SKIP_MODEL_LOAD=1` (fake embeddings), no provider keys, object storage not
  configured (the local copy is the store). No paid API.
- Owner and second user were invented (`example.invalid` addresses); the upload was a small
  synthetic `.txt`.

## Topology

Two roles from the same candidate image, matching `docker-compose.prod.yml` at `fd8ee088`:

| Role | Command | Notes |
|---|---|---|
| backend | image default (gunicorn) | health check `GET /health` |
| mindmap-worker | `python -m app.jobs.guided_worker` | Guided Mind Map worker, checked separately |

The HTTP client ran in a third container from the candidate image. Harness:
`BE/scripts/m1_upload_executor_rehearsal.py`, sha256
`08e246fad8dcee98bb2213418ba2ae2098804c5dcd180a2ad96faa54a5157105`.

## Queue mode (explicit rehearsal choice)

Web-thread mode: `QUEUE_ENABLED=false`, no `REDIS_URL`. This was chosen for the rehearsal as
Dot Business asked; it is not a statement of what production uses. Production's
`QUEUE_ENABLED` comes from the host env file, which was not read.

## Result: web-thread run (`evidence/upload-executor-thread-fd8ee088.json`) — PASS

- Register owner and other: 201. Anonymous upload: 401. Owner upload: 201.
- Source status read by the owner: `processing` then `ready`, substatus `memory_tree_ready`,
  `can_query` true.
- Job read by the owner: `done`, progress 100, `job_type` ingest. Document read by the owner:
  status `completed`, and it appears in the owner's list.
- Other user: 404 on source status, job and document, and the document is absent from their
  list. Anonymous: 401 on the same routes.
- Executor: the web log has `queue enqueue_thread queue=ingest mode=disabled job_id=<id>` for
  this job and no RQ lines. The Guided worker log does not name the job, and the Guided worker
  was still running at the end.
- Both roles ran the recorded image id. Nothing was left behind (no containers, no network).

## Negative control: queue on, no consumer (`evidence/upload-executor-rq-no-consumer-fd8ee088.json`) — FAIL as expected

Same harness and image with `QUEUE_ENABLED=true` and `REDIS_URL` pointing at a host that does
not exist on the network, and no RQ consumer.

- Owner upload: 503 with the app's "queue not ready" message.
- Web log: `queue enqueue_failed_fail_closed queue=ingest job_id=<id> err=... Temporary
  failure in name resolution`.
- Recorded failures: `upload_not_accepted`, `stopped`. The upload was refused up front; it did
  not fall back to the web thread. Whether a document or job row was left behind in this case
  was not checked.

This shows the harness can fail, and that with the queue on and nothing to receive the job,
an upload is refused rather than silently run elsewhere.

## Observation not investigated

In the passing run the index directory under the data dir was still empty after the source
reached `ready` (the input document and memory sqlite files were present). It was not looked
into. It may mean that documents of local origin are not indexed into that directory in this
configuration, or that the index lives elsewhere. A pass here does not show that a vector
index was written.

## What this shows and does not show

Shows, on integration `fd8ee088`, in an isolated sandbox, with synthetic data and fake
providers:

- With the queue off, an authenticated upload is run by a daemon thread in the web process,
  not by the Guided worker, and reaches a persisted terminal status that the owner can read
  through the app's own routes, while another user and anonymous are refused.
- With the queue on and no reachable queue, the upload is refused with 503 (fail-closed).

Does not show:

- What production's queue mode is, or which executor production uses.
- That an RQ consumer (`app.jobs.worker`, the `rq-worker` service in `docker-compose.yml`,
  absent from `docker-compose.prod.yml`) takes and completes the job. That path is still
  **PENDING**; it needs a Redis and a named consumer container with a recorded image id.
- Anything about #341's over-budget behaviour; no over-budget case was run.
- Anything about the production incident, past uploads, release identity or rollback. The
  image is a locally adjusted build. Exact image and rollback qualification stay with Dot
  Business.
