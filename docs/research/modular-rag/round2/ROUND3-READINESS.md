# Round 2 → Round 3 readiness

Verdict: **Round 3 can start on the contracts and adapters, but not on production claims.** Round 2 did not measure anything in production (D1 not run; `node_logs` holds no graph rows since 2026-12-07) and did not produce new local metrics (models not downloaded, see LOCAL-BASELINE-RESULTS).

## Preconditions

| # | Precondition | State | Owner of next step |
|---|---|---|---|
| R1 | Round 2 PRs merged into `integ/modular-rag` with green CI on the latest SHA | done: #285–#293 merged (integ `18a6b662`) | — |
| R2 | Contracts (PR-2) reviewed, frozen for Round 3 | APPROVE (agy, `acf57eaa`) | — |
| R3 | Adapters project legacy state behind `RAG_EVIDENCE_SET`, parity-tested incl. checkpoint + HITL | #291 merged, agy delta APPROVE | — |
| R4 | Real graph can be evaluated without touching production stores | #292 merged, agy delta APPROVE (`cache_facade` default still bound to the module object: known limit) | — |
| R5 | Local baseline (config B) and Memory Tree threshold | **NOT RUN**: owner runs it later with Claude Duet | owner |
| R6 | Dataset v2 (300 questions, ≥150 PENDING HUMAN REVIEW) | spec only | owner + annotators |
| R7 | Owner decisions O1 (Memory Tree label), O2 (PR-1c routing at release), O3 (D1 production run) | open | owner |

## Carried findings (not fixed in Round 2, by design)

| Finding | Why deferred | Round 3 action |
|---|---|---|
| RET-01: FAISS filters by scope after a global top-K | needs a measured fix; Memory Tree already has `_be_rong_tim` | size `fetch_k` by the allowed fraction; oracle-recall test (INDEX-INTEGRITY) |
| GEN-01 remainder: Memory Tree answers skip rerank/NLI/CRAG | D5: minimal mitigation only | one VerificationStage for every answering path |
| Memory Tree lexical gate | heuristic with known limits (Codex review rounds 1–4) | replace with a calibrated `MEMORY_TREE_MIN_SIMILARITY` from the dev split |
| Redis L2 generation bypass | production has no Redis | generation or Redis epoch in `_bucket_id` / `_retrieval_key`, plus a re-check inside `semantic_store`, **before** setting `REDIS_URL` |
| `checkpoints.sqlite` 309 MB, 99.2 % free pages | D6: no delete, no automatic VACUUM | owner-approved offline `VACUUM INTO` in a maintenance window |
| Route wiring of `AuthorizedScope` into graph state | PR-4a may stop short if ownership logic must change | single construction point after ownership checks in `/query` |
| Probe hygiene | the 2026-12-11 probe created SQLite sidecars | production reads use `immutable=1` or a temp copy, with `ls` before and after |

## Still forbidden in Round 3 unless the owner changes the brief

Production deploy or merge to `main` without a release approval; rebuilding or deleting the production index or checkpoints; paid API calls without a budget; enabling Redis or HITL while the bypasses above are open; new production tracing before review.

## Thesis wording (D7)

Every local result must carry: "Kết quả trên cấu hình nghiên cứu sử dụng embedding và reranker local, không đại diện trực tiếp cho cấu hình production StudyMap." The sentence has been added to `docs/KET_QUA_THUC_NGHIEM.md`; no old number was changed.
