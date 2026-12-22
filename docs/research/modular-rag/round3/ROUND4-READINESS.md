# Round 4 readiness

Round 4 is led by Dot Business. The plan, roadmap and task queue live in the Master SPEC ([#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320), `docs/research/modular-rag/master/`). This page only records what Round 3 hands over and what still blocks Round 4. It defines no Round 4 task of its own.

Starting point: `integ/modular-rag` at `9918580a12f42c095ad89358e33b65ac34862681`, accepted as described in [ROUND3-FINAL-ACCEPTANCE](ROUND3-FINAL-ACCEPTANCE.md). Production release: **NO-GO**.

## What Round 3 hands over

| Area | State on `9918580a12f42c095ad89358e33b65ac34862681` | Default |
|---|---|---|
| CI | Full CI on every `integ` push, 14 jobs, no deploy job | on |
| AuthorizedScope | Route-built scope in the graph; fails closed on a missing or foreign scope | on |
| Scoped FAISS | Search inside the verified source selection | on |
| Retrieval-evidence scope check (#319) | Out-of-scope chunks end the graph with INVALID_SCOPE/403 before generation, cache or history | on when a scope is enforced |
| Evidence Safety Gate (#311) | INVALID_SCOPE > STALE > INSUFFICIENT > UNVERIFIED > VERIFIED_PROVENANCE; checked plain-text publication | **off** (`RAG_EVIDENCE_SET`, `RAG_EVIDENCE_GATE`) |
| Cache | Epoch on L1/L2/retrieval; read confirmation; HITL bypass | on |
| Evaluation | Store-path, auth and worker-process isolation; metric v2 | offline only |
| Dataset v2 | 300 AI-drafted Vietnamese questions; 156 marked for human review | not human-validated |
| Diagnostics | Allowlisted query and evaluation logs; opt-in local trace | on (allowlist) |

## Inputs for Round 4, as evidence and not as conclusions

- **#313** is a Draft, offline shadow router prototype. It is not integrated and does not serve traffic. It stays off Round 3 and should only be synced to `9918580a12f42c095ad89358e33b65ac34862681` after this acceptance, as TASK-QUEUE R4-02 says.
- Codex's audit of the router labels found 66 disagreements: 38 router errors, 21 label errors and 7 unresolved. The comparison that holds is 80/135 against v0's 69/135 on the same corrected development subset. The 95/150 and 11/25 overview figures are not independent router accuracy over the whole dataset.
- No real-model benchmark ran in Round 3. Baseline and Memory Tree calibration are **NOT RUN**. No RAG quality claim can be made from Round 3.

## Blockers carried into Round 4

| Blocker | Why it matters | Who |
|---|---|---|
| Human review of the 156 Dataset v2 items (D4: PENDING) | Any routing, claim-support or citation-quality conclusion needs human labels. AI labels are never marked human-validated, and corpus v2 is not a blind confirmatory test | Owner reviews and arranges a cross-checker |
| Pinned benchmark environment (models, index, dataset) | Quality, latency and cost comparisons | D5: free models, local or existing cloud; API budget 0; no rented GPU, paid FPT or Gemini, or production EC2; check pinned revisions, checksums, PyTorch loader safety and isolation |
| Auth-off public scope (D3: unchecked scope rejected) | Anonymous users must get only explicitly public documents; an undetermined scope fails closed; local evaluation uses an isolated corpus and scope | Fix belongs to the Round 4+ plan in the Master SPEC |
| Memory Tree embedding identity UNKNOWN | No relabel from dimension, no production index rebuild | Owner |
| Gate limits (seven undetected citation forms, recheck near egress, no cross-store atomicity) | D2: accepted for development and local testing only, not as a production risk; strict xfails stay; structured citations and typed answer blocks to be researched | Owner, with an independent review |
| Rendering | D1: `4e1f8bc2` kept, answers stay checked plain text; safe Markdown and math rendering is Round 6 | Master SPEC |
| Production flags | Redis, HITL, NLI, CRAG and the Adaptive Router stay off in production | Owner |

## Rules that still hold

No merge to `main`, no deploy, no paid API, no hosted SQL, no production index rebuild, no Memory Tree relabel, no deleting or vacuuming production checkpoints, no Cloudflare or Render change, no bypassing branch protection, no weakening release gates. Do not turn the Adaptive Router on in production.

## Claude's part in Round 4

Architecture and code review, and help on hard technical blockers, when asked. Claude does not take Round 4 implementation tasks that Dot Business owns. Reviews go on the exact head with severity, location, evidence and acceptance criteria.
