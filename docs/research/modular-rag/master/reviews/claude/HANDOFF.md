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
| Engineering tasks | SEC-04, SEC-03, SEC-01, SEC-02, COR-02 proposed | Waiting for Dot Business to record owner in TASK-QUEUE ([ENGINEERING-SUPPORT](ENGINEERING-SUPPORT.md)) | Start only after ownership is recorded; separate branch per row |
| Owner record | OD-R4-01..05 | No owner-authored GitHub record (CL-SPEC-013) | Owner's call |

## Restrictions carried

No merge to main, no deploy, no paid API, no hosted SQL writes, no production index/checkpoint/flag changes, no self-approval, no owner-risk acceptance, no unrun results.
