# Review import silently corrupted multi-document gold labels (Round 3, dataset v2, PR #306 review P1-1)

**Root cause.** `review.import_review` built each imported query's evidence from
`candidate_evidence_spans` only (the item's own document), numbered spans `_s01…` in that list's
order, set `relevant_doc_ids = [document_id]`, defaulted every approved claim to all of the query's
imported spans, and mapped contradiction span IDs by string replacement (`_candidate_s` → `_s`)
without checking that the span was imported. `corpus_v2` stores second-document quotes in
`candidate_cross_document_evidence_spans`, so an approve-all import of its 30 `multi_doc` items
dropped 34 spans, re-cited 60 claims to own-document spans with `support_label = full`, and wrote 3
contradiction pairs (all 4 if the multi-document queries were rejected) with span IDs that did not
exist. `validate_dataset` checked fields, statuses and split leakage only, so it passed.

**Fix.** The importer imports the whole candidate evidence (own and cross-document, each span with
its own `doc_id`) in candidate span-table order and keeps candidate span numbers; it checks that
every evidence document is approved and in the item's split; claims keep their candidate spans
unless the reviewer corrects them; claim and pair references are resolved by quote identity, and an
unresolvable one stops the import before any label file is written. `dataset.validate_references`
(run by `validate_dataset`) rejects dangling span references, spans outside `relevant_doc_ids`, and
items or claims whose evidence differs from the candidate without a reviewer correction.

**Prevention.** A label importer must import or refuse every proposed field; it must never narrow
evidence silently. Any reference between label files (claim → span, pair → span) needs a validator
check, and a test that rebuilds the broken shape and expects the validator to fail.

**Regression tests.** `BE/tests/test_mr_r3_dataset_v2_import.py` (import keeps cross-document
evidence; refuses pairs of rejected queries and claims citing removed quotes; three
`test_validation_rejects_*` tests on the old importer's output shape).
