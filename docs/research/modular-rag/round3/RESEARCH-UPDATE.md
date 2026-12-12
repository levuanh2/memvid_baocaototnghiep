# Round 3 research update (narrow topics, for Round 4 decisions)

- Branch: `docs/mr-r3-calibration-research`, base `integ/modular-rag` at `159626749ea9a9c282d928b5e6b330b92a60339a`.
- Date: 2026-12-12. Author: Claude (helper agent). Scope set by the Round 3 brief: scoped/filtered vector
  search, non-LLM evidence and citation checks, answer-cache consistency, similarity-threshold
  calibration. GraphRAG and agentic/multi-agent RAG are out of scope and not covered.
- Method: web search, then the primary page (paper abstract page or PDF, official spec, vendor
  docs). All pages accessed 2026-12-12 through the fetch tool. Several answers were served from
  the tool's stored copy; the copy date is given where the tool reported one. "Not verified" means
  the claim was not read in the primary text in this session.
- Reference numbers continue `REFERENCES.md` (`[39]`–`[54]`).
- No code, benchmark or measurement in this document. It changes nothing in production.

## 1. Scoped / filtered vector search

| Finding | Source | Consequence for StudyMap |
|---|---|---|
| FAISS restricts a search to a subset through `SearchParameters.sel` (an `IDSelector`). `IDSelectorBatch` (hash set + Bloom filter, O(1) lookup) suits sparse ids; `IDSelectorBitmap` suits large subsets of sequential ids; `IDSelectorArray` only small sets; Python callback selectors are for debugging. Range selectors are optimised for `IndexFlat` and for IVF with sorted ids; other indexes test `is_member` per vector | [39] wiki case studies (stored copy, date unknown), [40] `IDSelector.h` API | Matches PR-R3-03's `subset` strategy (`IDSelectorBatch` on `IndexFlatL2`, exact). On a flat index the selector is exact, so recall equals the oracle; the measured cost is in `SCOPED-RETRIEVAL-BENCHMARK.md` |
| Post-filtering loses recall when the filter passes few items; pre-filtering is exact but costs a scan of all matches; in-search ("joint") filtering wins at moderate pass rates. For HNSW-type graphs, pre-filter pruning can break traversal; at < 1 % pass rate partition/scan methods are the reliable choice, at > 50 % plain post-filtering is efficient | [41] SIGMOD 2026 experimental study (stored copy 2026-12-01); [42] ACORN abstract (stored copy 2026-11-21); [43] Qdrant guide | StudyMap uses `IndexFlatL2` (exact), so graph-traversal failure modes do not apply today. If Round 4+ moves to HNSW/IVF, a per-user scope is the < 1 % regime, where post-filter is the wrong default. Re-benchmark before any index type change |
| Qdrant: query planner estimates filter cardinality from payload indexes and scores small match sets exactly (`full_scan_threshold`); filterable-HNSW edges exist only for fields indexed before graph build | [43] (page date not shown) | General pattern for Round 4: choose the strategy per query from the allowed-set size (exact subset scan when small). PR-R3-03's `adaptive`/`subset` already follows this idea |
| Pinecone: namespaces are physically separate per tenant; metadata filters still scan the whole namespace (cost scales with all tenants) and have a 10 000-value `$in` limit; filtering by long user-id lists is an anti-pattern | [44] | Supports "scope by document id set from the authorised route", not by long ACL lists inside the vector filter |
| ACL-aware retrieval: every retrieval request must carry the tenant discriminator and the user's authorisation filters, applied **before** grounding data reaches the model, behind one API layer that also logs grounding access. The page gives **no** guidance on caching | [45] Azure Architecture Center (page date 2026-08-21, stored copy 2026-12-05) | Agrees with SEC invariants: scope enforced in the retriever, not in the prompt. Caching must be designed separately (§3) |
| Probabilistic defences (prompt sanitisation, output filtering) do not reliably stop RAG leakage; deterministic access control at retrieval/inference is required; content must be authorised for **all** participants of an interaction | [46] arXiv preprint (stored copy 2026-10-07) | Relevant if shared/group study sessions appear: the allowed set is the intersection of participants' rights |

**Memory Tree link (not measured):** `find_memory_candidates` still post-filters a widened window
(`_be_rong_tim`, about `3k·n/p`). Its `best_similarity` is therefore the best allowed node **within
that window**, not necessarily the best allowed node overall. A threshold calibrated on that value
inherits the window rule. Using an exact subset search (as PR-R3-03) for Memory Tree would make the
calibrated quantity exact. Round 4 candidate; must be decided before calibration, see
`MEMORY-TREE-CALIBRATION.md` §4.1.3.

## 2. Evidence / provenance and citation grounding without an LLM

| Finding | Source | Consequence |
|---|---|---|
| W3C Web Annotation (Recommendation, 23 Feb 2017): `TextQuoteSelector` (`exact` + optional `prefix`/`suffix`) survives document edits but copies text; `TextPositionSelector` (`start`, `end`, 0-based, end exclusive) copies nothing but is "very brittle" when the resource changes. Text must be normalised first; offsets count Unicode code points; a quote matching several places selects all of them | [47] (stored copy 2026-12-12) | A deterministic evidence check: store quote + offsets + content hash, verify `text[start:end] == exact` on the **current** chunk and reject on mismatch. corpus_v2 already stores `evidence_text_sha256` and offsets per span. Vietnamese text: normalise Unicode (NFC) before counting; not verified which normalisation the spec requires beyond tags/entities |
| ALCE citation recall/precision is automatic but uses an NLI model (TRUE, T5-11B); it cannot detect partial support | [48] EMNLP 2023 (PDF stored copy 2026-12-03) | Not usable under the Round 3/4 constraints (no NLI in production, CPU only, budget 0). What stays possible without a model: (a) every cited id exists, is in scope and was in the prompt; (b) quoted spans match by hash/offset; (c) lexical overlap as a weak signal only, never as proof of support |
| Not found in this session: a primary, peer-reviewed method for **semantic** support checking without any model. | — | Treat non-LLM checks as integrity checks (existence, scope, exactness), not as attribution quality |

## 3. Cache consistency / invalidation for RAG answer caches

| Finding | Source | Consequence |
|---|---|---|
| HTTP caching: a cache invalidates the target URI after a successful unsafe request, but "this does not guarantee that all appropriate responses are invalidated globally" | [49] RFC 9111 §4.4 | Same lesson as Round 2 `CACHE-INVALIDATION.md`: per-process invalidation is not global. Multi-worker or Redis L2 needs a shared epoch in the key, not only delete hooks |
| RFC 9875 (Oct 2025, Standards Track): `Cache-Groups` tag stored responses; an unsafe response may carry `Cache-Group-Invalidation` to invalidate a group; invalidation does not cascade; scope is one cache, one origin | [50] | Design pattern for Round 4: tag each cached answer with group keys (document ids / source stems / Memory Tree version) and invalidate by group on delete, soft delete, reindex. Not an HTTP-level change for StudyMap, only the idea |
| Semantic caches with one static similarity threshold give no correctness guarantee and unpredictable error rates; vCache learns a per-entry threshold online with a user-set error bound | [51] arXiv preprint, v4 2025-09-26 (stored copy 2026-10-10; an ICLR 2026 poster page exists in search results, not opened) | Redis semantic L2 stays disabled (owner rule). If it is ever enabled, its hit threshold is a calibration problem exactly like the Memory Tree one, bound to the embedding identity, with an error target |

## 4. Calibration of similarity thresholds

| Finding | Source | Consequence |
|---|---|---|
| Wald intervals have erratic coverage; for small n use Wilson or Jeffreys | [52] Statistical Science 16(2), 2001 (abstract; stored copy, date unknown) | The harness selects a threshold by the 95 % Wilson **lower** bound of precision. With all accepted items correct the bound is n/(n+3.84): 73 accepted items are needed for 0.95. corpus_v2 dev has 25 positives under rule v0, so a 0.95 bound is not reachable on it |
| Learn then Test: pick a threshold on a calibration set as a multiple-testing problem, with finite-sample risk control, model-agnostic, no refit | [53] arXiv 2110.01052v4 (stored copy 2026-10-07). Assumptions (exchangeability of calibration and deployment data) **not verified** from the abstract | The principled upgrade over "lowest cut with precision ≥ t": test each candidate cut and control the probability of exceeding the false-memory rate. Requires calibration data drawn like real traffic; AI-drafted dev items are not that |
| TRAQ (NAACL 2024): conformal prediction applied to both the retriever and the generator. Retriever sets contain the most relevant passage with probability ≥ 1−α_Ret (§3.2, Eq. 3); per-passage LLM answer sets are built with budget α_LLM; their union over the retrieved passages (Eq. 4) carries an end-to-end guarantee Pr(correct answer in set) ≥ 1−α with α = α_Ret + α_LLM (Theorem 3, union bound / Bonferroni) | [54] (full text, ACL Anthology PDF, stored copy 2026-11-15) | Shows the calibration-split discipline used in RAG; does not give a ready threshold for a summary-node gate |
| vCache (above): one global threshold across prompts is unreliable | [51] | Supports keeping the threshold per embedding identity and reporting the per-category behaviour, not one global number |

## 5. Round 4 decisions this informs

1. **Memory Tree search:** switch `find_memory_candidates` to an exact subset search before calibrating (§1). Small change, no index rebuild.
2. **Calibration data:** a calibration needs (a) the real embedding model the threshold is for, (b) labels reviewed by a person, (c) enough positives (≈ 73 for a 0.95 Wilson bound). None is available in Round 3; see `MEMORY-TREE-CALIBRATION.md`.
3. **Evidence checks:** add deterministic quote/offset/hash and scope checks on cited evidence; do not present them as attribution quality.
4. **Caches:** group keys (document / source / Memory Tree version) plus a shared epoch before any multi-worker or Redis L2 change.

## Limitations

- Abstract-level reading for [41], [42], [46], [51], [53], [54]; full-text claims beyond the abstract are marked where used.
- Several pages came from the fetch tool's stored copy, not a live fetch; dates are as reported by the tool.
- No vendor claim (Qdrant, Pinecone, Azure) was tested here.
