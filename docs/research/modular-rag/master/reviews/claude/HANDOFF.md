# Claude Duet — handoff

Resumable state for the Claude Duet senior-architect / engineering-review role. GitHub is the source of truth; nothing here assumes Dot Business or Personal Dot has read it.

## Roles (owner brief, 2026-12-13)

- Dot Business: lead agent, Master SPEC (#320), roadmap, TASK-QUEUE, implementation.
- Personal Dot: independent reviewer (ledger #321).
- Claude Duet: architecture review, deep engineering review, hard technical problems, and implementation of tasks Dot Business assigns or hands over. Round 3 closeout docs (#322) are handled in a separate Claude Duet task.

## State

| Item | Exact ref | Status | Next |
|---|---|---|---|
| Integration | `9918580a12f42c095ad89358e33b65ac34862681` | Round 3 engineering pass, push CI 49133309018 14/14 | Refetch before each step |
| #320 Master SPEC | head `3b3ab691`, base `9918580a` | Claude APPROVE (advisory) on delta; residual CL-SPEC-012/013 P2, 014 P3 | Delta review on any new head |
| #313 Round 4 prototype | head `1e9602a7` | Claude REQUEST_CHANGES (CL-R4-001 scope→G, CL-R4-002 G as route) | Re-review when CL-R4-001/002 change |
| Engineering tasks | TASK-QUEUE at #320 `2b968e6c` | Claude owns SEC-04 (design + isolated checks), SEC-03 (after SEC-04 design), COR-02 (fixture). SEC-01/02 are Dot Business's #324 | SEC-04 design in Draft #325 (redesigned @2630137 for owner Q5 (no grace window), waiting for Dot Business review); next: design re-review, then S1-S5 only after design approval; COR-02 fixture in Draft #326, waiting for review ([ENGINEERING-SUPPORT](ENGINEERING-SUPPORT.md)) |
| Owner record | OD-R4-01..05 | Posted by owner request as #320 comment 7678461342 (owner's own words) | Closes CL-SPEC-013 once SPEC links it |
| #320 delta | head `2b968e6c` | Claude APPROVE (advisory); only P3 left: link owner comment in DECISION-LOG | Delta review on any new head |

## Restrictions carried

No merge to main, no deploy, no paid API, no hosted SQL writes, no production index/checkpoint/flag changes, no self-approval, no owner-risk acceptance, no unrun results.
