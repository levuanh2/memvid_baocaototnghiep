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

The candidate stops; two copies of its data directory are read by the same commit, so every difference here would be a harness defect, not a version effect.

| Route | Gate off | Gate on |
| --- | --- | --- |
| login, documents, chunks, sections, library, summaries, stats | compatible | compatible |
| `/list-indexed`, `/mindmaps` (marker B present) | compatible | compatible |
| `/memory-tree-status` | compatible (200) | compatible (200) |
| query status and timeline (real question) | compatible | compatible |
| `/mindmaps/exports/<job>` | compatible | compatible |
| `/mindmaps/exports/<job>/download` (bearer) | compatible, PDF | compatible, PDF |
| seeded withheld result (marker W) | **violation**: W served | compatible: withheld |

Differences: none in either run. Inconclusive: none. The one violation is the known RG-11 finding: on this commit a stored result that must stay withheld is served when `RAG_EVIDENCE_GATE` is off (the code default). It is protected only with the gate on. Dot Business's disposition stands: do not enable the gate in production as a workaround.

## What this does not show

- No cross-version rollback: writer and reader are the same commit.
- No restore timing; no production RTO or RPO.
- The real-graph writer cannot build a mind map without an embedding model, so the export proof uses mock graphs.
- RG-01 (auth posture pinned by the activation and rollback health gate) is untouched here; Dot Business owns the two-role entry point work.

## Harness changes in this rehearsal

- `/list-indexed` returns `{"sources": [...]}`. The harness expected a list, so it never found a source; it now reads `sources`, and falls back to the owned document's `source_stem`.
- The export flow (`export_flow`) and the second-user and anonymous checks are new.
- The in-tree reader decodes bodies with replacement, so a PDF download no longer crashes the reader, and it records `is_pdf`.
- `--writer-graphs real|mock` selects the writer mode; the default stays `real`.
