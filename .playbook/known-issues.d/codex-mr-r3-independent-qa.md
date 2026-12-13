# Independent QA findings — Round 3 (2026-12-13)

Base: 62673b2d1c5c4196e164e45b7d53291328bc8e33. No production fix in this QA change.

- RET-01: scoped legacy FAISS misses the only authorized row after 40/1,000 unauthorized rows. Real IndexFlatL2 reproduction: test_codex_scoped_oracle.py.
- CACHE-RACE-01/02: semantic_store can resurrect an answer after invalidation or place old-index evidence in a current bucket. Event-scheduled synthetic Redis reproduction: test_codex_races.py.
- EVIDENCE-CONSUMER-01: failed projection alone does not gate legacy generation; this is a known Round 2 seam limit, not a demonstrated authenticated endpoint leak.
- EVAL-DUP-01: duplicate ranked IDs inflate recall above 1. Reproduction: test_codex_checkpoint_metrics.py.
- PR299-EVAL-AUTH: at f961f59a7a58af037b6187f77235503e79646e24, host AUTH_PROTECT_APP_APIS=true blocks public graph evaluation. Independent test passes on base, fails on PR. Author fix and delta review pending.

Six baseline known-failure cases are strict xfails. Running the exact cases with --runxfail produces six failures; they are not counted as passes. New tests deny socket connections. Full-suite verification remains blocked after automatic review identified external Supabase risk; no full PASS is claimed.

Reports/reproductions: docs/research/modular-rag/round3/codex-independent/.
