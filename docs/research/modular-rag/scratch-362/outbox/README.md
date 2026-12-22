# #362 disposable PostgreSQL outbox acceptance

From the extracted folder on an isolated non-root Linux runner without credentials or egress, use existing Python 3.12, SQLAlchemy 2.1.10, psycopg 3.3.10 and trusted PostgreSQL 16 server binaries. No checkout, application configuration, DSN or broker required.

    sha256sum -c SHA256SUMS
    python -I -B offline.py
    python -I -B run.py --pg-bin /usr/lib/postgresql/16/bin

Require exit 0, status PASS, nine PASS values, distinct blocker and waiter, cleanup removed. Missing prerequisites exit 2 NOT RUN. Any missing receipt, failure or retained directory is no proof. Preserve packaged receipts and redirect replay output elsewhere. Local commands used ../.obs362env/bin/python. Offline uses in-memory SQLite with FK checks and the same SQL transactions except PostgreSQL row locks and contention. Empty private setup/cleanup and pinned session helper also checked.

## Pins and boundaries

GitHub read at e4932a1d9d9d8c19d3ab51389f7a96476a694f02 matched local git hash-object for BE/app/db/__init__.py ca440319a484264ef338d488d10ed419c87ea07c and BE/app/domains/documents/repository.py 536de1c434b8e95990059e93c52dc4beebb7bc94. Lines 148–159 of the former are embedded verbatim modulo indentation and checked offline. The latter's create lines 192–206 are mirrored via immediate SQL in the same session lifecycle with a minimal synthetic document. No application ORM writer invocation. Private Lab adapted from writerpg362/run.py SHA256 0cf6c8b81f169342cb6808e04a3472728e40cf41c99d74645e694974ace0119a. Uses a fresh initdb, private Unix socket, verified identity, no TCP, only fixture362 search path, harness-owned cleanup. Source witness mirrors experimental writer patch 4c7190bec17b0aeb8a85ee6b5f77d55203bc3c42af49ee32c79c1c20c908ee67 for READY input only.

## What the replay checks

A single transaction conditionally moves L/7 READY/G to L/8 BLOCKED/null, creates document D, random incarnation, server attempt key and intent. Compare every row before deliberate abort, after rollback and after success. Synthetic U, S, epoch 3 are trusted fixture inputs. Head-first cooperating writers serialize. Negative transactions isolate lineage, revision, cancellation and incarnation changes. Two independent PostgreSQL transactions must show a real pg_blocking_pids edge before the winner commits and the rival refuses. Audit contains one first claim. UNKNOWN is persisted and reread by a new session. A rolled-back alternative checks early delivery suppresses retry. Another changes only incarnation after dispatch and rejects delivery and retry. Retry advances the claim sequence, retains audit and rejects a late old holder. Separate worker deliveries transition PENDING to STARTED once. No network send or exactly-once broker guarantee.

## Still required

Protected here means an internal fixture binding with no client write interface. The cluster uses its fixture owner, so production grants, authentication, independent scope and epoch authorities, external lineage, atomic revocation and all-writer lock discipline are unproved. Actual document insert, invalidation, protected attempt and outbox must share one PostgreSQL transaction. Add authenticated incarnation/owner, corpus and object binding, explicit cancellation and reissue, durable lease expiry and reconciliation including crash before UNKNOWN, idempotent dispatch and worker effects, status projection, conditional terminal failure and publication safeguards. Existing SQLite jobs, thread and RQ cannot be assumed atomic with PostgreSQL. No serving or gate change.
