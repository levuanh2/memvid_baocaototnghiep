# Round 3 final ledger

Branch `integ/modular-rag`. Final integration SHA: `9918580a12f42c095ad89358e33b65ac34862681` (see [ROUND3-FINAL-ACCEPTANCE](ROUND3-FINAL-ACCEPTANCE.md)). `main` stays at `dd3427e120c80552851236fbe23e99a039761371`. Nothing in Round 3 was merged to `main` or deployed. **Production release: NO-GO.**

Verdict words: COMMENT reviews posted by agents are technical verdicts, not GitHub approvals. "Independent" means the reviewer is not the PR's author.

## PRs

| PR | Work | Head reviewed / merged | Integration merge | Push CI on the merge | Independent review |
|---|---|---|---|---|---|
| #298 | Full CI on integ pushes (PR-R3-01) | `30709b51` | `800fd846` | 49014306808 pass | Fresh-context Claude helper; author also Claude (1) |
| #299 | AuthorizedScope in the graph, fail closed (PR-R3-02) | `3fa4cd45` | `1a466235` | 49016567394 pass | Fresh-context Claude helper (1); Codex independent QA |
| #300 | Scoped FAISS retrieval (PR-R3-03) | `c08cc971` | `08a088a1` | 49019234067 pass | Fresh-context Claude helper; author also Claude (1) |
| #303 | Evaluation store-path isolation (PR-R3-04) | `d65762cf` | `52f923ad` | 49025700995 pass | Fresh-context Claude helper; author also Claude (1) |
| #304 | Checkpoint lifecycle dry-run and runbook (PR-R3-09) | `5955cfa8` | `15962674` | 49028984209 pass | Fresh-context Claude helper; author also Claude (1) |
| #305 | Opt-in local query trace (PR-R3-10) | `052dea11` | `256c9af7` | 49033968760 pass | Fresh-context Claude helper; author also Claude (1) |
| #306 | Dataset v2 draft, 300 questions, AI-drafted, not human-validated | `3bdca478` | `841a05ad` | 49035017846 pass | Fresh-context Claude helper; author also Claude (1) |
| #307 | torch floor for `.bin` weights; baseline NOT RUN | `ba673f0b` | `3477adf8` | 49036088873 pass | Fresh-context Claude helper; author also Claude (1) |
| #308 | Cache epoch and HITL cache bypass (PR-R3-07) | `5c1925a5` | `81386762` | 49039191656 pass | Fresh-context Claude helper; author also Claude (1) |
| #309 | Memory Tree calibration protocol (NOT RUN), IDX-06 withdrawn (PR-R3-08) | `4d8ac594` | `c40aa2cd` | 49057816935 pass | Fresh-context Claude helper; author also Claude (1) |
| #310 | EvidenceSet shadow consumers (PR-R3-05) | `757528ae` | `48047a66` | 49059935947 pass | Fresh-context Claude helper; author also Claude (1) |
| #312 | Evaluation auth isolation (#299 follow-up) | `845773f7` | `dc01cb74` | 49063437565 pass | Fresh-context Claude helper; author also Claude (1) |
| #302 | Retrieval metric v2 for duplicate ranked ids | `9ca2f0c6` | `7eab0720` | 49088088276 pass | Claude: APPROVE |
| #316 | Cache read confirmation | `5cdacb32` | `08ea5f24` | 49110962236 pass | Claude: APPROVE |
| #317 | Allowlisted query and evaluation diagnostics | `9ace9071` reviewed, `22bd903d` merged | `dc6e739c` | 49113345899 pass | Claude: APPROVE |
| #314 | Evaluation worker process isolation | `c43078d0` reviewed, `9564de81` merged | `100001dd` | 49116382394 pass | Claude: REQUEST CHANGES, then APPROVE on delta |
| #315 | Corpus v2 scope and multi-document audit | `254aef95` / `9b84a9a1` | `0c5d6f62` | 49117903062 pass | Claude: REQUEST CHANGES, then APPROVE on two deltas |
| #301 | Independent scoped retrieval oracle and adversarial QA | `68e71d29` | `38edf619` | 49118883885 pass | Claude: APPROVE |
| #319 | Close CACHE-RACE-01 and EVIDENCE-CONSUMER-01 strict xfails | `583a5bc9` | `5eae7956` | 49120194233 pass | Fresh-context Claude helper: APPROVE; author also Claude (1) |
| #318 | Provenance before query publication | `610bdc7f` | merged into #311's branch, not into integ by itself | n/a | Claude: REQUEST CHANGES twice; fixed on #311 |
| #311 | Deterministic Evidence Safety Gate + publication (PR-R3-06) | `323aadb6` | `9918580a` | 49133309018 pass | Three non-author records, each with its own scope (2) |

(1) These reviews ran in a fresh context with no access to the author's reasoning, but the model is the same as the author's. They are recorded outside the repository and are not GitHub approvals. The owner can ask for an outside review of any of them.

(2) #311 review records, one label each:
- Personal Dot, [review 6320480316](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311#pullrequestreview-6320480316): advisory REQUEST CHANGES at head `5b690bcf`. The review names two bases: the PR base `38edf619`, and `5eae7956` (#319), the integration head at the time, against which it previewed the merge. SI-PD-001 was its one blocking finding.
- Unsigned delta review comment, [issuecomment-7675409659](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311#issuecomment-7675409659): advisory technical PASS for SI-PD-001 at `323aadb6`, delta `87bbeca5..323aadb6` only, 10 offline function-level controls. It names no reviewer; it was not written by the author session.
- Personal Dot, [review 6321096340](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321096340) on this docs PR: scoped post-merge component verification on tree `dd951c07`, three offline fixed-outcome checks. SI-PD-001 fixed. No Flask, HITL, SSE or full-suite run.

None of these is a GitHub approval or a release approval. CI and the author's local runs are separate evidence, listed in [ROUND3-FINAL-ACCEPTANCE](ROUND3-FINAL-ACCEPTANCE.md).

For #317 and #314/#315, the merged head differs from the reviewed head only by an `integ` merge. Each was checked with `git merge-tree`: the merged tree equals the automatic merge of the reviewed head and the integration base.

Not in Round 3: #313 (Round 4 offline prototype, Draft), #320 (Master SPEC, Dot Business), #321 (Personal Dot review ledger).

## Findings fixed during final acceptance

| ID | Where | Fix | Evidence |
|---|---|---|---|
| #318 P1-1 | Citation spellings published as VERIFIED (42 probes) | Combined detector in `_split_answer`, bounded regexes | 84/84 probes withheld; synthetic false positives 0.7% |
| #318 P2-4 | CRAG not-found notice returned 422 | Fixed notice path | `test_mr_r3_evidence_gate_delivery.py` |
| #314 P1 | A grandchild process survived and could forge `aggregate.json` | Codex fix at `c43078d0` | Delta review |
| #315 P1-1, P1-2 | AI labels imported as human-validated; scope derived from gold | Codex fix at `254aef95` | Delta review |
| SI-PD-001 | Terminal INVALID_SCOPE/403 published as INSUFFICIENT/200 under the gate | `terminal_scope_rejection` in `evidence_gate.py` | `test_mr_r3_evidence_gate_terminal_scope.py`, both flag modes |
| CACHE-RACE-01, EVIDENCE-CONSUMER-01 | Two strict xfails | #319, with the original assertions kept | Negative controls: 4, 5 and 16 failures with each fix reverted |

## Open follow-ups (P2, not blocking Round 3 engineering acceptance)

- `redis_client.py` logs `REDIS_URL` at INFO, and `jobs/queue.py` logs `str(exc)` (#317 review P2-4).
- Cache epoch bump failure skips the purge (#319 P2-1). A poisoned retrieval-cache entry gives 403 until its TTL (#319 P2-3). Old entries are not re-checked (#319 P2-5).
- `test_epoch_counter_reset_on_fakeredis_never_revives_an_old_token` skips locally and on CI: `fakeredis` is not in the requirements.
- #316: window when the gate is off, L1 gap, no metrics, fakeredis-only tests.
- #314: `setsid` escape (P2-4); SIGCHLD reap can leave group members (P2-5).
- #302: per-run aggregates lack the metric version; `tinh_lai_aggregate.py --ghi` rewrites archives.
- #301: possible lower-level namespace collision between a raw user id `"public"` and the public cache scope name. On the current ingress `AuthorizedScope` rejects that id (`BE/shared/interfaces/rag.py`) and the route builds the scope before cache keying, so reachability through `/query` is unverified. Typed, disjoint namespaces stay an open follow-up (SEC-03 in the Master SPEC). D3 is a separate blocker for anonymous and public retrieval. No #316 test.
- XB-4: the touch-selection fixture test fails on desktop Firefox and WebKit (no touch emulation); known, open, unchanged by Round 3.
- Seven documented detector limits stay strict xfails in `test_mr_r3_evidence_gate_detection.py` (citations with no keyword, locator, label, chip link or footnote). Accepted for development and local testing only (D2).
- With auth off and a public scope, nothing enforces `selected_sources`. With the gate off, a retriever that ignored the scope would still be served. The owner rejected this (D3 below), so it is an open finding to fix, not an accepted limit.
- Recheck happens near egress. No atomic guarantee across graph, jobs store, Redis and network. Old history is not re-evaluated. Private checkpoint retention is unchanged.

## Owner decisions (Anh, 2026-12-14 Asia/Saigon, 2026-12-13 17:24 UTC)

These record the owner's answers to the questions this ledger listed as open. They are owner decisions, not review verdicts or release approvals. Production release stays **NO-GO**.

| # | Topic | Decision | What it means for the code and the next rounds |
|---|---|---|---|
| D1 | `4e1f8bc2` on #311 (inert Markdown and math) | **KEEP** | Harmless Markdown and math stay checked plain text. No unverified Markdown or HTML renderer is turned on. Safe Markdown and mathematical rendering is a Round 6 item. |
| D2 | Citation detector limits | **Accepted for development and local testing only.** Not accepted as a production release risk. | 0.7% is the false-positive rate on a synthetic set, not a production rate. The seven undetected citation forms stay open findings, and their strict xfails stay until each is really fixed. Next step is research on structured citations and typed answer blocks rather than more regex. |
| D3 | Auth-off public scope | **REJECTED: unchecked public scope is not accepted.** | Authentication and authorization are separate. Anonymous users may retrieve only documents explicitly granted public access, never the whole corpus by default. A scope that cannot be determined fails closed. Local evaluation uses an isolated corpus and scope. The current behaviour (`test_auth_off_public_corpus_is_not_enforced`) is now an open finding to fix, not an accepted boundary. |
| D4 | Human annotation of Dataset v2 | **Prepare human review of the 156 priority questions; status PENDING.** | The owner plans to review and to arrange a cross-checker. Until a person confirms an item it stays PENDING. AI-generated labels are never marked human-validated. Corpus v2 was committed to the repository, so it cannot be called a blind confirmatory test. |
| D5 | Benchmark | **Free models only, local or existing cloud.** | Extra API budget 0. No rented GPU, no paid FPT or Gemini calls, no benchmark on production EC2. Check pinned revisions, checksums, PyTorch loader safety and environment isolation. Benchmark: **NOT RUN** until then. |
| Other | Memory Tree embedding identity | **Stays UNKNOWN** | No relabel, no production index rebuild. |
| Other | Production checkpoint | **Not deleted, not vacuumed** | Unchanged. |
| Other | Production feature flags | **Unchanged** | Redis, HITL, NLI, CRAG and the Adaptive Router stay off in production. |
| Other | Two test contracts replaced in #319 | **Verify they are stronger** | Verified below. |

## The two test contracts #319 replaced

The owner asked for confirmation that the two replacements are stronger than what they replaced. Method: on integ `9918580a`, the old test bodies (from `3e255587`, the #319 base) were run beside the new ones, against the real code and against five code mutations. Local run by Claude (author of #319), Redis and PostgreSQL local, not rerun by a reviewer. Probe files were temporary and are not in the repo.

| Code under test | `test_invalidate_all_never_resets_an_epoch` old / new | `test_out_of_scope_is_non_fatal_and_redacted` old / new |
|---|---|---|
| integ `9918580a` as is | fail / pass | fail / pass |
| `invalidate_all` resets the epoch hash (new nonce) | fail / fail | n/a |
| `invalidate_all` sets the counter back to 0, then bumps (token from before comes back, ABA) | **pass** / fail | n/a |
| `invalidate_all` without the bump (pre-#319 code) | pass / fail | n/a |
| retrieval scope rejection removed (out-of-scope chunk reaches generation) | n/a | **pass** / fail |
| rejection log carries the document stem | n/a | fail / fail |

- **Cache epoch (#308 test).** The old body asserted that the token is unchanged after `invalidate_all`. That was the pre-fence contract; it fails now by design, and it missed the ABA case, the very reset the test name guards against. The new body asserts the same nonce, a counter exactly one higher, and a token that differs from every token handed out before. It catches all three epoch mutations. **Stronger.**
- **Evidence projection (PR-R3-02 test).** The old body asserted that the out-of-scope chunk stays in `retrieved_chunks` and reaches generation: it pinned the leak that EVIDENCE-CONSUMER-01 named, and passes when the fix is removed. The new body keeps the projection's own contract (non-fatal, log redacted) as a unit check, and asserts INVALID_SCOPE/403, empty retrieved lists, a reason-code log, and no chunk text or document stem in the log. **Stronger.**
- Limits of this check: the epoch test runs with Redis on only (`redis_on`), and the ABA case relies on the counter being above 0 before `invalidate_all`, which the test sets up by calling `invalidate_query_caches` first. The graph part of the new projection test no longer shows the projection's warning inside a graph run, because retrieval now stops first.
