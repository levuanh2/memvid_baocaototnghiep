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

## Part 2: reader check (ready, harness-validated)

```bash
# as a non-root user, inside the backend virtual environment
python BE/scripts/m1_rollback_reader.py --candidate <CANDIDATE_SHA> --known-good <KNOWN_GOOD_SHA> \
  --out docs/release/m1/ROLLBACK-READER-<short>.json            # add HITL_ENABLED=0 to match prod if HITL is off there
```

1. A throwaway local PostgreSQL cluster (`initdb`, loopback, `m1_rollback_test`), migrated
   with the candidate's Alembic head; one detached `git worktree` per ref.
2. Candidate: `BE/scripts/run_e2e_server.py` with `E2E_REAL_GRAPHS=1` (offline fake model,
   its own loopback `*_test` guard), `AUTH_PROTECT_APP_APIS=true`, `USE_SQLITE_JOBS=1`.
   A synthetic user registers, uploads a text document carrying marker B, waits for ingest,
   asks one question and requests a summary. The server is stopped.
3. The data directory is copied twice and never edited. The candidate's own code reads
   copy 1 (control); the known-good code reads copy 2. Both use the Flask test client and
   sign in through `/auth/login`; no model, no network.
4. The JSON report lists each route's status for both readers, whether B is present,
   and whether `_publication` reaches the response; `differences` names every route where
   the known-good read is not the same as the control.
5. Nothing is deleted to get a pass. An incompatibility becomes either a backward-compatible
   fix proposal or a release-specific rollback plan.

`ROLLBACK-READER-HARNESS-VALIDATION.md` is the tool check on `main` vs `integ` and lists
what the offline mode does not cover (vector index, Memory Tree, published answers).

## Reader verdicts and options (added 2026-12-14)

- Every route gets a verdict: `compatible` (both 2xx, same), `difference`, `inconclusive` (a 5xx or a crash on either side, even when both match), or `violation` (marker W or `_publication` reached a response).
- Verdicts follow an expected outcome per route (M1-PD-002): `compatible`, `denied_as_expected`, `difference`, `expectation_failed`, `inconclusive`, `violation`. Details in `REHEARSAL-790139a.md`. Each reader gets its own copy of the captured database and data directory.
- `--writer-graphs real|mock` picks the candidate writer: real graphs with the offline fake model (default), or `run_e2e_server.py` mocks, which write the index and so allow a mind map and a PDF export.
- `--evidence-gate on|off` sets `RAG_EVIDENCE_GATE` for the writer and both readers. Run both for a release, because the candidate's withholding depends on it (RG-11).
- The withheld-publication probe is seeded through the candidate's own `jobs_store` and labelled as seeded in `write_facts.withheld_probe`.
