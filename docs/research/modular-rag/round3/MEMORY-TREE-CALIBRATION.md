# Memory Tree threshold calibration (Round 3, PR-R3-08)

| | |
|---|---|
| Branch | `docs/mr-r3-calibration-research` |
| Base | `integ/modular-rag` at `159626749ea9a9c282d928b5e6b330b92a60339a` |
| Dataset read | `origin/feat/mr-r3-dataset-v2` at `1b8a2eb0dfb39625c5d02e9fcf823d8faff3c402` (PR #306), `BE/evaluation/datasets/corpus_v2/query_candidates.jsonl`, sha256 `aeed69db3ca29fb1525eb63d9951eb11bbb3b8496b8e59e9b57ec6851f08c56b`. Development rows only |
| Verdict | **CALIBRATION NOT RUN.** No threshold is proposed. Production routing is unchanged (uncalibrated conservative gate) |
| Delivered | Threshold inventory (§1), exact reasons (§2), an offline measurement of the current lexical gate on the dev split (§3), a calibration protocol (§4), an offline harness with tests (§5) |
| Tests | First commit `1753e2e8`: `tests/test_mr_r3_memory_tree_calibration.py` + `tests/test_mr_pr1c_memory_tree_safety.py` 68 passed; full suite (`env3.sh`) **3709 passed, 102 skipped, 0 failed**. After the review fixes: the same two files **104 passed**; full suite (`env3.sh`) **3745 passed, 102 skipped, 0 failed** |
| Review fixes (2026-12-12) | Independent review of PR #309, P2-3 to P2-6: path guard resolves symlinks and checks every directory (§5); partial score files refused; wider dimension-like identity check; `--lexical-baseline` stdout is pure JSON and the import skips `BE/.env`. Re-runs of the three `bench/` files after the fixes are identical to the committed files |

Nothing in production was read, rebuilt or relabelled. The Memory Tree embedding identity of
the production index stays **UNKNOWN**.

## 1. Every threshold the Memory Tree uses

Code: `BE/app/domains/memory/tree.py` (line numbers at the base SHA), `BE/app/graphs/query_graph.py`.

### 1.1 Routing (query time)

| Threshold / rule | Value | Where | Calibratable? |
|---|---|---|---|
| `MEMORY_TREE_MIN_SIMILARITY` | unset in production | `memory_route_decision` (1142–1168) | **Yes. The only similarity cut-off.** Used only when `MEMORY_TREE_THRESHOLD_IDENTITY` equals the runtime `provider/model/strategy` (`_identity_label()`) |
| Similarity definition | `1 / (1 + d)`, `d` = squared L2 from `IndexFlatL2`; best allowed node of the scanned window | `find_memory_candidates` (1235–1246, 1296) | Not cosine, no fixed scale, model-specific |
| `MEMORY_TREE_ROUTE_POLICY=legacy` | rollback: every candidate answers | 1152–1154 | No (switch) |
| Uncalibrated gate | `query_type ∈ {overview, main_points}` **and** `_is_document_scoped(query)` | 1079, 1120–1139, 1166 | Lexical; replaced by the calibrated cut-off when one is configured |
| Query classifier | keyword lists and regexes, 8 types | `_classify_query_type` (874–940) | Lexical |
| `locate` | never Memory Tree | 1182–1184 | No |
| Per-type `strategy_top_k` and preferred node type | overview `min(k,3)`/document; main_points `k+2`; detail `k+3`/section; fact `k`/section; how `k+2`/section; compare `k+3`/section; `k=5` | 1186–1203 | Retrieval parameters, not cut-offs |
| Node-type fallback | drop the type filter when no allowed node has it | 1221–1223 | No |
| Search width `_be_rong_tim` | `max(3k, ⌈3k·n/p⌉)`, ≤ `n` (post-filter on allowed sources) | 1230, 1413–1427 | No; see §4.2 (affects what "best similarity" means) |
| Evidence caps | ≤ 5 snippets × 400 chars; context 3000 (overview) / 4000 / 5000 (compare) / 6000 (detail, how) chars | `answer_from_memory_candidates`, `build_human_context` | No |
| Candidate-phase timeout | `MEMORY_TREE_TIMEOUT_SEC=15` | `query_graph.py:234` | No |
| Graph skips Memory Tree | `use_memory_tree` false, or a category/language filter is set | `query_graph.py:380–385` | No |
| Supervisor keyword route (only if `SUPERVISOR_ENABLED`) | substring list "tóm tắt", "tổng quan", "overview", "summary", "ý chính" (+ unaccented) | `query_graph.py:1111–1115` | Lexical |

There is **no confidence score** in the Memory Tree. The route has exactly one numeric cut-off.

### 1.2 Index load (identity, not thresholds)

`_load_memory_index_uncached` (825–869): meta `dim` ≠ FAISS `d` → skip; full identity triple equal →
`verified`, different → `mismatch` (skip, no rebuild); label only → `unknown`, old label comparison.
Production is `unknown` (Round 2 `EMBEDDING-IDENTITY.md`). This PR changes none of it.

### 1.3 Build time (not query thresholds; listed for completeness)

`_simple_section_group(max_sections=6)`: ≤ 18 chunks → one section, else blocks of `max(3, n // 6)`
chunks; document text ≤ 8000 chars, section text ≤ 4000 chars for summarisation;
`EMBED_BATCH_SIZE=64`; `MAX_SUMMARIZE_WORKERS` ≤ 4.

### 1.4 Existing calibration tool (Round 2)

`BE/scripts/calibrate_memory_threshold.py`: lowest cut with **point** precision ≥ 0.95 and ≥ 5
accepted items. It reads any fixture with no split check, and it prints env lines.

## 2. Why the calibration did not run

A threshold is only meaningful for the vector space it was measured in. Each reason below is
sufficient on its own.

1. **The threshold would apply to FPT.** Production runtime identity is
   `fpt/Vietnamese_Embedding/api_pooled`. Measuring needs FPT embeddings of the dev questions and
   of a dev Memory Tree. FPT is a paid API; the budget is 0 and network calls to embedding
   providers are forbidden.
2. **No local embedding model.** huggingface.co is blocked. The `models--BAAI--bge-m3` folders under
   `/tmp/tmp*/` are ≤ 48 KB test fixtures (refs and config, no weights). No other sentence-transformers
   model is on disk. A bge-m3 or MiniLM threshold would in any case not transfer to FPT (Round 2 rule),
   so a local run would calibrate only that local model.
3. **Production Memory Tree identity is UNKNOWN** (1024-d vectors, MiniLM label, no triple). Even a
   correct FPT threshold could not be tied to the production index's vectors without owner
   decision O1. Nothing may be relabelled from dimension.
4. **Building a dev Memory Tree needs an LLM.** `build_memory_tree_for_sources` writes one LLM summary
   and one intent call per node, then embeds each node. Not available at budget 0.
5. **Labels are AI-drafted.** corpus_v2 rows are `annotation_status=candidate`,
   `review_status ∈ {ai_draft, needs_human_review}`, `label_source=ai`. There is no `memory_ok` label;
   §4.3 derives one by rule (AI). Not human-validated.
6. **Too few positives.** Under rule v0 the dev split has 25 positives. With every accepted item
   correct, the 95 % Wilson lower bound is `n/(n+3.84)` = 0.867 at n = 25; 73 accepted correct items
   are needed for 0.95.

## 3. What was measured offline (no model, no network)

### 3.1 Current uncalibrated lexical gate on the dev split

`python -m evaluation.scripts.memory_tree_calibration --items query_candidates.jsonl --lexical-baseline`
(`SKIP_MODEL_LOAD=1`). It calls `_classify_query_type` and `_is_document_scoped` only. Raw output:
`bench/memory-tree-lexical-gate-dev.json` (counts and ids, no question text). Since the review fixes,
stdout is exactly this JSON (the app's provider log goes to stderr); re-run on the dataset above with
`SKIP_MODEL_LOAD` and `SKIP_DOTENV` unset, the stdout is byte-identical to the committed file.

| Labels (rule v0, AI) | Routed to Memory Tree | Routed to hybrid |
|---|---:|---:|
| memory_ok = true (25) | 10 (TP) | 15 (FN) |
| memory_ok = false (103) | 0 (FP) | 103 (TN) |

Excluded by the rule: 22 (10 `locate`, 7 partially answerable, 5 ambiguous). Precision 1.00,
recall 0.40 on 128 items.

Reading: the gate never sent an out-of-scope topic summary or a detail/fact question to Memory Tree
on this split (the INV-01 failure mode), and it sent 15 of 25 document summary questions to hybrid
(safe, +1 rerank each). The dataset records that 10 of the 15 dev `overview` items are classified
`fact` by the current classifier (`tree_classifier_query_type_at_build`). **Limits:** AI-drafted
questions and AI labels; the dataset was built with knowledge of this classifier; 128 items; this
says nothing about answer quality. It is not a calibration.

### 3.2 Harness self-check on synthetic vectors

`--synthetic` draws random 16-d vectors (positives near their document's nodes). It shows the
mechanics only and says nothing about any model. Raw output: `bench/memory-tree-calibration-synthetic-*.json`.

| Bound | Status | Cut | Accepted | Precision | Wilson LB | Recall | deployable |
|---|---|---:|---:|---:|---:|---:|---|
| Wilson LB ≥ 0.95 (default) | UNCALIBRATED (max reachable LB 0.867) | — | — | — | — | — | false |
| Point precision ≥ 0.95 | CALIBRATED | 0.3232 (synthetic space) | 26 | 0.9615 | 0.811 | 1.00 | false |

The point-precision row shows why the default is the lower bound: 25 of 26 correct "passes" 0.95,
while the data support only ≥ 0.81.

## 4. Calibration protocol (for a future run)

### 4.1 Preconditions (all required)

1. **One identity.** Choose the exact `provider/model/strategy` triple the threshold is for, as
   returned by `llm_factory.embedding_identity()` in the environment that will use it. Calibrate each
   identity separately. Never copy a value between identities, including bge-m3 ↔ FPT
   `Vietnamese_Embedding` (same dimension, different spaces).
2. **Isolated dev index.** Build a Memory Tree from the **development** documents only, in an
   isolated `DATA_DIR`, with that same identity; record `embedding_identity` in its meta. Never use or
   modify the production Memory Tree or chunk index.
3. **Exact candidate search decided first.** Today `best_similarity` is the best allowed node inside a
   post-filtered window (`_be_rong_tim`). Either keep that rule in both calibration and serving, or
   switch Memory Tree to an exact subset search (`IDSelectorBatch`, as PR-R3-03) first and calibrate
   after. A change to the search rule invalidates a calibration.
4. **Labels.** `memory_ok` reviewed by a person (rule v0 in §4.3 can pre-fill it). Record reviewer,
   date and file hash. Until then every report is `deployable: false`.
5. **Support.** ≥ 73 positives for a 0.95 Wilson bound, or the owner sets a lower target in writing.
6. **Cost approval.** For FPT, the run is paid: about 150 query embeddings + ≈ 7 node embeddings per
   dev document (≈ 35 for 5 documents) + LLM summary and intent calls to build the dev tree. Needs an
   explicit owner decision.

### 4.2 Run

1. Score: for each dev item, run `find_memory_candidates` with `MEMORY_TREE_ROUTE_POLICY=legacy` on
   the isolated dev index and write `{"query_id", "best_similarity" | null, "identity"}` (the model
   step; not part of the harness). Do not log question text.
2. Select: `python -m evaluation.scripts.memory_tree_calibration --items <dev items> --scores <scores>
   --identity <triple>`. It reads development rows only, refuses any score for a non-dev id or for
   another identity, and picks the lowest cut whose accepted set has ≥ `min_support` items and a 95 %
   Wilson lower bound of precision ≥ target.
3. Freeze: record threshold, identity, items hash, label file hash, search rule, code SHA.
4. Test once: only after freezing, measure the frozen threshold once on the test split with a
   separate tool (`evaluation/runner.py`), and report it. Never re-tune after looking at test results;
   a re-tune needs a new dev set.

### 4.3 Labels, metrics and report

- **Rule v0 (AI, `memory_ok_label`)**: true for answerable `overview`/`main_points`; false for
  out-of-scope topic summaries, unanswerable, and detail/fact/how/why/compare/multi_doc (they need
  passages through hybrid + rerank); excluded: `locate`, ambiguous, partially answerable.
- **Metrics at the chosen cut** (all dev): precision and its Wilson 95 % lower bound; recall of
  `memory_ok`; false-memory rate on negatives; routed count per `benchmark_category`, with
  `out_of_scope_topic_summary` reported separately (INV-01); no-candidate count; similarity quantiles.
- **Report**: `status`, `deployable`, identity, split = development, label rule and whether labels are
  human-validated, hashes, target, bound, `min_support`, and the full curve. State NOT RUN with the
  reason when any precondition fails. Never claim a quality gain without the test-split measurement.
- **Deployment** (owner decision, not this harness): set `MEMORY_TREE_MIN_SIMILARITY` and
  `MEMORY_TREE_THRESHOLD_IDENTITY` together. The harness never prints them.

## 5. Harness

`BE/evaluation/scripts/memory_tree_calibration.py` (numpy only; imports `app.domains.memory.tree` only
for `--lexical-baseline`). Exit codes: 0 calibrated, 2 uncalibrated, 3 refused with the reason on
stderr.

`--lexical-baseline` and the app: the import of `app.domains.memory.tree` would load `BE/.env`
(`load_project_env`) and prints provider names on stdout (`llm_factory`). The harness sets
`SKIP_DOTENV=1` and `SKIP_MODEL_LOAD=1` for the import unless they are already set (and restores
them), and sends stdout to stderr during the import, so stdout is one JSON document and `BE/.env` is
not loaded in a fresh process. If a caller has already imported the app in the same process, `.env`
may already be loaded there. No env value is ever printed.

| Guard | Behaviour |
|---|---|
| Split (main guard) | non-dev rows dropped right after reading their row-level `split` field; a row with no `split` refused; `--split` other than `development` refused; a score for a non-dev id refused. This is what keeps test items out |
| Split (path, best-effort extra) | `--items` and `--scores` refused when any component of the path as given **or** after resolving symlinks (file name and every parent directory) matches `test`, `tests`, `testing`, `heldout`/`held-out`/`held_out` or `holdout`/`hold-out`/`hold_out`, bounded by non-letters (so `latest`, `contest` pass). Catches `test.jsonl`, `tests/items.jsonl`, `held-out.jsonl`, a symlink `items.jsonl -> test.jsonl` and a symlinked `heldout/` directory. It cannot see content: a test file under a neutral name and path still passes this check, and is then stopped by the row `split` filter. A neutral file under a directory such as `/srv/test/` is refused (move it) |
| Coverage | the scores file must have a row for every development item (`best_similarity: null` counts as scored); otherwise REFUSED, so a truncated or cherry-picked file can never give CALIBRATED or `deployable: true` |
| Identity | must be a full `provider/model/strategy`; every `/`-segment (also inside the model name) is checked: `unknown` refused, and dimension-like segments refused: `1024`, `d1024`, `d_1024`, `dim1024`, `dim-1024`, `dim=1024`, `dims_1024`, `dimension=1024`, `1024d`, `1024-d`, `1024dim`, `1024-dim`, `1024_dims` (case-insensitive); score rows of another identity refused |
| Similarity | `1/(1+squared L2)`; a test checks parity with `faiss.IndexFlatL2` |
| Selection | Wilson lower bound by default; `--bound point` reproduces Round 2 `choose_threshold` (tested) |
| Output | no question text; `deployable` only with human-validated labels **and** a real identity; synthetic identity `synthetic/gaussian-v0/numpy` is never deployable; no env lines |

Tests: `BE/tests/test_mr_r3_memory_tree_calibration.py` (66 tests; 30 at first commit, 36 added by the review fixes, including a fresh-process test that `--lexical-baseline` stdout parses as JSON). The CLI refusal test asserts the
refusal text, not only the exit code (lessons-learned 2026-11-22).

## 6. Needs an owner decision

1. Which identity to calibrate, and approval of the paid FPT run in §4.1.6 (or a decision to stay
   uncalibrated).
2. Human review of `memory_ok` labels (rule v0 pre-fill).
3. A larger dev set (≥ 73 positives) or a lower precision target.
4. Whether Memory Tree switches to an exact subset search before calibration (§4.1.3).
5. O1 (Memory Tree index identity) stays open; this PR keeps it UNKNOWN.

## 7. Limitations

- No real embedding was computed; no threshold exists for any model.
- §3.1 uses AI-drafted questions and AI labels; precision/recall there describe the lexical gate on
  this synthetic set only.
- The Round 2 script `scripts/calibrate_memory_threshold.py` is left unchanged; it still has no split
  guard and uses point precision. Use the new harness for selection.
