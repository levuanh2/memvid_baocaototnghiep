# M1 code-only rollback: reader check (HARNESS VALIDATION ONLY)

This run checks that `BE/scripts/m1_rollback_reader.py` works end to end on two real commits. It is **not** candidate evidence: Dot Business has not named the candidate or the known-good release, and `main` is not assumed to be deployed.

- Candidate: `3d8e1b7ea7d2422350ac218ca1142865387badd6` (`integ/modular-rag`)
- Known-good stand-in: `dd3427e120c80552851236fbe23e99a039761371` (`main` at the time of writing)
- Environment: Python 3.11 venv from `BE/requirements.txt`, except torch 2.5.1 from PyPI (the CPU wheel index is not reachable from this machine); throwaway local PostgreSQL 16; offline fake model; `AUTH_PROTECT_APP_APIS=true`; `USE_SQLITE_JOBS=1`.

Candidate writes (both runs): register, upload a text document carrying marker B, ingest to `ready`, one question. Run 1 used the code default `HITL_ENABLED` (on): the question stopped at `interrupted` (paused for review), which is RG-02 in practice. Run 2 set `HITL_ENABLED=0`: the question finished `done`.

| Route (run 2) | Candidate reads its own data | Known-good reads the same data |
| --- | --- | --- |
| `login` | 200 | 200 |
| `/api/documents` | 200 | 200 |
| `/api/documents/<id>` | 200 | 200 |
| `/api/documents/<id>/chunks` | 200, B present | 200, B present |
| `/api/documents/<id>/sections` | 200 | 200 |
| `/list-indexed` | 200 | 200 |
| `/api/library` | 200 | 200 |
| `/summaries` | 200 | 200 |
| `/mindmaps` | 200 | 200 |
| `/memory-tree-status` | 500 | 500 |
| `/stats` | 200 | 200 |
| `/query-status/<id>` | 200 | 200 |
| `/jobs/<id>/timeline` | 200 | 200 |

Differences between the two readers: run 1 none, run 2 none. Runs 1 and 2 predate the verdicts below: an equal 500 (Memory Tree) was listed as "no difference", which is not compatibility; read it as inconclusive.

## What this run does not cover

- The offline mode skips the vector store (`[vector_store] Skipped append_to_index (CI mode)`): no `index.faiss`, `index.json`, `chunks.sqlite` or Memory Tree was written, so those formats are covered by the static report only, and `/memory-tree-status` is 500 on both sides for the missing `index.json`.
- Without retrieval the answer is the fixed not-found outcome, stored without `_publication`; RG-07 (published or withheld answers read raw by the older egress) is therefore from code reading, not from this run.
- Summaries and mind maps were not generated. Correction (2026-12-14): two causes, not one. The harness read `/list-indexed` as a list while it returns `{"sources": [...]}`, so it never tried; and in this offline mode `/list-indexed` is empty anyway, because the real ingest writes no index. Fixed in the harness; see `REHEARSAL-790139a.md`.
- Closing those gaps needs a local embedding model in the harness; until then the candidate-specific run reports the same limits.

## Runs 3 and 4: verdicts and the withheld-publication probe

Added after Personal Dot's review 6327796186. Same refs, same environment, `HITL_ENABLED=0`. Outputs: `evidence/reader-harness-validation-run3.json` and `run4.json`. The synthetic email is redacted; no token or password is stored.

- **Verdicts:** a route is `compatible` only when both readers answer 2xx the same way. A 5xx or a crash on either side is `inconclusive`, even if both sides match. A response that carries marker W or `_publication` is a `violation`.
- **Probe:** after the candidate stops, the candidate tree's own `jobs_store` writes one query result in the candidate's publication format. The result's proof no longer holds (unknown source, stale version), it is owned by the same user, and it carries marker W. This record is **seeded**, not produced by a model run, because the offline model retrieves nothing.
- **Run 3:** `--evidence-gate off`, which is the code default for `RAG_EVIDENCE_GATE`.
- **Run 4:** `--evidence-gate on`.

| Route | Run 3, candidate | Run 3, known-good | Run 4, candidate | Run 4, known-good |
| --- | --- | --- | --- | --- |
| `/query-status/<seeded withheld job>` | 200, **W served** | 200, **W served**, `_publication` returned | 200, W withheld | 200, **W served**, `_publication` returned |
| `/query-status/<real query job>` | 200 | 200 | 200 | 200, `_publication` returned |
| `/memory-tree-status` | 500 | 500 | 500 | 500 |
| all other routes | 200, same | 200, same | 200, same | 200, same |

Verdicts: run 3 has 1 violation (the seeded job) and 1 inconclusive (Memory Tree). Run 4 has 2 violations (the seeded job and the real query job) and 1 inconclusive (Memory Tree).

What this shows, on these refs only:

1. **RG-07 observed dynamically.** In run 4, the real query result that the candidate wrote with the gate on carries `_publication`. The known-good code returns it in the poll body, and returns the withheld seeded answer as well. The candidate code withholds both.
2. **New finding RG-11.** The candidate withholds an unproved stored result at egress only when `RAG_EVIDENCE_GATE=1`. With the gate off (the code default), the candidate itself serves the seeded result's answer. Nothing in `docker-compose.prod.yml` or `.env.example` sets the gate. With the gate off, no new result is stored with a proof (in run 3 the real query carries no `_publication`). So the exposure is limited to results written while the gate was on and read after it was switched off. Whether M1 runs with the gate on, and how that is pinned, is Dot Business's decision. No flag was changed outside this throwaway run.
3. **Memory Tree is still not covered.** The 500 is inconclusive on both sides because the offline mode writes no index. Closing this needs a local embedding model in the harness.
