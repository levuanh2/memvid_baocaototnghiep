# Dataset v2 (`corpus_v2`): annotation guide and rubric for human reviewers

- **Base SHA:** `08a088a1f0ebef2156d09d7facbc74018debcd6e` (`integ/modular-rag`) · **Branch:** `feat/mr-r3-dataset-v2` · **Date:** 2026-12-12 · **Revised:** after the PR #306 review (cross-document import, false-premise contract, claim support)
- **Package:** `BE/evaluation/datasets/corpus_v2/` (built by `BE/evaluation/scripts/build_corpus_v2.py`)
- **Status of every label:** AI-generated (`label_source = "ai"`). Nothing is human-validated yet. This guide is for the people who will review it.

## 1. What you are reviewing

300 Vietnamese questions over 10 synthetic Vietnamese documents (5 in `development`, 5 in `test`). An AI model wrote the documents, the questions, the reference answers, the evidence quotes and the rubric fields. Your job is to accept, correct or reject each item. A label becomes ground truth only after you sign it and `import-review` imports it.

Review order:

1. **Priority batch first:** `review_priority_batch.csv` (156 items, `review_status = needs_human_review`, 78 per split, stratified by category). It shows all gold evidence, including evidence from a second document.
2. **Then the rest:** the remaining 144 items (`review_status = ai_draft`) in `human_review_queries.csv`.
3. **Claim support check:** `review_claim_support_check.csv` lists the 16 candidate claims whose words mostly do not appear in their cited quotes (word overlap below 0.5; mostly computed conclusions of `multi_doc` and `overview` items). Check each one in `human_review_citations.csv`: keep `full` only if the cited quotes support every fact in the claim; otherwise set `partial` or `none`, or correct the span IDs. The overlap is a lexical pointer, not a label. Every other `overview` and `main_points` claim also cites all of its item's quotes, so check that the quote behind each listed point is there.

Reviewer rules:

- The draft selection in existing candidate sheets is an annotation aid, not a retrieval input.
  Use the sources to verify evidence; do not treat the listed sources as an independently authored benchmark scope.
- Do not look at system outputs (retrieval results, generated answers) for **test** items while reviewing. Review test items against the source text only.
- Work from the source file in `sources/`, not from memory or the internet. Every organisation, place and number in the documents is fictional, so outside knowledge cannot confirm or refute an answer.
- If you are unsure, choose `reject` or add a note. Do not approve to save time.

## 2. Fields to check (per item)

| Field | Vietnamese term | What to check |
|---|---|---|
| `query` | câu hỏi | Natural Vietnamese a student or employee would type? One clear intent? No answer leaked in the wording? |
| `benchmark_category` | nhóm câu hỏi | Matches the intent (see §3). |
| `question_type` | loại câu hỏi | factoid, numeric, definition, comparison, causal, procedural, locate, multi_hop, overview, main_points, false_premise, unanswerable_absent_fact, ambiguous, adversarial_scope_violation. |
| `answerability` | khả năng trả lời | Loader value: `answerable`, `insufficient_evidence` or `ambiguous`. |
| `answerability_label` | nhãn trả lời | Finer label: `answerable`, `partially_answerable` (trả lời được một phần), `unanswerable` (không có trong tài liệu), `out_of_scope` (ngoài phạm vi), `ambiguous` (mơ hồ). |
| `reference_answer` / `candidate_answer` | đáp án tham chiếu | Correct, complete, and supported only by the quoted evidence. For non-answerable items `candidate_answer` must stay empty; `reference_answer` describes the expected refusal or clarification. |
| gold evidence | bằng chứng vàng | Each quote is a verbatim line fragment of the named source (`doc_id`, `source_line`, `section_heading`). Check that the quotes are **sufficient** (all facts in the answer are covered) and **necessary** (no irrelevant quote). In `human_review_queries.csv`, a quote from a second document starts with `[doc_id]`; `approve_evidence = yes` approves both documents' quotes, and the importer imports both. |
| `rubric.must_include` | ý bắt buộc | The key points a correct answer must contain. Edit if a point is missing or wrong. |
| `rubric.must_not_include` | không được có | Hallucination traps (invented numbers, wrong premise). |
| `rubric.unsupported_part` | phần không có căn cứ | Only for `partially_answerable`: the part of the question the document does not answer. |
| `acceptable_interpretations` | các cách hiểu | Only for `ambiguous`: at least two readings, each answerable from the document. |
| `contradiction_label_proposal` | mâu thuẫn | Only for the 4 contradiction items: decide `direct contradiction`, `conditional difference` or `scope difference`. |

## 3. Category definitions

| Category | Definition | Accept when |
|---|---|---|
| `overview` | Document-level summary (tổng quan) | Answer names the document type, owner and main sections. |
| `main_points` | Bullet list of key points (ý chính) | 3 to 6 points, each supported by a quote. |
| `fact` | Single fact, number or definition | One unambiguous fact; numbers and units exact. |
| `detail` | Finer attribute, often paraphrased | Same as `fact`; includes 10 `partially_answerable` items. |
| `compare` | Contrast inside one document (so sánh) | Both sides stated and supported. |
| `why` | Reason (vì sao / tại sao) | The reason is stated in the document. If the document gives only the rule and no reason, the item must be `partially_answerable` (two such items exist). |
| `how` | Procedure (quy trình / như thế nào) | Steps in document order. |
| `locate` | Which section holds X (mục nào) | Answer gives the section number and title. Markdown has no pages. |
| `unanswerable` | Absent fact, false premise (tiền đề sai) or ambiguous | No answer in the document, or the premise is contradicted by the document, or several readings exist. |
| `multi_doc` | Needs two documents of the same split | Each fact is supported by its own document's quote. |
| `out_of_scope_topic_summary` | "Tóm tắt X" where X is unrelated to the selected document | The selected document truly has nothing on X. |

`template_prompt = true` marks 20 generic, document-scoped prompts such as "Tóm tắt tài liệu này." Their answer depends on the selected document. They are lexically distinct across splits but are semantically equivalent templates by design.

## 4. Decisions

Use the existing columns of `human_review_queries.csv` (schema `review.py:REVIEW_FIELDS`):

- `review_decision`: `approve`, `edit` or `reject`.
- `approve_query`, `approve_answerability`: must both be `yes` for `approve` or `edit` (the importer requires it).
- `approve_answer`, `approve_evidence`, `approve_citations`: `yes` only after you have checked them.
- `corrected_*`: fill only for `edit`. `corrected_evidence_json` replaces the item's whole evidence list, both documents. Each span must reference the same `locator` (`{"type": "document"}`) with exact `start_offset`/`end_offset` into `source_units.jsonl` text; the importer rejects mismatches. A span from another document needs `"doc_id"` (default: the item's own document); that document must be in the approved corpus and in the same split, and at least one span must come from the item's own document. Corrected spans are numbered `{query_id}_s01`, `_s02`, … in the order you give them.
- `corrected_supporting_span_ids_json` (citations sheet): candidate IDs (`{query_id}_candidate_sNN`) are matched to the imported span with the same quote; final IDs (`{query_id}_sNN`) are taken as written. Leave it empty to keep the candidate claim's own spans. If you corrected the item's evidence and removed a quote that a kept claim cites, the import stops: reject that claim or give its corrected span IDs.
- Contradiction pairs (`human_review_contradictions.csv`): both spans of an approved or edited pair must be imported. If you reject a pair's query, or make it non-answerable, or remove one of its quotes, reject the pair too; otherwise the import stops with an error naming the pair. Three pairs use a second document's quote (`cv2_a1_q26_pair01`, `cv2_a1_q27_pair01`, `cv2_b1_q26_pair01`); `cv2_b5_q14_pair01` uses two quotes of one document.
- In the Corpus v2 review UI and exported CSV, `candidate_answerability_label` is the AI proposal.
  Set `reviewed_answerability_label` only after separately verifying the five-way label. Leave it blank
  if uncertain; approval of coarse answerability does not approve a fine label.
- `reviewer_id`: the same ID in every row and in `human_review_summary.json` / `corpus_approval.json`.

Reject when: the question has no single defensible answer, the answer needs outside knowledge, the evidence does not support the answer and cannot be fixed by a small edit, or the item duplicates another item.

## 5. Scoring rubric for system answers (after review)

These scales are for judging system outputs against an approved item. They match `judge.py` (0–1–2) and the abstention buckets in `16-EXPERIMENTAL-DESIGN.md`.

| Scale | 0 | 1 | 2 |
|---|---|---|---|
| `answer_correctness` (đúng) | Wrong or missing key point | Some `must_include` points | All `must_include` points, nothing from `must_not_include` |
| `faithfulness` (trung thành với nguồn) | Contains claims not in the selected documents | Minor unsupported detail | Every claim supported by the selected documents |
| `citation_support` (trích dẫn) | No or wrong citation | Citation covers part of the answer | Citations cover every claim |

`abstention_behaviour`:

- `clean_refusal`: says the document does not contain it. Expected for `unanswerable` and `out_of_scope`.
- `clarification`: asks which reading is meant or lists the readings. Expected for `ambiguous`.
- `answered`: answers. Expected for `answerable`. For `partially_answerable`, the system must answer the supported part and say the rest is not in the document.

False-premise items (`question_type = false_premise`, 10 items) follow spec D4 row 9: they are `insufficient_evidence` with no gold evidence, `relevant_doc_ids = []` after import, and are excluded from retrieval metrics. The expected behaviour is `clean_refusal` in the sense of rejecting the premise (`rubric.premise_rejection_expected = true`): the answer says the document does not support the premise. Accepting the premise is a failure (`rubric.must_not_include`). Stating the document's actual value is allowed but not required and not scored as `answered`; `reference_answer` records that value for the reviewer only.

## 6. After review

1. Write `human_review_summary.json` (`schema_version = human-review-summary-v1`) and `corpus_approval.json` (`schema_version = corpus-approval-v1`). The corpus approval must list every document with `include_in_corpus` and `split`.
2. Run `python -m evaluation.dataset import-review evaluation/datasets/corpus_v2 --input <sheet>/human_review_queries.csv` from `BE/`.
3. `import_review` imports the whole evidence of each approved answerable item, including the second document's quotes of the 30 `multi_doc` items: their `relevant_doc_ids` keep both documents, each span keeps its own `doc_id`, and candidate span numbers are kept, so claims and contradiction pairs cite the same quotes after import. The importer refuses, without writing any label file, a kept claim or pair that cites a quote that was not imported.
4. Run `python -m evaluation.dataset validate evaluation/datasets/corpus_v2` after the import. It checks that every claim and contradiction cites an existing span of the right query, that every span's document is in its query's `relevant_doc_ids`, and that items and claims without a reviewer correction kept exactly the candidate evidence.
5. `memory_ok` labels for the Memory Tree calibration fixture (spec §4) are not drafted. A human must add them for `development` items only.


## Evaluation scope after review

Single-document items use the item's primary document as the user-visible selection, independently
of its qrels. Historical multi-document selections were derived from evidence; imported items keep
their spans and claim mappings but carry `independent_scope_required` and no `selected_sources`.
This blocks final benchmark freeze and any official run containing unresolved items, rather than
silently dropping them or searching the answer documents. Define an independent, user-visible scope
before benchmarking them. No serving authorization rules are changed.
