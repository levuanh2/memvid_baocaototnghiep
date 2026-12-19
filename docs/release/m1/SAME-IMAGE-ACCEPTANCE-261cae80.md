# M1 same-image acceptance and code-only rollback rehearsal at `261cae80`

Status: **both lanes PASS in both arms (`RAG_EVIDENCE_GATE` on and off), on one locally adjusted
build, isolated cloud test machine, synthetic data, fake chat model.** This is the redacted
receipt for the run reported in #330 comment 7849271782, published under the owner approval in
comment 7861099190 and following Personal Dot review 6416036105. It is not release proof, not a
qualified fallback and not the locked-image run cleared in comment 7861199149 (that run is
separate and is not part of this record). M1 stays BLOCKED and production stays NO-GO.

Machine-readable receipt: `evidence/same-image-acceptance-261cae80.json`. Every digest and
result below is taken from it.

## Identities

| Item | Value |
|---|---|
| Candidate source | `261cae80113f46e0c5419900fea1bb750e8bcf50` (BE identical to `c454650`; provisional, M1-A1 not selected) |
| Candidate image | `sha256:beef3aead40b22d63c03ef0e1bb1e4b4cbfd4255c9a4158d48fd2966fc543d09`, linux/amd64 |
| Old reader source | `dd3427e120c80552851236fbe23e99a039761371`, rebuilt from source here, not the EC2 pair |
| Old reader image | `sha256:ba813b831f04abf4e5721f5d75ab4f1fa2ad952fe78760df6a8090fad7a64391`, linux/amd64 |
| Postgres | `postgres:17` `sha256:2c8b5bd9…a233a49`, server and `pg_dump` 17.12 |
| Base and frontend (both images) | `python:3.11-slim` linux/amd64 `sha256:70328419…a4a8a34`; `docker/dockerfile:1` `sha256:572cebbc…6f19183` |
| Stock `BE/Dockerfile` (same at both sources) | `f58c6464…bbca0` |
| `BE/requirements.txt` (same at both sources) | `fe850a05…739f9` |
| Adjusted build file | `94809130…7ca1b5`: this PR's `packaging/Dockerfile.local-adjusted` with only its "Derived from" comment line changed |
| Adjustment diff vs stock at `261cae80` | `82e6277a…08b5d5` |

The candidate image ID was used for every candidate stage with no rebuild. The JSON receipt
holds full digests, the harness file digests, each arm's input digest and the embedding model
revision and file digest.

## Lane 1: upload, then authorized indexed read, same image

- Auth on, web role, thread executor, queue off, `--network none`. Two synthetic users, three
  synthetic documents.
- Readiness: for each document the matching ingest job (job id equals document id) reached
  `done`; only after that terminal record did fresh reads show `/sources/<id>/status` ready
  with `can_query` and `/api/documents/<id>` completed with `ingest_status` ready.
- Authorized retrieval: each returned hit's document ID, chunk ID and text SHA-256 join to the
  persisted chunk row, its `embedding_id`, `index.json` and the FAISS ID map. All returned hits
  joined: 16 per arm across both lanes (4 initial, 4 after restore before any write, 1 after
  the post-restore write, 7 on the old reader), not 16 in this lane alone (Personal Dot review
  6423235684). Other user's document 404, anonymous and invalid token 401.
- Vector control, reported apart from the HTTP responses: each chunk's own text searches to its
  own FAISS ID at L2 0.0, and scoped vector-only probes return only the scoped document.
- Synthetic controls ran before Docker and behaved as designed (stale `index_ready` before
  `done`, ready seen only before `done`, errored or foreign job, echo-only marker, wrong hash,
  unindexed or empty hits all fail; a complete record passes).

## Lane 2: restore before write, then old reader after write

- Capture with writers stopped: `pg_dump -Fc` and a tar of the data volume. Digests in the
  receipt; the files themselves are not published.
- Restore into a fresh Postgres and fresh volume, candidate image, new `AUTH_SECRET`. Before
  any mutating call (0 recorded), the pre-capture chunks for both users read back identical
  (chunk, document, embedding ID, text hash, owner) and `index.faiss` and `index.json` keep their
  pre-capture hashes. Authorized reads, 404 and 401 as in lane 1.
- The candidate writes document B and stops.
- The old reader on the same stores: `alembic current` is `20261208_v7_preferences (head)`,
  store hashes equal the post-write state, logins succeed, documents A and B are read bound,
  with the same 404 and 401 refusals. The old reader ran without the fake chat model.

## Observation

In the gate-off arm, the post-restore document reported source status ready at one poll before
its ingest job's terminal record. The harness did not count it; fresh reads after `done`
confirmed readiness. Recorded, not investigated.

## Limits

- Locally adjusted build, not the release recipe and not the #345 lock. Against the reviewed
  CI list `evidence/ci-stock-build-fd8ee088-installed.txt` the image has 12 version
  differences (listed in the receipt), because stock requirements are unpinned.
- Fake chat model (`E2E_FAKE_LLM=1`; the `E2E_PROCESS` marker was set by this harness, not by
  `scripts/run_e2e_server.py`). This shows the ingest pipeline completes and readiness gating
  holds, not LLM output. Embeddings are local MiniLM, not the production model.
- Web role and thread executor only. Worker role, queue modes and separate executors not tested.
- Search routes do not read `RAG_EVIDENCE_GATE`, so the two arms only show the gate does not
  break these reads. RG-07 and RG-11 stay separate.
- Same-host restore. No RTO, RPO, cross-host restore, version overlap or in-flight jobs. No
  auth-off test.

Withheld: dump, tar and image files, raw logs, client transcripts, synthetic document texts,
credentials, tokens and secrets. Zero API spend, nothing run on EC2.
