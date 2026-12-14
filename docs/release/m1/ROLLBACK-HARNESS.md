# M1 code-only rollback harness

Code-only rollback is separate from restore: the data stays as the candidate left it, and
only the code goes back. Dot Business owns the choice of both refs. Neither `main` nor any
ledger entry is assumed to be the deployed known-good release.

## Part 1: static report (ready)

```bash
python BE/scripts/m1_rollback_compat.py --candidate <CANDIDATE_SHA> --known-good <KNOWN_GOOD_SHA> \
  --out docs/release/m1/ROLLBACK-COMPAT-<short>.md
```

Git objects only. Lists Alembic revisions only in the candidate, changes to requirements,
Dockerfile, prod compose, deploy and rollback scripts, local-store DDL, on-disk artifact
names and cache/contract constants. `ROLLBACK-COMPAT-HARNESS-VALIDATION.md` is a tool
check on `main` `dd3427e` vs `integ` `3d8e1b7e`, labelled as such; it is not candidate
evidence. It already shows one real limitation, RG-07 (`_publication` results read raw
by the older egress).

## Part 2: reader check (procedure; runs when both refs are supplied)

1. Two `git worktree`s at the exact refs; one disposable loopback `*_test` Postgres
   (`initdb` in a temp dir, as in `BE/tests/_m1_release.py`), migrated with the
   candidate's `scripts.run_migrations`; one empty temp data directory.
2. Candidate: start `BE/scripts/run_e2e_server.py` with `E2E_REAL_GRAPHS=1` (offline fake
   model, loopback test database only) and `AUTH_PROTECT_APP_APIS=true`. As a synthetic
   user: upload a small text document, wait for ingest, ask one question, poll to done,
   generate a summary and a mind map. Each carries marker B. Stop the server.
3. Known-good: in its worktree, open the same data directory and database with the
   pytest-style Flask test client (no model, no network), sign a token for the same user,
   and read B through `/api/documents`, `/query-status/<job>`, `/conversations/<id>/messages`,
   `/chunk-text/<id>`, `/memory-tree/<stem>`, `/summaries`, `/mindmaps`, `/list-indexed`.
4. Record every 5xx, every exception from a format, schema, checkpoint or cache change, and
   every field the old code shows that the candidate withheld (RG-07 class).
5. Never delete or rewrite data to get a pass. An incompatibility becomes either a
   backward-compatible fix proposal or a release-specific rollback plan.

The candidate step needs the backend packages installed in an isolated environment; until
that is approved the reader check runs only where CI already provides them.
