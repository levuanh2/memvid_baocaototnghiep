# Committed review CSVs lose their CRLF bytes under `* text=auto` (Round 3, dataset v2)

**Root cause.** `review.export_review` writes `human_review_*.csv` with the `csv` module's default
`\r\n` row ends, and `candidate_package_file_hashes` in `dataset_manifest.json` hash those exact
bytes. The repo's root `.gitattributes` has `* text=auto`, so `git add` stores the CSVs with LF.
A fresh checkout then has different bytes, and `review.import_review` fails with "candidate
proposal history changed after export". `corpus_v1` never hit this because `reports/` is
git-ignored; `corpus_v2` is the first committed review package.

**Fix.** `BE/evaluation/datasets/corpus_v2/.gitattributes` sets `*.csv -text -whitespace`, so git
keeps the bytes as written and `git diff --check` does not flag the CR.

**Prevention.** Any committed dataset that hashes exported CSVs needs the same attribute. Check
with `git ls-files --eol <dir>/*.csv` (index must show `crlf` or `mixed`, not `lf`).

**Regression test.** `BE/tests/test_mr_r3_dataset_v2.py::test_manifest_file_hashes_match_working_tree`
and `::test_builder_reproduces_committed_package`.
