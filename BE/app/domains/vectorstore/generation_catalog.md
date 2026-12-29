# Local canonical artifact publication

Unwired design for #362, audited at `2284b19a00249dd97308b18136cfa3ab6df1f2ce`.
Paths below are relative to BE unless otherwise indicated.

## Supported boundary

`app/domains/vectorstore/generation_catalog.py` is a passive store. It accepts only
a validated in-process handoff from trusted maintenance code. Use a private, new directory outside INDEX_DIR and any
directory an existing restore or backup job replaces. The catalog requires
local SQLite locking and durable rollback journals on one host. No shared
network filesystem, asynchronous replica, cloud pointer or restore in place.
All participants must trust the local writer and catalog storage. File hashes
detect corruption and do not authenticate an untrusted producer.

1. Explicitly initialize once. Capture the head before obtaining a consistent
   source snapshot with an authoritative, strictly increasing positive revision.
   A failed initialization requires investigation. Never auto-create on open.
2. Explicitly call `scripts/stage_generation.py` function `stage` outside the app.
   It builds in a unique private directory and validates every input text, stem,
   position and float32 vector against the generated JSON and LC artifacts. The
   actual rebuild uses its origin and allowlist checks, local embedding identity
   and canonical staging validation. No Postgres reads or embedding-ID writes
   are requested. Empty and partially filtered snapshots are rejected. The
   catalog supports exactly index.faiss, index.pkl and index.json with inline
   text. It never imports existing artifacts or accepts chunks.sqlite.
3. Only a trusted operator holding a source revision fence may pass the
   resulting immutable handoff to `generation_catalog.publish`. The binding
   detects accidental substitution, not forgery. Never construct handoffs from
   requests, existing indexes, stored pickles or remote inputs. No app-side
   rebuild, model invocation or pickle loading is involved. BEGIN IMMEDIATE serializes cooperating processes. Recheck parent and
   revision, replace the singleton row, verify bytes and commit. Commit is
   the local visibility point. A single SELECT pins one immutable in-memory
   byte copy. Old copies stay valid as bytes only. No lease or authorization
   follows from possession. Full copies and hashing bound this to small
   artifacts within SQLite limits and available memory.
4. On conflict discard the candidate and reacquire inputs. On error or
   uncertain commit reopen and verify head against the authoritative source.
   Never assume a timed-out operation failed. The last committed row remains
   inspectable, with no promise it is still eligible for use. Restart uses
   SQLite recovery. Unknown schemas, missing files, failed checksums and lock
   failures propagate. Never select an older directory by scanning. Orphan
   build directories after process death require private cleanup while offline.
   Recovery from catalog loss requires a new root and a new source snapshot.
   Restoring an older catalog can replay an old head and is unsupported.

## Writer migration inventory

| Current writer | Source pins | Required transition before serving |
| --- | --- | --- |
| Ingest | app/graphs/ingest_graph.py 382–422, app/domains/vectorstore/dong_bo.py 274–305 | Existing process and conditional Redis locks serialize some writers. Establish a durable source revision covering the DB commit and all other writers before using this catalog. |
| Append, migration, removal, direct rebuild | app/domains/vectorstore/store.py 162–217, 575–622, 628–768, 858–896, 956–1117 and chunk_text_store.py 77–91 | Retire in-place writes and legacy fallback or keep these paths ineligible. SQLite text, vector files, metadata and docstore can move separately. |
| PostgreSQL rebuild and CLI | app/domains/vectorstore/rebuild.py 266–354, 394–459 and scripts/dung_lai_index_tu_postgres.py 100–114 | Current promotion moves individual files. Coordinate embedding-ID mappings and allowlist revisions with the authoritative snapshot. The staged catalog alone cannot update these. |
| Persistent publish, startup and refresh | app/domains/vectorstore/persistence.py 160–238, 343–418, 438–479, dong_bo.py 116–164 and app/main.py 2023 | Remote current.json has no shared compare-and-swap with this catalog. Require a common fenced authority and verified restore into a fresh generation. Never infer a pin from the local marker. |
| Soft and physical deletes, rollback | app/main.py 3401–3403, 3831–3833, 6071–6077, 7118–7124, 7288–7356 | Preserve epoch and authorization checks. Tombstone or block immediately, including last-document deletion, then publish a new source revision. Never reuse an old generation on rollback. |
| Offline recovery and other direct paths | repository scripts/restore.sh 55–99, BE/scripts/storage_backup.py 317 onward, BE/scripts/run_e2e_server.py 456 | Treat offline directory swaps and remote recovery as lineage changes. Isolate test-only direct appends. Do not attach a restored catalog as current. |

## Activation blocked

A zero-row source or last-document deletion must prevent all serving of the
previous generation immediately. An empty build is rejected here, leaving old
bytes for inspection only. No activation is permitted until a shared authoritative
empty state or tombstone, mandatory freshness checks and revocation handling
cover readers, cached answers and delayed deliveries. There is no fallback to
the last successful generation. A caller-provided revision alone cannot attest
authorization, completeness or freshness. This catalog cannot enforce a source
fence against independent writers.

## Remaining proof

This module cannot establish that a caller supplied all authoritative rows or
that a source revision stayed current. A delete, new document or allowlist
change can race the build without changing this local parent. A shared source
fence must cover all writers and serving processes, including the interval
between a change and publication. No adoption until that exists.

Readers must use one generation for LC, lexical text, metadata and ensemble
branches, excluding old path-keyed SQLite handles. Cache hits must retain
trusted original receipts. Bind the completed attempt to the source scope,
epoch and payload and recheck on graph completion, publication, resume, poll
and stream. Keep the existing strict gate for legacy, mixed, tree and unknown
paths. This patch changes no route, gate, feature flag or runtime wiring.
