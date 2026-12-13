# Corpus v2 candidate integrity and human-review queue

From `BE/`, run `python -m evaluation.scripts.audit_corpus_v2`. It reads the existing
package and prints a JSON report without changing annotations, hashes, or dataset splits.

| Check | Result on `dc01cb74` candidate package |
|---|---:|
| Vietnamese questions | 300 |
| Development / held-out test | 150 / 150 |
| Exact duplicate questions | 0 |
| Near-duplicate pairs (within a split) | 2 |
| Exact/near-duplicate question pairs across splits | 0 |
| Document duplicate groups crossing splits | 0 |
| Verbatim evidence spans | 490 |
| Multi-document items with evidence from at least two selected documents | 30 |
| Cross-document spans | 34 |
| Priority items awaiting human review | 156 |

Answerability proposals: 237 answerable, 13 partially answerable, 10 ambiguous,
20 unanswerable, and 20 out of scope. The JSON includes category counts, pair IDs,
and the fixed lexical similarity thresholds. These are structural checks, not
judgments of semantic correctness or evidence sufficiency.

Use the existing `BE/evaluation/datasets/corpus_v2/review_priority_batch.csv` as
the 156-item queue and `DATASET-V2-ANNOTATION-GUIDE.md` for entering real decisions
in the full review workspace. Do not treat that prioritization sheet as importable
review decisions. Leave held-out test samples out of router/threshold tuning.
