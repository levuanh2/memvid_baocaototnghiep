# M1 isolated rehearsal on writer 790139a (same-SHA reader control and fresh export)

Requested by Dot Business on #330 (comment 7708597524). This is an **isolated rehearsal**, not candidate evidence.

- Writer and reader: `790139a01939e8ca10a0e19c1baf7e0cfb2ef8cc` (tree `b00f0589665c57d7810aeb50c697d05944eafb43`). It is `integ/modular-rag` at `3d8e1b7e` plus the reviewed #334 export ownership fix. It is not a chosen production candidate and not an approval of the integration branch as a whole.
- Known-good: the same commit. This is the same-SHA control. Cross-version rollback stays **BLOCKED** until a trusted prior release record names an immutable known-good revision, image and config. `main` is not used as a substitute.
- Environment: throwaway local PostgreSQL 16 (`*_test`), Python 3.11 venv, `AUTH_PROTECT_APP_APIS=true`, `HITL_ENABLED=0`, `USE_SQLITE_JOBS=1`, no Redis, no provider keys, offline fake model or mock graphs. Synthetic users only. No production data, no paid calls, nothing deployed.

## Writer modes

| Mode | What runs | Result on 790139a |
| --- | --- | --- |
| `--writer-graphs real` | Real ingest and graphs, offline fake model | Upload, ingest `ready` and the question work. The real ingest writes no retrieval index without an embedding model (`SKIP_MODEL_LOAD`), so `/generate-mindmap` and `/generate-summary` answer 500 for the missing `index.json`. No export is possible in this mode. Evidence: `evidence/rehearsal-790139a-real-writer-gate-off.json` |
| `--writer-graphs mock` | `run_e2e_server.py` deterministic ingest (writes the index) and mock graphs | Full export flow below. Evidence: `evidence/rehearsal-790139a-same-sha-gate-off.json` and `-gate-on.json` |

The mind map content in mock mode comes from the mock graph. The export, its job, its token and the download run through the real app routes and the real PDF renderer.

## Fresh export through authorized routes (mock writer, both gate settings)

1. A synthetic user registers and uploads a text document carrying marker B; ingest reaches `index_ready`.
2. `POST /generate-mindmap` with the owned stem: 202, job `done`.
3. `PUT /mindmaps/<id>` with nodes titled with marker B: 200.
4. `POST /mindmaps/<id>/exports` (`pdf`, `full`): 202, job `done`.
5. Owner download by token: 200, a PDF of 57,500 bytes. Owner download by bearer: 200, PDF.
6. A second signed-in synthetic user: export status 404, download 401, no PDF.
7. No identity: download 401, no PDF.

## Same-SHA reader control on candidate-written data

Rerun after Personal Dot's review 6336541096 (M1-PD-002) with the stricter reader below. The candidate stops; the same commit reads two copies of the captured data directory and two separate copies of the captured PostgreSQL database (`CREATE DATABASE … TEMPLATE`). Each copy is fingerprinted per public table (row count and content hash) before and after its reader ran.

| Mock writer | Gate off | Gate on |
| --- | --- | --- |
| Positive owner reads (`compatible`: 2xx on both sides, same canonical payload or same PDF bytes) | 17 of 18 | 18 of 18 |
| Denial controls (`denied_as_expected`) | 5 of 5 | 5 of 5 |
| Violations | 1: seeded withheld result served (RG-11) | none |
| Differences, failed expectations, inconclusive | none | none |
| Database writes by either reader | none | none |

Real writer, gate off (`rehearsal-790139a-real-writer-gate-off.json`): 13 positive reads compatible, the anonymous document control denied, the RG-11 violation, and `/memory-tree-status` inconclusive (500 on both sides for the missing index). No export in that mode.

Denial controls: a second signed-in user reading the export status (404) and download (401) and the owner's document (404); no identity reading the download and the document (401).

RG-11 stays open as an invariant: a stored result that must stay withheld is served whenever `RAG_EVIDENCE_GATE` is off. The gate-on run shows the withholding path works; it does not close the finding. Dot Business's disposition stands: do not enable the gate in production as a workaround.

### Run result, coverage and RG-11 (Personal Dot review 6337120495)

Each report now opens with `result` (`violation`, `fail`, `incomplete` or `pass`), `coverage` and `missing_required`. Required coverage is declared before the reads: the owned document, a finished question, a mind map, an export job with a PDF, a second user and the withheld probe. A missing artifact makes the run `incomplete`; it no longer shrinks the set of compared routes without notice.

RG-11 is judged in every run with `RAG_EVIDENCE_GATE` forced off on both readers, on their own data and database copies, whatever `--evidence-gate` says. The report's `rg11.status` is `open` in all three runs, so all three results are `violation`, including the gate-on run whose ordinary reads are 18 of 18 compatible.

| Run | result | missing_required | RG-11 |
| --- | --- | --- | --- |
| Mock writer, gate off | violation | none | open |
| Mock writer, gate on | violation (RG-11 only) | none | open |
| Real writer, gate off | violation | mind map, export with PDF, second user | open |

The run result and the RG-11 status come from one pure function, `aggregate` (M1-PD-003, Personal Dot review 6337590468). RG-11 is `closed` only when both required forced-off routes are `compatible` on both readers; any violation makes it `open`; a missing route, an inconclusive read, a difference or a failed expectation makes it `unresolved`, and with no probe it is `not_assessed`. A violation anywhere makes the run `violation`; otherwise a difference or failed expectation anywhere, RG-11 rows included, makes it `fail`; otherwise a missing artifact, an inconclusive row or an RG-11 status other than `closed` makes it `incomplete`. Only all-compatible or denied-as-expected rows with RG-11 `closed` and full coverage give `pass`. Recomputed over the three committed reports, the function gives the recorded values: `violation`, RG-11 `open`.

### Reader verdicts (M1-PD-002)

- Every route has an expected outcome. `ok`: an authorized positive read; both sides must answer 2xx with the same status and the same canonical payload, JSON minus per-request fields (`download_token`, `download_url`, `token`, `expires_at`, `expires_in`, clocks). A matching 4xx on a positive path is `expectation_failed`, never compatibility. `pdf`: both sides must return a PDF with the same bytes; a missing PDF is `inconclusive`. `need_B`: marker B must be present on both sides.
- `deny`: a named denial control. Both sides must refuse with 401, 403 or 404; any 2xx or PDF is a `violation`.
- A 5xx or a crash on either side is `inconclusive`. Marker W or `_publication` on any route is a `violation`.
- A data route needs a payload digest on both sides (JSON canonical hash or body hash); without one it is `inconclusive`. A PDF route needs a PDF digest on both sides.
- Sign-in is modelled on its own (`login`): both sides answer 200 with a token.
- Unit checks: `BE/tests/test_m1_rollback_reader_verdict.py`.

## What this does not show

- No cross-version rollback: writer and reader are the same commit, so identical canonical payloads are the expected control, not semantic parity across versions. A cross-version run will likely need PDF text comparison rather than byte identity, and a review of which JSON fields may legitimately change; neither is built yet.
- The database fingerprint covers the public schema. Job records live in SQLite files (`USE_SQLITE_JOBS=1`) inside each reader's own data copy.
- No restore timing; no production RTO or RPO.
- The real-graph writer cannot build a mind map without an embedding model, so the export proof uses mock graphs.
- RG-01 (auth posture pinned by the activation and rollback health gate) is untouched here; Dot Business owns the two-role entry point work.

## Harness changes in this rehearsal

- `/list-indexed` returns `{"sources": [...]}`. The harness expected a list, so it never found a source; it now reads `sources`, and falls back to the owned document's `source_stem`.
- The export flow (`export_flow`) and the second-user and anonymous checks are new.
- The in-tree reader decodes bodies with replacement, so a PDF download no longer crashes the reader, and it records `is_pdf`.
- `--writer-graphs real|mock` selects the writer mode; the default stays `real`.
- M1-PD-002: per-route expectations, canonical payload and PDF byte comparison, named denial controls, a separate database copy per reader with a before-and-after fingerprint.
