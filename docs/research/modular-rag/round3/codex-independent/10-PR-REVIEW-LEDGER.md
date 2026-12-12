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
