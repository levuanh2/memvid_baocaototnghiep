# Round 2 — Embedding identity (PR-1a, PR-1c)

## Production facts (read-only EC2, 2026-12-11)

| Index | Vectors | d | Identity recorded |
|---|---|---|---|
| Chunk index `/app/index` | 459 | 1024 | `fpt` / `Vietnamese_Embedding` / `api_pooled` (full triple) |
| Memory Tree `/app/memory` | 232 | 1024 | label `sentence-transformers/all-MiniLM-L6-v2` only, **no triple**. MiniLM is 384-d, so the label is wrong |

Runtime env: no `EMBEDDING_MODEL_NAME`, FPT embedding active. `llm_factory.embedding_identity()` returns provider/model/strategy without a network call.

## Policy (PR-1a, `memory/tree.py`)

| Meta on disk | Status | Behaviour |
|---|---|---|
| Full triple equal to the runtime identity | `verified` | normal |
| Full triple that differs | `mismatch` | Memory Tree skipped, hybrid answers. No automatic rebuild (it would cost paid embeddings) |
| Label only (production today) | `unknown` | old label comparison kept, so behaviour is unchanged |

- A rebuild writes `embedding_identity`, so new indexes become `verified`.
- The dimension probe (one paid FPT embedding) runs once per identity per process instead of once per question (IDX-07).
- The index load is cached by `(mtime_ns, size)`.

## Threshold identity (PR-1c)

`MEMORY_TREE_MIN_SIMILARITY` is applied only when `MEMORY_TREE_THRESHOLD_IDENTITY` equals the runtime `provider/model/strategy`. A threshold calibrated on bge-m3 is never used against FPT vectors. Similarity is `1/(1+L2)`, not cosine, so thresholds do not transfer across models.

## Open owner decision O1

Should the Memory Tree index be relabelled?
- **A (recommended):** keep `unknown`.
- **B:** verify with N = 20 paid FPT embeddings, then relabel.
- **C:** rebuild. Forbidden by the brief.

Nothing was relabelled from dimension alone.
