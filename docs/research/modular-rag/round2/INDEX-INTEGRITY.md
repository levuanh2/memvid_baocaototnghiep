# Round 2 — Index integrity audit (read-only)

Date: 2026-12-11. Probes: `docker exec -i memvid_backend python -` on EC2. Files were opened read-only (FAISS `read_index`, JSON load, SQLite `mode=ro`), and only counts, ids, sizes and mtimes were printed. Nothing was rebuilt, rewritten or deleted. The FAISS and JSON reads wrote nothing. The SQLite reads in the same probe used `mode=ro` without `immutable=1` and created WAL-index sidecars in the container, not on the index files (see CHECKPOINT-LIFECYCLE.md, "Correction").

## IDX-06: "460 metadata vs 459 vectors" was a counting error

| Artifact | Value |
|---|---|
| `/app/index/index.faiss` | `IndexFlatL2`, d = 1024, **ntotal = 459**, mtime 2026-11-02 06:55:22 UTC |
| `/app/index/index.json` | **460 top-level keys = 459 numeric chunk ids + `__meta__`**; `__meta__.num_chunks = 459`; mtime 2026-11-02 06:55:22 UTC (same as the Round 1 snapshot) |
| Chunk ids | 0–458, contiguous; no id ≥ ntotal; FAISS has no id map (row = id) |
| Chunk texts | 0 empty |
| Source stems | 118 |
| Index identity (`__meta__`) | `fpt` / `Vietnamese_Embedding` / `api_pooled`: a full identity triple, so the chunk index is verifiable |

**Verdict:** the chunk index is consistent. Round 1 counted the top-level keys of `index.json`, which include `__meta__`. The file has not changed since that snapshot. **IDX-06 is withdrawn**, and the BM25 and FAISS channels see the same 459 chunks. Round 1 docs (03, 05, 00) should carry a correction note when #284 is next edited.

## Memory Tree index (IDX-07 context)

| Artifact | Value |
|---|---|
| `/app/memory/memory_index.faiss` | ntotal = 232, d = 1024, mtime 2026-11-02 06:55:54 UTC |
| `/app/memory/memory_index.json` | 232 nodes, `dim = 1024`, label `sentence-transformers/all-MiniLM-L6-v2`, **no `embedding_identity`** |

The label is wrong: the vectors are 1024-d, and MiniLM produces 384-d. With PR-1a this index loads with status `unknown` and the old label comparison, so production behaviour is unchanged. Relabelling is owner decision O1. Nothing was relabelled from dimension alone.

## RET-01: scoped retrieval versus an oracle

Code (`BE/app/domains/retrieval/hybrid.py`, FAISS branch):
1. `fetch_k = max(30, top_k * 5)` nearest neighbours are taken from the **whole** corpus;
2. only then are they filtered to the selected sources.

An oracle scoped retrieval would search only the allowed chunks.

On production data the global fetch is 30 of 459 chunks (6.5 %). A selected document whose chunks all rank below the global top 30 gets **zero** FAISS candidates, and that is likely for documents with few chunks among 118 sources. The hybrid result then comes from BM25 alone (BM25 is pre-filtered by scope), with no warning. Recall@k against the oracle therefore drops for exactly the documents a user selected explicitly.

The same defect was fixed for Memory Tree in audit round 8 with `_be_rong_tim`, which sizes the search by the allowed fraction. The chunk FAISS path did not get that fix.

| Item | Status |
|---|---|
| Defect confirmed in code | yes |
| Production impact measured | **no**. It needs real queries; `node_logs` holds no graph runs since 2026-12-07 (OBSERVABILITY §5) |
| Fix | **Round 3** (not a Round 2 bug-fix PR): size `fetch_k` by the allowed fraction as `_be_rong_tim` does, or search an allowed-id subset. Acceptance test: 1 chunk of doc A versus 40 closer chunks of doc B; a query scoped to A must return A's chunk (oracle recall = 1). It fails on `dd3427e1` |

## Reproduce

The probe scripts live in the session scratchpad and are not committed, because they target production paths. Their logic:
- for each artifact, `os.stat` gives the mtime;
- `faiss.read_index` gives `ntotal` and `d`;
- `json.load` counts numeric keys versus `__meta__`;
- `sqlite3.connect("file:…?mode=ro", uri=True)` gives the SQLite counts.
