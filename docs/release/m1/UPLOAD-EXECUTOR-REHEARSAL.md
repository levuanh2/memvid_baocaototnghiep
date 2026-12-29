# M1 step 4a: isolated upload-executor rehearsal at `fd8ee088` (web-thread and RQ modes)

Status: **web-thread mode PASS and RQ-consumer mode PASS for upload and status, in an isolated
sandbox, on a surrogate image. `ready` did NOT prove queryability: with fake embeddings no
vector index is written and a same-owner query found nothing from the source. Production
queue mode UNKNOWN; stock-candidate staging run still PENDING.** This is test evidence for step 4a of `STAGING-VERIFICATION-PLAN.md`
only. It is not release proof, not rollback proof and not staging. M1 stays BLOCKED and
production stays NO-GO.

Answers Dot Business comments 7780640305, 7780671757 and 7782214775 (empty index), Personal
Dot reviews 6378195737 (M1-PD-015, harness verdict) and 6378749603 (route set, stall
states) on #330, Personal Dot review
6377699548 (separate Guided readiness), and DOT HOCSINH comment 7781639368 (RQ preflight
blocked for lack of a real Redis and redis-py 5.x on that runner).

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

## Build provenance: surrogate, not the stock candidate

Dot Business comment 7780671757 asks to tell a surrogate smoke apart from a build of the stock
candidate. This image is a **surrogate**:

- The stock `BE/Dockerfile` at `fd8ee088` was not built unchanged here. The sandbox reaches
  the internet only through a TLS-inspecting proxy, so stock `apt-get` over http and stock
  `pip` without the proxy CA do not complete. The two ADJUST lines in
  `packaging/Dockerfile.local-adjusted-fd8ee088` are the only differences from the stock file
  (`diff` against `git show fd8ee088:BE/Dockerfile`); the proxy CA is a BuildKit secret and is
  not in any layer.
- No restriction was bypassed: every fetch went through the sandbox's own proxy with its own
  CA, and nothing blocked was retried by another route.
- Base image: `python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`
  (resolved at build time from the unpinned tag).
- Dependencies: the builder layers (venv, `requirements.txt`, `pip install`) were reused from
  the earlier local build of `f82f3c6c`, whose `BE/Dockerfile` and requirements files are
  identical to `fd8ee088`. The installed set is in
  `evidence/upload-executor-image-fd8ee088-pip-freeze.txt` (150 packages; `torch==2.5.1+cpu`
  as pinned). `requirements.txt` has no hashes and the base tag is not pinned in the
  Dockerfile, so a rebuild can differ.
- Missing for a stock-candidate build: a digest-pinned base image in `BE/Dockerfile`, a
  hash-locked requirements file (including the `torch==2.5.1+cpu` wheel from the PyTorch CPU
  index), and a builder that reaches Debian, PyPI and the PyTorch CPU index without these
  adjustments, as in #338's CI job. Until then this result is a surrogate smoke of the
  `fd8ee088` application code, not evidence about the release image.

## Topology

Two roles from the same candidate image, matching `docker-compose.prod.yml` at `fd8ee088`:

| Role | Command | Notes |
|---|---|---|
| backend | image default (gunicorn) | health check `GET /health` |
| mindmap-worker | `python -m app.jobs.guided_worker` | Guided Mind Map worker, checked separately |
| rq-worker (RQ mode only) | `python -m app.jobs.worker` | RQ `SimpleWorker` on `ingest,summary,mindmap,rebuild,memory`; the optional `rq-worker` service of `docker-compose.yml`, not in `docker-compose.prod.yml` |

The HTTP client ran in a third container from the candidate image. Harness:
`BE/scripts/m1_upload_executor_rehearsal.py`, sha256
`5ef763a162b7aed8b66585476e33325210fb7a276a059fb5c23727b7b989fc11`. Runs on 2026-12-16 (UTC):
RQ 19:33:44Z, web-thread 19:34:08Z, Redis-unreachable control 19:34:27Z, stalled-consumer
control 19:34:43Z. The pass/fail logic is in pure functions (`upload_checks`,
`control_checks`, `stalled_checks`) covered by `BE/tests/test_m1_upload_executor_contract.py`.

## Verdict rules (after M1-PD-015 and review 6378749603)

An upload run passes only when both registered users got distinct tokens; every owner read
(source status, job, document, list) returned HTTP 200, with the list well formed and holding
the document; the refusal record holds exactly the expected routes (source status, job,
document, list), no more and no fewer; the other user got 403/404 on each per-document route
and an HTTP 200, well-formed list without the document; and anonymous got 401 on every one of
those routes. A list is well formed only when it is a list of objects that each carry a
non-empty `document_id`. An error or
malformed list can no longer count as isolation (unit-tested). The two controls are judged
by their own explicit observations. The stall control additionally needs HTTP 200 owner
status and job reads, a source that stayed in a pre-terminal state (`uploading`, `queued` or
`processing`) for the whole window, a job in `pending` or `queued` with no error, and the
same job id as the only entry of the Redis ingest queue, so a terminal `error` cannot pass
as a stall (unit-tested). Results are recorded as `control_expected_refusal_observed` and
`control_expected_stall_observed`; the run's own verdict for a control is fail by design.

## Queue modes (explicit rehearsal choices)

Each run exercises exactly one mode, chosen on the command line. None of them is a statement
of what production uses: production's `QUEUE_ENABLED` comes from the host env file, which was
not read.

- **Web thread:** `QUEUE_ENABLED=false`, no `REDIS_URL`.
- **RQ:** `QUEUE_ENABLED=true` for all roles, `REDIS_URL` pointing at a real `redis-server`
  (Redis 7.0.15, binary sha256 recorded in the JSON) that was already installed on the test
  machine. Nothing was downloaded for it. It was started for the run only, bound to the
  internal network's host-side address, with persistence off, and stopped at the end. The
  candidate image's own `rq` 1.16.2 and `redis` (redis-py) 5.3.1 are inside the
  `requirements.txt` ranges (`rq>=1.16,<2`, `redis>=5,<6`).
- **Redis unreachable (negative control):** `QUEUE_ENABLED=true`, `REDIS_URL` naming a host
  that does not exist on the network.
- **Redis reachable, no consumer (negative control):** as RQ mode, but no RQ consumer is
  started; the client waits 30 s.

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

## Guided readiness, checked separately (`guided_checks` in the same JSON)

Read from the test database, apart from the upload checks: one row in
`guided_mindmap_worker_heartbeats`, its worker id from the Guided worker (`mindmap-worker:`
prefix), the same worker at the first sample (after start) and the last (after the upload
finished), its heartbeat later at the last sample, and no row in `guided_mindmap_jobs`. All
five held. This is liveness of the Guided worker during the rehearsal, not a Guided Mind Map
job run.

## Result: RQ run (`evidence/upload-executor-rq-fd8ee088.json`) — PASS

- Same HTTP results as the web-thread run: register 201, anonymous upload 401, owner upload
  201; source `processing` then `ready` (`memory_tree_ready`, `can_query` true); job `done`,
  progress 100; document `completed` and in the owner's list; other user 404 and anonymous
  401 on every route.
- Executor: the web log has `queue enqueue_rq queue=ingest job_id=<id>` and no
  `enqueue_thread` line. The RQ consumer's log names the job; after the run the Redis
  `ingest` queue is empty, the job id is in RQ's finished registry for `ingest` and not in
  its failed registry. The Guided worker's log does not name the job.
- All three roles ran the recorded image id with no published ports. Nothing was left behind,
  and the Redis process was gone at the end.

## Control: Redis unreachable (`evidence/upload-executor-rq-no-consumer-fd8ee088.json`) — expected refusal observed

`QUEUE_ENABLED=true`, `REDIS_URL` pointing at a host that does not exist, no consumer. All six
control checks held: owner upload 503 with the app's "queue not ready" message and no source
id; exactly one `queue enqueue_failed_fail_closed queue=ingest …` event in the web log; no
`enqueue_thread`, no `enqueue_failed_fallback_thread`, no `enqueue_rq`. The upload did not fall
back to the web thread. Whether a document or job row was left behind was not checked. This
control covers an unreachable Redis only.

## Control: Redis reachable, no consumer (`evidence/upload-executor-rq-stalled-fd8ee088.json`) — expected stall observed

Same as the RQ run but with no RQ consumer. All nine control checks held: owner upload 201;
web log `queue enqueue_rq queue=ingest job_id=<id>`; no thread dispatch or fallback; owner
status and job reads HTTP 200; after 30 s the source had stayed `processing` throughout, the
job was `pending` at progress 0 with no error, and the Redis `ingest` queue held exactly one
entry, this job's id (ingest job id equals source id). So with the queue on and no consumer, an
accepted upload waits; it is not run elsewhere, and the owner sees it stay `processing`.

## Index evidence: `ready` did not prove queryability

The earlier runs left the index directory empty after `ready`. Each run now records, read-only
and outside the verdict (`index_evidence` in the JSON), what the ingest left behind and one
same-owner query. Both passing runs (web thread and RQ) show the same thing:

- **Mounted index root** (`/app/index`, bind-mounted from the run's data dir): no files.
- **Postgres `document_chunks` for the document:** 2 rows, `embedding_model` `FakeEmbeddings`,
  0 rows with an `embedding_id` (no vector id was assigned).
- **Executor log:** `[vector_store] Skipped append_to_index (CI mode)`.
- **Same-owner retrieval probe** (a query was made in each passing run): the owner's `POST /query` scoped to this one source returned
  202, and the job reached `done`, but the result held only an answer of 50 characters, with no
  citations or contexts and no trace of the source stem or of the document's unique marker.

Cause, from the code at `fd8ee088`: `BE/app/domains/vectorstore/store.py` skips every FAISS
write and load when `SKIP_MODEL_LOAD=1` and no FPT embedding is configured
(`_skip_faiss_in_ci`). `append_to_index` returns without writing, and the ingest graph then
still marks the source `ready` with `chunk_query: true` (`BE/app/graphs/ingest_graph.py`,
`memory_tree_node`). So in this fake-provider configuration `ready` and `can_query: true` are
reported although no vector index exists. A deterministic fake-provider retrieval with nonempty
indexed content is not possible here without changing application code or turning on a real
embedding provider, and neither was done. Nothing was changed to force a pass.

This is a limit of the evidence, not a proven production defect: production presumably runs
with a real embedding provider, which this rehearsal did not use. Whether a source can reach
`ready` with no vector written when the provider is missing in production is an open question
for Dot Business; the code path above suggests it can.

## What this shows and does not show

Shows, on integration `fd8ee088`, in an isolated sandbox, with synthetic data and fake
providers:

- With the queue off, an authenticated upload is run by a daemon thread in the web process,
  not by the Guided worker, and reaches a persisted terminal status that the owner can read
  through the app's own routes, while another user and anonymous are refused.
- With the queue on, a real Redis and one RQ consumer from the same image, the same upload is
  run by the consumer (not the web thread or the Guided worker), leaves the `ingest` queue and
  reaches the same terminal statuses.
- With the queue on and no reachable queue, the upload is refused with 503 (fail-closed).

Does not show:

- That the uploaded document is queryable. `ready` was reached with no vector index written and
  a same-owner query found nothing from the source (see "Index evidence").

- What production's queue mode is, or which executor production uses.
- That production runs an RQ consumer at all. `docker-compose.prod.yml` at `fd8ee088` defines
  no Redis and no RQ consumer; the RQ run here added both for the rehearsal. If production
  has `QUEUE_ENABLED=true`, this repository does not show where its consumer comes from.
- Anything about the Redis production would use; this was a local Redis 7.0.15 with no
  persistence.
- That a Guided Mind Map job completes. Only the Guided worker's heartbeat was checked; the
  guarded-entrypoint RG-01 container rehearsal was not re-run at `fd8ee088`.
- Anything about #341's over-budget behaviour; no over-budget case was run.
- Anything about the production incident, past uploads, release identity or rollback. The
  image is a locally adjusted build. Exact image and rollback qualification stay with Dot
  Business.
