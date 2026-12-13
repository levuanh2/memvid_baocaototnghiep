# PR review ledger — continuation

Reviewer identity: **Codex independent QA**. All reviews are exact-SHA point-in-time results. Shared account prevents formal APPROVE/REQUEST_CHANGES: posted COMMENTs explicitly carry technical verdicts, and are neither GitHub approval nor blocking review. Claude must resolve technical blockers before merge. Codex-authored #301/#302 require Claude or agy independent review.

Base for every reviewed head below: `62673b2d1c5c4196e164e45b7d53291328bc8e33`.

| PR | Exact head | Technical verdict | Posted review |
|---|---|---|---|
| #298 | `30709b51ad00842a735a4c9586434248342269c5` | APPROVE code; exact integrated push CI remains unobserved | [6314698936](https://github.com/levuanh2/memvid_baocaototnghiep/pull/298#pullrequestreview-6314698936) |
| #299 | `bf997b6a4bfdb4aaa9ccc6c39ed6f7ea0bb07326` | REQUEST_CHANGES, PR299-EVAL-AUTH | [6314736859](https://github.com/levuanh2/memvid_baocaototnghiep/pull/299#pullrequestreview-6314736859) |
| #299 | `c7ea9be3fe8fa4291b6fc51ad7d727474fa80023` | REQUEST_CHANGES, auth-ON / graph403 unresolved;20 scope cases pass,3 negative controls pass2 reproductions fail | [6314803395](https://github.com/levuanh2/memvid_baocaototnghiep/pull/299#pullrequestreview-6314803395) |
| #300 | `f421d5b2` (historical; full SHA in raw benchmark) | REQUEST_CHANGES, PR300-MAPPING-01 | [6314693623](https://github.com/levuanh2/memvid_baocaototnghiep/pull/300#pullrequestreview-6314693623) |
| #300 | `3e083b0356bddccb35020af299e6685983e2ab2f` | APPROVE, mapping fix reproduced; 69 tests | [6314736507](https://github.com/levuanh2/memvid_baocaototnghiep/pull/300#pullrequestreview-6314736507) |
| #301 | continuation on Codex QA branch | Draft, independent reviewer required | No self approval |
| #302 | `d886b1bfafab0ccd8bc42513ca0797590fde43ca` | Draft metric fix, 34 passed / 1 skipped | No self approval |

#298: 11 gate tests and 78 independent negative controls (13 required jobs x failure/cancelled/skipped x main/integration) reject bad outcomes; deploy guards survive mutations. Integration concurrency group is separate from main even for same SHA. Deployment is restricted to push/main. Required jobs lack conditional skip paths and continue-on-error gate weakening. At review, PR-event run 49010519669 had jobs running; the integrated push SHA does not yet exist on integration, so do not claim runtime verification of that future commit. Owner must integrate through normal process and inspect every required job on its exact SHA. No merge or branch-protection changes were performed.

Earlier review/access history remains in original review files. Those historical status paragraphs are superseded by this ledger and 16–18 continuation reports.

## Reconciliation on integration `dc01cb74`

**2026-12-13.** Exact integration: `dc01cb74d7d8fc10ab7d83d754ccd9188a911620`.
Existing verdicts above remain historical; they do not apply to later commits.

| PR | Final PR head | Integrated commit | Current evidence |
|---|---|---|---|
| #298 | `30709b51` | `800fd846` | [Integrated push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49014306808): 14/14 jobs succeeded, including the required gate; no production deployment job listed. |
| #299 | `3fa4cd45` | `1a466235` | [Integrated push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49016567394) passed. The evaluation finding was addressed separately by #312. |
| #300 | `c08cc971` | `08a088a1` | [Integrated push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49019234067) passed; both RET-01 cases passed independently at the current integration base. |
| #308 | `5c1925a5` | `81386762` | [Integrated push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49039191656) passed. See independent scope limits below. |
| #310 | `757528ae` | `48047a66` | [Integrated push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49059935947) passed. Shadow parity is not a delivery-time gate. |
| #311 | `ae5ee601` | Open | [Technical REQUEST_CHANGES](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311#pullrequestreview-6317588685); recorded as COMMENT, not a blocking GitHub review. |
| #312 | `845773f7` | `dc01cb74` | [Integrated push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49063437565): 14/14 jobs succeeded. The independent synthetic authorization rejection test passed as an ordinary regression. |

### Baseline xfail reconciliation (9 historical instances)

| Finding | Count | Classification at `dc01cb74` | Next step / removal condition |
|---|---:|---|---|
| RET-01 | 2 | **FIXED.** #300 now finds the authorized synthetic chunk in both oracle cases. | Removed the old conditional marker; preserve both passing cases. |
| EVAL-GRAPH-AUTH-01 | 1 | **FIXED** for the mocked graph rejection contract. #312 surfaces rejected evaluation as invalid, rather than as a measured retrieval miss. | Removed the marker; preserve nonzero return and absence of official aggregates. |
| CACHE-RACE-01 | 1 | **SUPERSEDED** in implementation by #308 epoch fencing; independent multi-worker Redis validation remains **BLOCKED** here. | Keep the marker until a real local Redis test validates the epoch-fenced write/read contract. Do not claim atomic compare-and-write. |
| CACHE-RACE-02 | 1 | **SUPERSEDED** in implementation by #308 versioned buckets; independent Redis-on validation remains **BLOCKED** here. | Keep the marker until positive-store and stale-version rejection controls pass on the same local Redis backend. |
| HITL-SF-01 | 2 | **SUPERSEDED** in implementation by #308 gating under HITL; independent end-to-end Redis-on validation remains **BLOCKED** here. | Keep both markers until the warm and follower paths are independently validated against the current review contract. |
| EVIDENCE-CONSUMER-01 | 1 | **BLOCKED.** #310 implements shadow parity, not publication-time enforcement. #311 is open with review findings. | Keep the marker until the intended gate contract is agreed and independently verified. |
| EVAL-DUP-01 | 1 | **BLOCKED** pending the separately versioned #302 fix. | Keep the conditional marker; recheck once the v2 metric implementation reaches integration. |

Selected local regression run: **34 passed, 1 skipped**. This covered both RET-01 cases, authorization error results, the dataset audit and independent metric oracle, pending/approve/edit/reject HITL behavior, and the Redis-off positive control. The Redis-on parameter skipped without a local Redis service. It ran in an isolated network namespace with a clean environment and offline model settings. An independent full backend run with local PostgreSQL and Redis was **not performed** in this check; historical full-suite counts were not replayed or merged with this result.
