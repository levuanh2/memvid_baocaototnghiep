# StudyMap #362 isolated PostgreSQL runner

App reference 8fb3043fe0344661b7a251c86e7644dc7ac5431a. Scratch only.
No app import, migration, CI change, hosted connection, DSN, provider or user data.

## Run

Use an already provisioned, isolated Linux runner with network egress disabled,
a dedicated non-root account, Python 3.10+ with psycopg 3, trusted matching
PostgreSQL 16+ binaries (postgres, initdb, pg_dump, pg_restore) and standard
server support files. The only argument is their absolute directory. Never
pass a user-supplied executable directory. Working storage is a new private
directory in /tmp. No existing data directory is accepted.

    python3 -I -B offline_checks.py
    python3 -I -B acceptance.py --pg-bin /usr/lib/postgresql/16/bin > run.json

Capture the second command's exit code immediately. Exit 0 requires all 12
checks PASS and successful cleanup. Exit 1 means failure, including an incomplete
run. Exit 2 means NOT RUN for unmet prerequisites. Invalid arguments also exit
2 with usage text on stderr. Treat interruption, a malformed receipt or missing
output as inconclusive, never success. The enclosed receipt.json is the local
NOT RUN result. offline.log covers harness behavior only. No SQL was executed
on this cloud image. Python syntax and Python control paths were tested.
SQL syntax, driver behavior, startup and server recovery remain unverified.

## Safety and boundaries

The process strips inherited PG settings, uses only explicit private Unix
socket directories and empty listen_addresses, verifies current_user, data
directory, isolation and Unix transport before use. Local trust is restricted
to an isolated same-UID fixture. Host connections are rejected. No SQL file,
archive, hostname, database credentials or restore destination is accepted.
The harness uses the synthetic fixture362 schema in two newly initialized
clusters. pg_dump creates its own custom archive and pg_restore loads only
that archive in a single transaction. The destination system identifier
must differ. Only fixture-owned child process handles are signalled.
Temporary directory identity is checked before symlink-safe removal.
If shutdown is uncertain, retain the scratch directory for runner disposal.
Use ephemeral runner teardown as the final safety net for kill -9 or power loss.
No install commands or service management are included.

## Receipt semantics

JSON includes ref, status, cleanup, checks, restore, scope_epoch,
lineage_authority and runtime_integration. A real run adds driver, server
versions and dump_bytes. The first two connections use READ COMMITTED.
A forced rollback must restore both state and data. A second writer must
appear in pg_blocking_pids with the first backend as blocker before the first
transaction commits. The waiting compare-and-swap must affect zero rows.
No timing delay substitutes for that barrier. A superseded activation fails,
then a current activation succeeds once. Cascade deletion and EMPTY become
visible together. The pre-delete dump intentionally includes an older READY
row. The independent, in-process mock control plane denies the restored
state, supplies a new lineage, reconciles the deletion, then allows a new
synthetic generation. Reusing the numeric revision and artifact label cannot
revive the old proof. Authorization and Redis epoch are mocked separately.

Even a PASS would cover this synthetic protocol only. It would not certify
application writers, real scope or Redis behavior, durable external quarantine,
production restore, PostgreSQL trigger coverage or safe delivery integration.

## Exact source checks

The same SELECT obtains head, counts, sorted document IDs and every ordered
chunk triple (chunk ID, parent document ID, body). Each state requires the
independently specified complete fixture, including empty sets, the rolled-back
original and the pre-delete source restored from the dump. The later replacement
uses new IDs and new text. The six-field proof comparison stays separate so
changed source content cannot mask a missing lineage check. The offline checker
exercises the Python row validator with equal counts and altered document IDs,
chunk IDs, parent assignments and text. It does not execute PostgreSQL.
