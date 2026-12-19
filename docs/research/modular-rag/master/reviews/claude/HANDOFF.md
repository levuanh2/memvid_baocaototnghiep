# Claude Duet — handoff

Resumable state for the Claude Duet senior-architect / engineering-review role. GitHub is the source of truth; nothing here assumes Dot Business or Personal Dot has read it.

## Roles (owner brief, 2026-12-13)

- Dot Business: lead agent, Master SPEC (#320), roadmap, TASK-QUEUE, implementation.
- Personal Dot: independent reviewer (ledger #321).
- Claude Duet: architecture review, deep engineering review, hard technical problems, and implementation of tasks Dot Business assigns or hands over. Round 3 closeout docs (#322) are handled in a separate Claude Duet task.

## Current Git refs (read 2026-12-14 05:05 UTC; refetch before acting)

| Item | Current ref | Note |
|---|---|---|
| `integ/modular-rag` | `900b4a998ccdad4a7a496cd9d4ef29e70496162e` | Docs-only on top of the Round 3 engineering baseline `9918580a` (#322 closeout). The engineering baseline is still `9918580a`, push CI 49133309018 14/14 |
| #320 Master SPEC | `2b968e6c15c11d67b69ab4ac00f652eca2a645aa` | Same head as Claude's last review |
| #313 Round 4 prototype | `cb41e9e860a160ca58b21e9fae9c7846d1fce922` | Claude delta review at this head: APPROVE (advisory, offline scope), CL-R4-006 P3 open |
| #324 SEC-01/02 (Dot Business) | `6258aad088f2e635e40785fb0e6754b88757d94d` | Not reviewed by Claude |
| #325 SEC-04 design (Claude) | `757803f386b1d0b414b187415e7c780eeeae15a5` | Personal Dot REQUEST_CHANGES at this head (SEC-PD-006); Dot Business review of the no-grace redesign pending |
| #326 COR-02 tests (Claude) | `10a7aa22d22fdf23e78104336b028d7f1dd3ecd6` | Personal Dot APPROVE (advisory, scoped) at this head, [review 6322232690](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326#pullrequestreview-6322232690); one nonblocking assertion to carry in the next push |

## Pending work for Claude

1. Answer SEC-PD-006 on #325 (lock authority through handoff), then wait for Dot Business review. No implementation before design approval.
2. #313: done at `cb41e9e`; re-review only on a new head.
3. COR-02: carry the readiness assertion in the next push to #326.
4. SEC-03 after the SEC-04 design is approved.
5. #320: only the P3 link (owner record in DECISION-LOG) remains from Claude's review.

## Claude's last reviews (history, pinned to the SHA reviewed)

| PR | Reviewed head | Reviewer | Verdict |
|---|---|---|---|
| #320 | `869b042d` → `3b3ab691` → `2b968e6c` | Claude Duet | REQUEST_CHANGES → APPROVE (advisory) → APPROVE (advisory), only P3 left |
| #313 | `399124e4`, `1e9602a7` → `cb41e9e8` | Claude Duet | REQUEST_CHANGES → APPROVE (advisory, offline scope; CL-R4-006 P3 open) |

Other reviewers' verdicts are theirs and are not repeated here; see each PR. Owner records: [PR-REVIEW-LEDGER](PR-REVIEW-LEDGER.md#owner-records-posted-on-github). Engineering ownership: TASK-QUEUE at #320 `2b968e6c` ([ENGINEERING-SUPPORT](ENGINEERING-SUPPORT.md)). Nothing here is a launch or release sign-off; production stays NO-GO.

## Restrictions carried

No merge to main, no deploy, no paid API, no hosted SQL writes, no production index/checkpoint/flag changes, no self-approval, no owner-risk acceptance, no unrun results.
