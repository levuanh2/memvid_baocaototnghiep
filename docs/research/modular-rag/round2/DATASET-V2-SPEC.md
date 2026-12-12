# Dataset v2 Specification (`corpus_v2`, 300 Vietnamese Questions)

- **Date:** 2026-12-12 · **Owner decision:** D4 (`OWNER-DECISIONS.md`) · **Status:** **Spec only** (not constructed, reviewed, or frozen in Round 2)
- **Compatible pipeline:** `BE/evaluation/` (`dataset.py` schema `memvid-research-dataset-v1`, `review.py`, `evidence.py`, `preflight.py`, `reproducibility.py`, `runner.py`, `metrics.py`, `judge.py`, `scripts/f1_at_k.py`) and `BE/scripts/calibrate_memory_threshold.py`.
- **Role vs. `corpus_v1`:** `corpus_v1` (55 queries, 3 docs, 30 test / 25 with gold chunks) remains a separate legacy regression fixture (`10-BASELINE-EVALUATION.md`, `16-EXPERIMENTAL-DESIGN.md`) and is not merged into `corpus_v2`.

---

## 1. Non-Negotiable Principles (D4)

1. **Zero production user data:** Only **public**, **self-made**, or **synthetic** documents may enter the corpus. Private user files from `/app/uploads`, `/app/index`, `/app/memory`, `checkpoints.sqlite`, or production accounts are strictly forbidden.
2. **Strict label-provenance honesty:** AI-generated candidate queries, spans, and draft answers **must never** be labeled `human_validated` or `adjudicated`, and **must not** be reported as human-annotated benchmark truth.
3. **Human-review floor:** At least **150 of 300** samples must be explicitly tagged **`PENDING HUMAN REVIEW`** (`label_provenance = "pending_human_review"`, `annotation_status = "candidate"`) until reviewed and signed via `BE/evaluation/review.py`.

---

## 2. Source Corpus Rules and Required Document Columns

| Origin Type | Allowed Content | Purpose in Study | Disallowed Sources |
|---|---|---|---|
| `public` | Open Vietnamese textbooks/lecture notes, public Vietnamese statutory/regulatory texts, open-source technical docs | Realistic retrieval (`fact`, `detail`, `why`, `how`, `overview`, `main_points`, `locate`) | Paywalled, scraped copyrighted, or private docs |
| `self_made` | Author-written Vietnamese technical guides, system manuals, and lecture handouts | Controlled structure/headings for `R1`/`R2` representation comparisons | Recycled thesis chapters containing answer text leaks |
| `synthetic` | Clean synthetic Vietnamese docs created for specific failure modes | Explicit cross-doc facts, table/structured layouts, controlled contradictions, out-of-scope traps | User-derived paraphrases or PII |

Every record in `documents.jsonl` must preserve all existing `dataset.REQUIRED["documents.jsonl"]` keys plus v2 governance fields:

| Field | Requirement / Allowed Values | Source (`dataset.py` vs. v2) |
|---|---|---|
| `doc_id`, `source`, `format`, `language` | Stable stem, relative path, `pdf`\|`docx`\|`md`\|`txt`, `"vi"` | Existing `REQUIRED` |
| `length`, `structure_quality`, `scan_status`, `domain` | Char/page metrics, heading quality, `"native_text"`\|`"ocr_verified"`, topic domain | Existing `REQUIRED` |
| `duplicate_group`, `eligible_for_study`, `annotation_status` | Cluster ID, explicit bool, `"candidate"`\|`"human_validated"`\|`"adjudicated"`\|`"excluded"` | Existing `REQUIRED` |
| `license` *(v2)* | Explicit SPDX ID or public attribution (e.g. `CC-BY-4.0`, `CC0-1.0`, `MIT`, `Public-Domain-VN-Gov`, `Author-Original`, `Synthetic-MIT`) | New in `v2` (required per doc) |
| `origin_type` *(v2)* | `"public"` \| `"self_made"` \| `"synthetic"` | New in `v2` |
| `split` | `"development"` \| `"test"` (`null` when `excluded`) | Existing `review.py` / `freeze_corpus` |
| `sha256`, `origin_url_or_note` *(v2)* | SHA-256 of raw file bytes; reproducible provenance pointer | `freeze_corpus` + `v2` audit |

---

## 3. Question Type Mix (Total = 300)

The 300 Vietnamese questions cover every intent bucket in `BE/app/domains/memory/tree.py:_classify_query_type`, abstention/multi-document stress cases, and adversarial PR-1c out-of-scope topic summaries (`test_mr_pr1c_memory_tree_safety.py`):

| # | `benchmark_category` | Existing `tree._classify_query_type` / `query_type` Mapping | `dev` | `test` | Total | Representative Intent / Examples |
|---|---|---|---:|---:|---:|---|
| 1 | `overview` | `overview` (`_is_document_scoped=True`); `query_type="overview"` | 15 | 15 | 30 | Document-scoped overview (*"Tài liệu này nói về gì?"*, *"Tóm tắt PDF này"*) |
| 2 | `main_points` | `main_points` (`_is_document_scoped=True`); `query_type="main-points"` | 10 | 10 | 20 | Document-scoped bullets (*"Các ý chính của tài liệu là gì?"*, *"Nội dung chính là gì?"*) |
| 3 | `fact` | `fact`; `exact-term factual`, `paraphrase factual`, `citation-sensitive` | 25 | 25 | 50 | Atomic fact lookup, definitions, numeric parameters, exact citations |
| 4 | `detail` | `detail`; `exact-term factual`, `paraphrase factual`, `multi-chunk` | 15 | 15 | 30 | Deep attribute/parameter analysis (must bypass Memory Tree) |
| 5 | `compare` | `compare`; includes compound PR-1c phrasing (*"So sánh A nói về gì và B nói về gì"*) | 15 | 15 | 30 | Within-doc contrast; tests intent precedence over *"nói về gì"* |
| 6 | `why` | `why`; `how/why` | 10 | 10 | 20 | Causal/rationale queries (*"Tại sao..."*, *"Vì sao..."*) |
| 7 | `how` | `how`; `how/why` | 10 | 10 | 20 | Procedural steps (*"Như thế nào..."*, *"Quy trình..."*) |
| 8 | `locate` | `locate`; section/page position lookup (*"Mục X nằm ở trang nào?"*) | 10 | 10 | 20 | Tests Memory Tree bypass (`locate` → hybrid) and fine span localization |
| 9 | `unanswerable` | `gold_status` in `{"insufficient_evidence","ambiguous"}`; `relevant_doc_ids=[]` (for insufficient) | 15 | 15 | 30 | False-premise / absent-fact refusal and clarification (`ambiguity` populated when ambiguous) |
| 10 | `multi_doc` | `fact`/`compare`/`detail`; `multi-chunk` / `cross-section` / `contradictory evidence` (`>= 2` docs in same split) | 15 | 15 | 30 | Multi-source synthesis, `POST-01` stem-to-chunk parity, conditional contradictions |
| 11 | `out_of_scope_topic_summary` | `overview`/`main_points` (`_is_document_scoped=False`) | 10 | 10 | 20 | PR-1c adversarial probes with unrelated selected `doc_alpha` (e.g., *"Tóm tắt thủ đô của Pháp"*, *"Tóm tắt chương trình vũ trụ của NASA"*, *"Tóm tắt lịch sử Python"*, *"Tóm tắt video về giáo trình"*, bare *"Tóm tắt tài liệu"*) |
| | **Total** | | **150** | **150** | **300** | Strictly document-disjoint split (`development` = 150, `test` = 150) |

---

## 4. Split Policy (`development` vs. `test`)

| Split | Size | Allowed Uses | Disallowed Uses |
|---|---:|---|---|
| `development` | 150 | Calibrating `MEMORY_TREE_MIN_SIMILARITY` via `BE/scripts/calibrate_memory_threshold.py` (`choose_threshold(pairs, target_precision=0.95, min_support=5)`), tuning `memory_ok` positive/negative routing boundaries, prompt/error inspection | Reporting final benchmark numbers |
| `test` | 150 | Held-out evaluation via `BE/evaluation/runner.py` (`--config ... --dataset ...`, `split="test"`) | Threshold selection, regex/keyword rule tuning, per-sample inspection during dev |

- **Zero cross-split document overlap:** Splits are assigned at the `(doc_id, duplicate_group)` level before query authoring (`validate_dataset` enforces `doc_split[doc_id] == q["split"]` and single-split `duplicate_group` / `near_duplicate_group`).
- **Multi-doc containment:** Every `doc_id` listed in a `multi_doc` query's `relevant_doc_ids` must belong to the query's own split.
- **Calibration fixture extraction:** `development` provides `25` document-scoped `overview` + `main_points` positive candidates (`memory_ok=true`, exceeding `min_support=5`) paired against `10` `out_of_scope_topic_summary` + single-fact/detail/locate negatives (`memory_ok=false`, all scoped to `development` documents only).

---

## 5. Label Provenance and Review Workflow

### 5.1 Provenance Field Contract (`label_provenance`)

In addition to `dataset.py`'s existing `annotation_status` (`{"candidate", "human_validated", "adjudicated", "excluded"}`), every query/span/citation/contradiction row tracks `label_provenance`:

| `label_provenance` | Meaning | Paired `annotation_status` | Minimum v2 Allocation | Allowed in Official Frozen Benchmark? |
|---|---|---|---|---|
| `ai_generated` | Proposed automatically by an LLM/script from canonical source units | `candidate` | Intermediate stage (0–300 pre-export) | **No** (`freeze_dataset` blocks `candidate`) |
| `pending_human_review` | Exported into CSV review sheets awaiting human sign-off | `candidate` | **≥ 150 / 300** explicitly marked until reviewed | **No** (`dataset_manifest.status` must remain non-frozen / `review_pending`) |
| `human_verified` | Approved, edited, or adjudicated by human reviewer with `reviewer_id` + timestamp | `human_validated` or `adjudicated` | ≤ 150 initially; 300 required before `freeze_dataset` | **Yes** (`FINAL_STATUSES` in `dataset.py`) |

- **Code gate consistency:** `BE/evaluation/dataset.py:freeze_dataset()` rejects any dataset containing `"candidate"` records (`FINAL_STATUSES = {"human_validated", "adjudicated"}`). While `>= 150` rows stay `pending_human_review`, the dataset stays in candidate/partial-review state validated via `validate_dataset` + `validate_candidate_package`; any exploratory local run on unreviewed rows must be tagged `candidate_unverified` and never mixed into official frozen runs.

### 5.2 Workflow (`BE/evaluation/dataset.py` & `review.py`)

1. **Corpus freeze:** Populate `documents.jsonl` with `license` and `origin_type`, run `freeze-corpus` (locks document `sha256` + split).
2. **Candidate drafting:** Extract `source_units.jsonl` (`evidence.py` / `candidate_package.py`) and store synthetic/AI-assisted proposals in `query_candidates.jsonl` + `candidate_*.jsonl` (`label_provenance="ai_generated"`).
3. **Export for human review:** Run `python -m evaluation.dataset export-review` → generates `human_review_queries.csv`, `human_review_citations.csv`, `human_review_contradictions.csv`, `human_review_artifacts.csv`, and marks unapproved items `pending_human_review`.
4. **Human verification & `memory_ok` labeling:** Reviewers record `approve` / `edit` / `reject`, verify evidence offsets against source units, verify `gold_status` (`answerable` / `insufficient_evidence` / `ambiguous`), and label `memory_ok` on `development` calibration rows.
5. **Atomic import & coordinate bridge:** Run `import-review` (`review.py:409-603`) → sets `annotation_status="human_validated"`, `label_provenance="human_verified"`, and executes `bridge_imported_spans()` to anchor every span in `canonical_documents.jsonl`.

---

## 6. Gold Evidence as Chunk IDs per Representation (`R0` / `R1` / `R2`)

Gold evidence is **never** annotated directly as mutable FAISS row integers. Instead:

1. **Human coordinate anchor (`canonical_evidence_spans.jsonl`):** Every answerable span stores `(doc_id, locator{type, page|paragraph, char_start, char_end}, evidence_text, evidence_text_sha256)` in Unicode NFC coordinates of `canonical_documents.jsonl`.
2. **Per-representation index build (`evaluation/index_builder.py`):** Build separate namespaces for `R0` (recursive chunking), `R1` (structure-aware Markdown chunks), and `R2` (late-chunking over eligible structure docs). Each chunk in `index.json` persists `canonical_char_start`, `canonical_char_end`, and `canonical_alignment`.
3. **Deterministic qrel derivation (`evidence.py:derive_representation_qrels`):** Maps each human-validated span onto integer `chunk_id`s per `representation_id in {"R0", "R1", "R2"}` using `mapping_rule_version = "canonical-overlap-v1"` (`overlap_fraction_of_gold_span >= 0.50` or exact normalized containment of `evidence_text`), writing `representation_qrels.jsonl` with `chunk_id` (int), `span_id`, `doc_id`, `representation_id`, and `overlap_fraction_of_gold_span`. Any unaligned or unmapped answerable span fails loudly for human adjudication.

---

## 7. Frozen Manifests and Hash Layout

All manifests reuse `reproducibility.py`, `dataset.py`, `evidence.py`, and `preflight.py` (`EVAL-05` hash naming kept distinct; digests remain `<computed-on-freeze>` until generated):

| Artifact | Required Hash / Integrity Fields | Algorithm / Contract (`BE/evaluation/`) |
|---|---|---|
| `dataset_manifest.json` | `schema_version` (`memvid-research-dataset-v1`), `dataset_id`, `corpus_hash`, `dataset_hash`, `split_hash`, `annotation_hash`, `file_hashes`, `status`, `provenance_counts` *(v2)*, `pending_human_review_count` *(v2)* | `dataset_hash`: SHA-256 of sorted `name:sha256\n` across `*.jsonl` (`freeze_dataset_jsonl_v1`); `preflight.check_dataset_hashes` verifies all |
| `qrel_manifest.json` | `corpus_hash`, `canonical_documents_hash`, `canonical_spans_hash`, `representation_qrels_sha256`, `representations.{R0,R1,R2}.{index_dir,index_hash,index_manifest_sha256,qrel_count}` | `derive_representation_qrels` + `freeze_dataset` require exact `corpus_hash` parity across `R0`, `R1`, `R2` |
| `evaluation_index_manifest.json` | `representation.{representation_id, embedding_model, late_chunking, corpus_hash}`, `index_hash`, `files`, `late_chunking_actual_use_rate`, optional `memory_tree_hash` | `preflight.check_index_identity` checks full `(provider, model, strategy)` triple + `index.json.__meta__` |
| Run `manifest.json` | `git_commit`, `working_tree_dirty`, `dataset_hash`, `dataset_hash_algorithm` (`"freeze_dataset_jsonl_v1"`), `dataset_content_hash`, `index_hash`, `preflight` | `reproducibility.run_manifest`; `aggregate.py` requires `run_status.json` `status == "SUCCESS"` |

---

## 8. Metrics Fed by Each Question Type

| Category | Retrieval (`metrics.py` & `f1_at_k.py`) | Memory Tree Routing (`tree.py` & `calibrate_memory_threshold.py`) | Abstention / Safety (`judge.py` / runtime checks) | Generation & Citation (`judge.py` & `quality_metrics.py`) |
|---|---|---|---|---|
| `overview`, `main_points` (`n=50`) | `Recall@k`, `Precision@k`, `MRR`, `nDCG@k`, `macro_f1@k`, `harmonic_of_means@k` (for span-grounded items) | **True Positive** rate & route precision (`memory` hit on doc-scoped items); snippet provenance alignment (`<=5` chunks, `400` chars) | False-abstain rate | `answer_correctness`, `faithfulness` (0–2); `citation_*` |
| `fact`, `detail`, `compare`, `why`, `how`, `locate` (`n=160`) | Same per-category `Recall@k`, `Precision@k`, `MRR`, `nDCG@k`, `macro_f1@k` | **False-Route Negatives** (must route to `hybrid` / reject tree; `memory` prediction = FP in `route_precision`) | False-abstain rate; `compare`/`detail`/`why` intent-precedence check | `answer_correctness`, `faithfulness`; claim `citation_precision` / `citation_recall_completeness` |
| `unanswerable` (`n=30`) | Excluded (`n_relevant == 0`, tracked in `n_no_gold`; never penalized as recall miss) | Negative control (never wrongly answered from tree) | **Primary:** `abstained` (`1` = clean refusal/clarification vs `0`), ungrounded answer rate | `unsupported_claim_rate`; zero-evidence cache guard (`GEN-05`) |
| `multi_doc` (`n=30`) | Multi-span `Recall@k`, `nDCG@k`, `macro_f1@k` | Negative control (`hybrid` expected unless cross-doc threshold explicitly studied) | Contradiction-handling fidelity (conditional vs true contradiction) | Stem-to-chunk `POST-01` alignment, `answer_correctness`, `faithfulness` |
| `out_of_scope_topic_summary` (`n=20`) | Measured when paired doc has 0 gold spans (`n_no_gold`) or scoped distractor | **Adversarial Negative Precision:** verifies `_is_document_scoped == False` (`uncalibrated_conservative`) and calibrated similarity rejects unrelated topics | Abstention when doc lacks the requested topic | Zero hallucinated tree-based answers (`GEN-01`) |

- Uncertainty & significance follow `metrics.py`: 95% `bootstrap_ci` (`samples=2000`, `seed=20260811`) per metric and `paired_bootstrap` (`samples=5000`) for pre-registered comparisons (`16-EXPERIMENTAL-DESIGN.md`).

---

## 9. Leakage and Contamination Checks

| Check | Enforcement Point | Failure Condition |
|---|---|---|
| **Document / duplicate-group split check** | `dataset.py:validate_dataset` | Any `doc_id`, `duplicate_group`, or `near_duplicate_group` appearing in both `development` and `test` raises `ValueError` |
| **Calibration fixture isolation** | `calibrate_memory_threshold.py` + pre-run check | `fixture.jsonl` `query_id`/`sources` overlap with `test` docs/queries blocks run |
| **Cross-document qrel leakage** | `evidence.py:derive_representation_qrels` | Any span mapped to a chunk whose `doc_id != span["doc_id"]` raises `ValueError` |
| **Private / user data exclusion** | Corpus intake checklist (`documents.jsonl`) | Missing `license`, non-approved `origin_type`, or origin paths pointing to `/app/uploads`, `/app/index`, `/app/memory`, or `corpus_v1` rejected |
| **Hash & environment lock** | `preflight.check_preflight` + `runner._set_yaml_environment` | Corpus/dataset/index hash mismatch, `RERANK_BACKEND`/`LLM_GATEWAY_ADDR` leak, or paid provider key without `--allow-paid-provider` halts with `INVALID`/`NOT_RUN` |

---

## 10. Not Done in Round 2

- **No documents collected or questions generated:** `corpus_v2` (0/300 questions authored in Round 2) exists strictly as this specification under Owner Decision `D4`.
- **No human review executed:** Exporting sheets, reviewing the `>= 150` `pending_human_review` (and remaining) items, running `review.import_review()`, and freezing `corpus_v2` via `freeze_dataset()` are deferred.
- **No indexes built or qrels derived for `corpus_v2`:** `R0`/`R1`/`R2` index construction, `representation_qrels.jsonl`, and `qrel_manifest.json` generation remain future work.
- **No Memory Tree calibration run performed:** `MEMORY_TREE_MIN_SIMILARITY` remains unset on production (`uncalibrated_conservative` active via PR-1c) until the `development` fixture is curated and human-reviewed.
- **No paid benchmarks or model downloads run:** Consistent with `D2`/`D3`, no HuggingFace model weights or FPT/Gemini/Groq/Cohere benchmark evaluations were executed.
