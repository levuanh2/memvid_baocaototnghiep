# THESIS-D1 receipts, Claude lane (D01, D03a, D03b, D06, D08, D09, D11)

Product source: defense pin `96817c0f0498d1498642b08c95440bf780068878`, unchanged. This branch adds one test file
(`BE/tests/test_thesis_d1_claude_cases.py`) and these receipts; it is evidence only and is not for merge.

Environment: disposable local machine, Python 3.11, PostgreSQL 16 test database, local Redis, synthetic data, no LLM,
no network provider, 0 paid API. Run on 26 Dec 2026, about 18:30 UTC.

Env prefix used for every row (test database on localhost only):

    SKIP_MODEL_LOAD=1 MEMVID_DISABLE_LC_DEFAULTS=1 TEST_DATABASE_URL=<local test db> REDIS_URL=redis://localhost:6379/0

From `BE/`, each row is `python -m pytest -p no:cacheprovider -q --junitxml=<case>.xml <tests>`:

| Case | Tests | JUnit | tests / fail / skip |
|---|---|---|---|
| D01 | `test_thesis_d1_claude_cases.py::test_d01_*` (2), `test_auth.py::{test_expired_token_returns_none,test_me_tampered_token,test_token_version_bump_invalidates,test_refresh_rejected_after_token_revoked}`, `test_auth_hardening.py` | D01.xml | 22 / 0 / 0 |
| D03a | `test_documents_api.py::test_soft_delete_hides_document_but_keeps_chunks`, `test_mr_r3_cache_epoch.py`, `test_mr_pr1a_correctness.py::test_delete_routes_call_invalidation`, `test_review_history_document_delete.py`, `test_stem_tenant_isolation.py` | D03a.xml | 51 / 0 / 2 |
| D03b | `test_thesis_d1_claude_cases.py::test_d03b_*` (2), `test_documents_api.py::test_reingest_replaces_structure_instead_of_duplicating`, `test_mr_pr1a_correctness.py::test_cache_key_carries_both_index_versions` | D03b.xml | 4 / 0 / 0 |
| D06 | `test_quiz_generation.py`, `test_ai_validation.py`, `test_fake_llm.py` | D06.xml | 44 / 0 / 0 |
| D08 | `test_thesis_d1_claude_cases.py::test_d08_*` (1), `test_mindmap_export_api.py`, `test_mindmap_export_visible_scope.py` | D08.xml | 98 / 0 / 0 |
| D09 | `test_review_plan_archive.py`, `test_archive_contract.py`, `test_review_item_archive_guard.py` | D09.xml | 41 / 0 / 0 |
| D11 | `test_thesis_d1_claude_cases.py::test_d11_*` (2), `test_studymap_generate.py`, `test_mindmap_source_match.py`, `test_jsonrepair.py` | D11.xml | 24 / 0 / 0 |

The two D03a skips are `FLUSHDB` on the default Redis db and `fakeredis` not installed.

Scope limits, as Personal Dot's source review 8106971698 notes: D03b rewrites chunks through the repository and a
controlled map pipeline, not a full re-ingest through the embedding index. D11 feeds structured nodes from a fake
pipeline; raw malformed JSON is covered only by the existing `test_jsonrepair.py` and `test_mindmap_source_match.py`
repair tests. All rows are unit, component or API level; none is a browser or full end-to-end run.

SHA256 of each file is in `SHA256SUMS`.
