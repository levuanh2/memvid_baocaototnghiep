# Corpus v2 review import leaked evidence-selected scope and fine-label provenance

The old candidate package used `relevant or [doc_id]` for its annotation worksheet.
Forwarding that list as evaluation input leaked the relevant documents. The importer now
uses the primary document for structurally single-source queries. It keeps multi-document
gold evidence but emits no corresponding execution scope, and final benchmark freeze
and preflight reject the unresolved scope. Supplying gold qrels cannot clear the block.

A binary approval of coarse answerability also did not verify the AI's five-way label.
Reviewer and candidate labels now occupy separate fields; older coarse-only approvals
leave the fine label unverified. Validation checks these contracts by corpus identity, so
removing candidate artifacts from a frozen copy does not disable the checks.

Regression: `BE/tests/test_mr_r3_corpus_v2_review_provenance.py` round-trips a synthetic
development review and checks both blocks without evaluating held-out items.
