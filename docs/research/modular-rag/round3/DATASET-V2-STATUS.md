# Dataset v2 (`corpus_v2`) status: 300 AI-drafted Vietnamese questions

- **Base SHA:** `08a088a1f0ebef2156d09d7facbc74018debcd6e` (`integ/modular-rag`) · **Branch:** `feat/mr-r3-dataset-v2` · **Date:** 2026-12-12
- **Revision:** review fixes on top of `5668c14` (PR #306 review, `claude-review-pr306.md`); see §8.
- **Verdict:** candidate package built and structurally valid. **Not human-validated.** Any number computed on it is on AI labels and must be reported as `candidate_unverified`.
- **Spec:** `round2/DATASET-V2-SPEC.md` (D4). Loader: `BE/evaluation/dataset.py`, `review.py`, `evidence.py`.

## 1. What was made

| Path | Content |
|---|---|
| `BE/evaluation/datasets/corpus_v2/sources/*.md` | 10 synthetic Vietnamese documents (fictional organisations and numbers) |
| `BE/evaluation/datasets/corpus_v2/` | Candidate package in the existing loader layout: `documents.jsonl`, `source_units.jsonl`, `query_candidates.jsonl`, `candidate_*.jsonl`, `human_review_*.csv`, `review_priority_batch.csv`, `dataset_manifest.json`, `candidate_package_manifest.json`; the seven final label files (`queries.jsonl` etc.) are present and empty |
| `BE/evaluation/scripts/corpus_v2_items.py` | AI-written item definitions (question, answer, quotes, options) |
| `BE/evaluation/scripts/build_corpus_v2.py` | Deterministic builder: resolves quotes to offsets, assigns review batch, writes the package, runs `review.export_review` |
| `BE/tests/test_mr_r3_dataset_v2.py` | 14 integrity tests |
| `BE/tests/test_mr_r3_dataset_v2_import.py` | 11 tests: review import of cross-document evidence, refusals, and validation of dangling or re-cited labels (synthetic review decisions on a `tmp_path` copy) |
| `BE/evaluation/datasets/corpus_v2/review_claim_support_check.csv` | 16 claims with low word overlap with their quotes, for a human support check |
| `BE/evaluation/datasets/corpus_v2/.gitattributes` | `*.csv -text -whitespace`: keeps the hashed CRLF bytes of exported CSVs (see `.playbook/known-issues.d/mr-r3-dataset-v2-csv-eol.md`) |
| `round3/DATASET-V2-ANNOTATION-GUIDE.md` | Reviewer guide and scoring rubric |

**How it was made.** An AI model (Claude Opus 5.5, Anthropic), acting as a Round 3 helper agent, wrote the documents and all 300 items on 2026-12-12. No human wrote, checked or edited any label. No paid API, no model download and no network call were used; the build is plain Python. `label_source = "ai"` on every document, item, span, claim and contradiction record; `annotation_status = "candidate"` everywhere.

**Corpus choice.** No evaluation corpus is committed in the repo: `corpus_v1` lives in `reports/`, which is git-ignored, and holds third-party course slides. Following D4 (public, self-made or synthetic only), the corpus was written from scratch as synthetic text and committed. No production data, user upload or `corpus_v1` text was used. `corpus_v1` stays a separate regression fixture.

| doc_id | split | sha256 |
|---|---|---|
| `cv2_a1_quy_che_dao_tao` (academic regulation) | development | `146625142b87d6bb32f8eb75ef133ed380d64ef09efd0d2a123900500ea18fdf` |
| `cv2_a2_huong_dan_thuc_tap` (internship guide) | development | `b8f3a17c44450a8d17a9cea43fc031c013a3ae95deb9405c3de720af53329780` |
| `cv2_a3_tang_giao_van` (TCP/UDP lecture) | development | `4e357acc306226acf2fcd29c96f7efead1c4efc158e14dd6c60aba8a7975479b` |
| `cv2_a4_canh_tac_lua` (rice farming manual) | development | `ef71205bd1e1a633b3bd13c5d538b7264bc317323b52bfb61481034fb0cd04b9` |
| `cv2_a5_an_toan_phong_thi_nghiem` (lab safety rules) | development | `5479f166120d774635945f9deeece0408abd032eeb816806c1410fc696cb6059` |
| `cv2_b1_quy_dinh_thu_vien` (library rules) | test | `57e5096a997a8aeaf8df7ac30baa0a2616fee0d6c9bbd75edc775acb96cc0e40` |
| `cv2_b2_bang_bam` (hash table lecture) | test | `3150fc019562bf6b97d2d4948fd44aba2312949dda259fd27fd2e3e93e7d36e1` |
| `cv2_b3_kho_lanh` (cold storage procedure) | test | `7b4a1a706e5bc46c7722cc2d89e4b7c3c97a59fb5bba351f75372b3b6a9c3fcc` |
| `cv2_b4_so_tay_nhan_vien` (employee handbook) | test | `547e9c10092591e7c06a92a4a9be78f98da1bcede02014e68fbb87c13d578888` |
| `cv2_b5_dien_mat_troi` (solar project report) | test | `e4a492dc2b910988e6dccd7e1f39125cad37cfa86d30e68f8e98d7b415a71c31` |

`corpus_hash` (same algorithm as `freeze_corpus`): `7f286693bfe4c59390b7d4e4f76f8831cd8f691a2f406a549a2f417bc5a38942` (unchanged by the review fixes). `candidate_package_hash`: `ac08a207e73274330e624529f828d1b8c49dba1292105a48b7562378473ebe77` (was `f2d665fc…afb02` at `5668c14`).

**Split.** Documents were written in two self-contained clusters, A and B. Cross-document questions stay inside one cluster. The split was fixed per cluster before any question was written, by `random.Random(20261212).random() < 0.5` → cluster A is `development` (value 0.2701). **The test split is held out**: it must not be used for threshold selection, prompt or rule tuning, or per-item inspection during development (stated in `dataset_manifest.json` → `split_policy.test_use_policy`).

## 2. Counts

| | development | test | total |
|---|---:|---:|---:|
| Questions | 150 | 150 | 300 |
| `needs_human_review` (`label_provenance = pending_human_review`) | 78 | 78 | 156 |
| `ai_draft` (`label_provenance = ai_generated`) | 72 | 72 | 144 |

By `benchmark_category` (identical in both splits, matching spec §3): overview 15, main_points 10, fact 25, detail 15, compare 15, why 10, how 10, locate 10, unanswerable 15, multi_doc 15, out_of_scope_topic_summary 10.

By answerability:

| `answerability_label` | development | test | total | loader `answerability` |
|---|---:|---:|---:|---|
| answerable | 118 | 119 | 237 | answerable |
| partially_answerable | 7 | 6 | 13 | answerable |
| unanswerable (absent fact or false premise) | 10 | 10 | 20 | insufficient_evidence |
| out_of_scope | 10 | 10 | 20 | insufficient_evidence |
| ambiguous | 5 | 5 | 10 | ambiguous |

Non-answerable share (unanswerable, out of scope, ambiguous): 50 of 300 (16.7%), plus 13 partially answerable.

By `question_type`: numeric 57, factoid 34, overview 28, comparison 28, locate 20, main_points 20, causal 20, procedural 20, adversarial_scope_violation 20, multi_hop 16, false_premise 10, unanswerable_absent_fact 10, ambiguous 10, definition 7.

Evidence: 490 verbatim quote spans (34 of them from a second document, on the 30 `multi_doc` items), 400 candidate claims, 4 contradiction candidates (two conditional differences on internship rules, one cross-document direct contradiction on textbook loan time, one deliberate internal inconsistency of 120 versus 118 kWp).

## 3. Checks and tests

| Check | Result |
|---|---|
| `validate_dataset` (existing loader, incl. `validate_candidate_package`) | pass, `candidate_only_valid`, 300 queries |
| `freeze_dataset` | refuses (candidates), as required |
| Every quote is a verbatim single-line substring of the named source file, and offsets match the source unit | 490 of 490 |
| Every span bridges to the production canonical extraction (`evidence.canonical_record_for_document` + `bridge_span_to_canonical`) | 490 of 490 |
| Simulated approve-all review import (synthetic reviewer, `tmp_path` copy) keeps both documents of every `multi_doc` item, all 490 spans, every claim's candidate spans and all 4 pairs; `validate_dataset` passes, including the new reference and candidate cross-checks | pass |
| Unique IDs, 150/150 split, per-category plan per split | pass |
| Document, evidence and selected-document split disjointness | pass |
| Cross-split duplicates: exact match, difflib ratio ≥ 0.85, char 3-gram Jaccard ≥ 0.60 | none (max difflib ratio 0.71, max Jaccard 0.43) |
| `label_source = ai`, no final status, final label files empty, manifest counts match data | pass |
| Builder rebuild reproduces committed files byte for byte; manifest file hashes match the checked-in bytes | pass |

Tests run (`source /home/claude/venvs/env3.sh`, in `BE/`, `python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider`):

- At `5668c14`: `tests/test_mr_r3_dataset_v2.py` 12 passed; full suite 3627 passed, 102 skipped, 0 failed.
- After the review fixes: `tests/test_mr_r3_dataset_v2.py` and `tests/test_mr_r3_dataset_v2_import.py` **25 passed**; full suite **3640 passed, 102 skipped, 0 failed** (233 s). The base figure in the brief (3550) is from an earlier base; the suite was not re-run on `08a088a` alone.
- `tests/test_evaluation_review.py` and `tests/test_evaluation_review_app.py` skip here because `reports/evaluation/datasets/corpus_v1` is not in git. The first one's fixture was changed (pairs of rejected queries are now rejected) but **NOT RUN** for that reason.

## 4. Gaps between spec, task and loader (loader followed)

| Gap | Resolution |
|---|---|
| Loader answerability is `answerable / insufficient_evidence / ambiguous`; the task asks for unanswerable and partially answerable | Loader field kept; finer `answerability_label` added. Partially answerable items are loader-`answerable` with `rubric.unsupported_part`. |
| Task review states `ai_draft / needs_human_review`; loader requires `annotation_status = candidate`; spec uses `label_provenance` | All three stored: `annotation_status = candidate`, `review_status`, `label_provenance` (`pending_human_review` / `ai_generated`). |
| Loader split name is `development`, not `dev` | `development` used. |
| At `5668c14`, `export_review` and `import_review` resolved spans only against the item's own `document_id` | Second-document evidence is stored in `candidate_cross_document_evidence_spans` and in `candidate_canonical_evidence_spans.jsonl` (with `doc_id`). At `5668c14` the importer accepted `multi_doc` items without error but silently dropped the second document's evidence, re-cited their claims to own-document spans while keeping `support_label = full`, and wrote contradiction pairs with span IDs that did not exist; `validate_dataset` still passed. Fixed in this revision (§8). |
| `review.QUERY_TYPES` has no `locate` | `locate` items use `citation-sensitive`; `benchmark_category` keeps the spec category. |
| Markdown has no pages; `evidence.py` uses one `{"type": "document"}` unit for non-PDF/DOCX | Offsets are into the whole-document unit; `source_line` and `section_heading` added for reviewers. |
| `human_review_queries.csv` columns are fixed by `REVIEW_FIELDS`, so it cannot show the review batch or cross-document evidence | Added `review_priority_batch.csv` with all evidence. |

## 5. Not done

- **No human validation.** 0 of 300 items are human-validated or adjudicated. Treat every label as an AI proposal.
- No benchmark, calibration or retrieval run on this set: **NOT RUN** (out of scope for this task; labels are unreviewed).
- `memory_ok` labels and the spec §4 calibration fixture: not drafted; they need a human.
- Summary and mind-map artifact annotations (`candidate_artifact_annotations.jsonl` is empty); `freeze_dataset` requires them.
- R0/R1/R2 indexes, `representation_qrels.jsonl`, `qrel_manifest.json`: not built.

## 6. How a human should review

Follow `DATASET-V2-ANNOTATION-GUIDE.md`. Start with the 156 items in `review_priority_batch.csv`, check each quote against `sources/`, then decide in `human_review_queries.csv`. Do not run systems on test items before the review is done. Import with `python -m evaluation.dataset import-review`. To change items before review, edit `corpus_v2_items.py` and re-run `python -m evaluation.scripts.build_corpus_v2` from `BE/`; the builder refuses to overwrite once human review files exist.

## 7. Limitations

- **AI-written corpus and labels.** The same model wrote the documents and the questions, so the wording of questions follows the wording of the text more closely than real users would. Expect lexical retrieval to look better here than on real uploads.
- **Synthetic, short, clean documents** (about 2,600 to 4,300 characters each, Markdown with headings). No PDFs, scans, tables in images or long documents; spec §2 public documents are absent. Results do not transfer to production document distributions.
- **Fictional facts.** A model answering from world knowledge cannot be right by luck, which is good for faithfulness, but fictional numbers can also look like errors to a reviewer who does not read the source.
- **20 template prompts** (for example "Tóm tắt tài liệu này.") are lexically different across splits but semantically equivalent by design. Leakage checks are lexical and document-level, not semantic.
- **Small corpus** (5 documents per split). Per-category cells hold 10 to 25 items per split, so confidence intervals will be wide.
- **Build-time classifier probe** (`tree_classifier_query_type_at_build`, `tree_is_document_scoped_at_build`) records what `memory/tree.py` returned for each question at build time. It is context, not a label. Two observations: "Các ý chính của tài liệu này là gì?" is classified `overview` (substring rule "tài liệu này là gì"), and "Tóm tắt nội dung chính của nó thành ba ý." is not document-scoped because "thành" is outside the vocabulary. Importing `tree.py` during the build prints the active provider list; it makes no network call.
- **False-premise contract.** The 10 false-premise items follow spec D4 row 9: refusal-style items with no gold evidence, excluded from retrieval metrics, scored as rejecting the premise (`rubric.premise_rejection_expected`). A system that corrects the premise with the document's value is not penalised for the correction, but no metric rewards it either.
- **Claim support is per item, not per claim.** Every candidate claim still cites all quotes of its item. Missing quotes were added to 15 `main_points` and `overview` items; 16 claims with low word overlap remain listed in `review_claim_support_check.csv`. Lexical overlap cannot judge computed conclusions (for example "Chưa được" in `cv2_a1_q26`).

## 8. Review fixes (PR #306 review)

Base `5668c1458fb0392023af9f46803c95b268aaae09`, same branch. All labels stay `label_source = ai`, `annotation_status = candidate`; no label claims human review.

| Finding | Fix |
|---|---|
| P1-1: the documented import path silently dropped the second document of 30 `multi_doc` items, re-cited 60 claims to own-document spans while keeping `full`, and wrote 3 pairs with dangling span IDs; `validate_dataset` passed | `review.import_review` now imports the whole candidate evidence of each approved answerable item (own and cross-document spans, each with its own `doc_id`), keeps candidate span numbers (`_candidate_sNN` → `_sNN`), sets `relevant_doc_ids` from the evidence documents, and checks that every evidence document is approved and in the item's split. A claim without a reviewer correction keeps its candidate spans; a pair's spans are resolved by quote identity. A claim or pair that cites a quote that was not imported (rejected query, non-answerable, corrected away) stops the import before any label file is written. `corrected_evidence_json` may name another document with `doc_id`. Imported queries record `evidence_source` and claims `supporting_span_ids_source`. `export_review` and the review UI now show the second document's quotes, so the reviewer approves what is imported. |
| P1-1: validation did not catch it | New `dataset.validate_references`, run by `validate_dataset`: every span belongs to a known query and to one of its `relevant_doc_ids`; every claim cites existing spans of its own query; every pair cites existing spans; with the candidate package present, an item or claim without a reviewer correction must keep exactly the candidate evidence. `validate_candidate_package` also checks that candidate claims and pairs cite spans of their own query. Three tests rebuild the shape the old importer produced and fail on the old `dataset.py` (checked: `DID NOT RAISE` ×3); three import tests fail on the old `review.py`. |
| P1-1: guide and STATUS described a wrong path | Guide §4 and §6 rewritten (no "import with own-document evidence only" option; pair rule and the 4 pair IDs stated). STATUS §4 corrected. The stale freeze blocker about cross-document import was removed from the manifest. |
| P2-1: false-premise items labelled abstain but the guide scored corrections | One contract, the spec's: refusal-style, retrieval-excluded, `rubric.premise_rejection_expected = true`, and `must_not_include` now names accepting the premise. Guide §5 rewritten. |
| P2-2: overview and main_points claims marked `full` without a quote | 55 verbatim quotes added to 15 items (435 → 490 spans). The rubric note in `cv2_b5_q14` ("Câu trả lời tốt phải nêu…") moved from the answer to the rationale (401 → 400 claims). `review_claim_support_check.csv` lists the 16 remaining low-overlap claims; guide §1 points reviewers at it. |
| Nit: `cv2_a1_q24` compound question | Dropped "và áp dụng từ khi nào". |
| Nit: `cv2_b4_q25` manufactured ambiguity | Replaced with "Nhân viên được làm việc từ xa mấy ngày mỗi tuần?" (official staff after probation: up to 2 days; interns: not allowed). |

Rebuild: `python -m evaluation.scripts.build_corpus_v2 --output /tmp/cv2b` then `diff -r` against the committed package: byte-identical. `test_builder_reproduces_committed_package` passes.

Open risk: `corpus_v1` review imports (owner's machine only) now fail if an approved contradiction pair belongs to a rejected query, and if a `query_candidates.jsonl` item's evidence differs from its rows in `candidate_canonical_evidence_spans.jsonl`. Both are intended refusals; neither path ran here (see §3).
