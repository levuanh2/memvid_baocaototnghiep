# M1 locked-image acceptance at `f0595eee` (#345 lock), thread and RQ modes

Status: **both lanes PASS with `RAG_EVIDENCE_GATE` on and off, on one unmodified build of the
locked recipe; Guided worker readiness PASS; RQ queue mode PASS with its two controls.**
Isolated cloud test machine, synthetic data, fake chat model, local MiniLM. This is the redacted
receipt for the runs reported in #330 comments 7870352092 (locked-image run cleared in
7861199149) and 7872503177 (owner-requested RQ follow-up). It is separate from the
adjusted-image receipt `SAME-IMAGE-ACCEPTANCE-261cae80.md`. Not release proof, not a qualified
fallback. M1 stays BLOCKED and production stays NO-GO.

Machine-readable receipts: `evidence/locked-image-acceptance-f0595eee.json` (thread mode,
worker readiness, restore and old reader) and `evidence/locked-image-rq-f0595eee.json` (RQ).
Every digest and result below is taken from them.

## Identities

| Item | Value |
|---|---|
| Locked composition | `f0595eee3fc122eb717f984d958b360f81677444`, tree `07af8623…` = tree of `48d9a7c`; diff from `261cae80` is exactly `BE/Dockerfile`, both lock files and `BE/tests/test_release_version_lock.py` |
| Build | unmodified recipe, built once; only the predefined proxy build args passed; no file changed, no CA or secret mounted; `pip check` clean |
| Candidate image | `sha256:71767484ecfee3ff37eadf6e936b41ac9935c6fd36e5b955b110fec298d26d25`, linux/amd64 |
| Installed set | equal to `BE/requirements.lock.txt`; 0 version differences from the reviewed CI list |
| Old reader | `sha256:ba813b83…64391`, the same source rebuild of `dd3427e1` as in the adjusted-image receipt, not the EC2 pair and not a locked build |
| Postgres / Redis | `postgres:17` `sha256:2c8b5bd9…a233a49` (17.12); `redis:7.4` `sha256:19f8c410…10669` (7.4.12, persistence off) |

The candidate image ID was used for every candidate role and stage (web, Guided worker, RQ
consumer, restore) with no rebuild. Recipe file digests, harness digests and input digests are
in the receipts.

## Thread mode (queue off), gate on and off

- Lane 1: three uploads per arm, each counted ready only after its own ingest job reached
  `done`, with strictly later fresh source ready and document completed. No ready was seen
  before a terminal record. Every returned hit joins to the persisted chunk, embedding ID,
  `index.json` text hash and FAISS ID map: 16 per arm across both lanes (4 initial, 4 after
  restore before any write, 1 after the post-restore write, 7 on the old reader). Other user
  404, anonymous and invalid token 401. Vector self-search and scoped vector-only probes are
  recorded apart from the HTTP responses.
- Lane 2: capture with writers stopped, restore into fresh stores with a new `AUTH_SECRET`,
  zero mutating calls before the reads, pre-capture chunks and index file hashes identical; the
  candidate then writes document B, and the old reader on the same stores reports
  `alembic current` at head and reads A and B bound.

## Guided worker readiness

`PROCESS_ROLE=mindmap-worker`, `python -m app.jobs.guided_worker`, same image and stores, TTL
10 s: the heartbeat row kept refreshing, the web-role view reported the worker healthy, SIGTERM
exited 0, and 12 s after stop the same check reported unhealthy. No Guided job was claimed; this
worker is not the ingest executor.

## RQ queue mode, gate on and off

- Web role with `QUEUE_ENABLED=true` and an RQ consumer (`python -m app.jobs.worker`) from the
  same image, Redis and Postgres in one `--network none` namespace.
- Consumer present: every upload logged `enqueue_rq` (no thread fallback); same lane-1 verdict,
  15/15 checks per arm.
- No consumer: for 30 s the new upload's job stayed `pending` and its source `processing`, and
  its job ID was the only entry of the ingest queue.
- Consumer back: the same job reached `done` in about 6-7 s, fresh reads showed ready and
  completed, the queue was empty and the document was in the FAISS ID map.
- Redis unreachable: upload refused with 503 and no document ID, logged
  `enqueue_failed_fail_closed`. Observation: a `documents` row with status `failed` and 0 chunks
  remains (listing taken in the gate-off arm only). Not investigated.

## Limits

- Fake chat model (`E2E_FAKE_LLM=1`, marker set by this harness) and local MiniLM mounted
  read-only (not baked in the locked image; late chunking off): pipeline and gating only, not
  LLM output or the production embedding model.
- Not tested: Guided job execution; several consumers, a consumer crash mid-job, retries and
  job timeouts; Redis persistence or restart; restore and old-reader lanes under RQ; the EC2
  pair; RG-07/RG-11 (search routes do not read the gate); auth off; RTO/RPO, cross-host
  restore, drain and version overlap; an independent rebuild comparison.
- Execution is contributor-reported. The receipts let a reviewer check record consistency, not
  replay the runs.

Withheld: dumps, tars, image files, raw logs, client transcripts, synthetic document texts,
credentials, tokens and secrets. Zero API spend, nothing run on EC2.
