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
| #320 Master SPEC | head `869b042d`, base `5eae7956` | Claude REQUEST_CHANGES (CL-SPEC-001..011) | Delta review when Dot Business pushes a new head |
| #313 Round 4 prototype | head `399124e4` | Review in progress | Post review; see ledger |
| Engineering tasks | none claimed | Not in TASK-QUEUE yet (CL-SPEC-011) | Propose taking tasks on GitHub after TASK-QUEUE has rows; do not start before ownership is agreed |

## Restrictions carried

No merge to main, no deploy, no paid API, no hosted SQL writes, no production index/checkpoint/flag changes, no self-approval, no owner-risk acceptance, no unrun results.
