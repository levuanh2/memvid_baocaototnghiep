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

Differences between the two readers: run 1 none, run 2 none.

## What this run does not cover

- The offline mode skips the vector store (`[vector_store] Skipped append_to_index (CI mode)`): no `index.faiss`, `index.json`, `chunks.sqlite` or Memory Tree was written, so those formats are covered by the static report only, and `/memory-tree-status` is 500 on both sides for the missing `index.json`.
- Without retrieval the answer is the fixed not-found outcome, stored without `_publication`; RG-07 (published or withheld answers read raw by the older egress) is therefore from code reading, not from this run.
- Summaries and mind maps were not generated (the summary step found no indexed name in offline mode).
- Closing those gaps needs a local embedding model in the harness; until then the candidate-specific run reports the same limits.
