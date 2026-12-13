# SEC-04 · Auth-off document authorization (design proposal)

Status: **PROPOSED, design only.** Owner of this proposal: Claude Duet (TASK-QUEUE SEC-04, #320 at `2b968e6c`). Implementation waits for design review by Dot Business and Personal Dot. Nothing here changes a flag, a deployment or production data.

AS-IS: `integ/modular-rag@9918580a12f42c095ad89358e33b65ac34862681`.
Owner decision: OD-R4-03 / D3, recorded by the owner on [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7678461342).

## 1. Problem, from the code

With `AUTH_PROTECT_APP_APIS` off (the default in `BE/.env.example` L414), the app runs in an "open mode" in which authentication being off also switches authorization off:

| Path at `9918580a` | Open-mode behavior |
|---|---|
| `main._resolve_owned_query_sources` L1731-L1757 | Client source list passes through unchecked; nothing picked → every registry stem (`owned_stems` returns all rows when protection is off). |
| `main._load_source_registry` L1377-L1389 | A database error returns `{}`; in open mode that becomes `[]`, which every retriever reads as "whole corpus". This is fail-open. |
| `query_scope.build_query_scope` L75-L81 | Public scope with `all_sources = not picked`; client stems are not ownership-checked. |
| `AuthorizedScope.allows` (`shared/interfaces/rag.py` L86-L94) | Public `all_sources` allows any stem: the scope is the corpus. |
| `query_scope.check_state_scope` L105-L119 | No scope → `(None, None)`; public scope → accepted with no source check. |
| `query_scope.evidence_scope_violations` L138-L153 | Always 0 when not enforced, so the Evidence Safety Gate never sees out-of-scope evidence. |
| `main._ensure_owned_sources` L1760-L1774 | Summary and mind-map source gate is a no-op. |
| `documents.repository.ensure_anonymous_user` L88-L110 | Every open-mode upload is owned by one system "Anonymous" user, so all anonymous uploads share one owner. |

`main.py` alone has 99 `_auth_protect_enabled()` call sites, so open mode is a whole-app mode, not a retrieval switch. D3 needs authorization that does not depend on that mode.

## 2. Target contract

1. **Authentication and authorization are separate.** "Auth off" only means the caller has no identity. It never grants access.
2. **Anonymous principal.** A request without an authenticated user is the anonymous principal. Its grant is the set of documents the server marks explicitly public, nothing else.
3. **Explicit public registry.** Public visibility is a server-owned property of a document (`documents.visibility = 'public'`, set only by an authorized operator path, never by a client field on upload or query). Default for every row, existing and new, is private.
4. **Enumerated public scope.** The anonymous scope lists the public stems: `AuthorizedScope(user_id=None, source_stems=<public stems>, all_sources=<nothing picked>, auth_protected=False, cache_scope="public")`, and `allows()` checks membership for every scope. No scope shape means "whole corpus".
5. **Fail closed on unknown.** Registry unreadable, visibility unknown, scope missing or unparseable, picked stem not public → empty scope or a typed `INVALID_SCOPE`/403, never a widened search. An empty filter never reaches a retriever.
6. **Same enforcement for both principals.** `check_state_scope`, `evidence_scope_violations`, the Evidence Safety Gate and resume re-check run for the anonymous scope exactly as for a user scope. Enforcement must not depend on `RAG_EVIDENCE_GATE`, provenance, router or verifier flags.
7. **Segregated stores.** Public answers, retrieval results and single-flight keys live in a namespace typed as public (feeds SEC-03); a private document can never be read through a public key, and a document's move from public to private bumps the public cache epoch before the change is visible.
8. **Evaluation isolation.** Local evaluation uses its own corpus whose rows are explicitly public in that isolated store, with a scope recorded in the run manifest. No evaluation run reads the application corpus through open mode.
9. **Private behavior unchanged.** Authenticated, protected paths keep today's semantics byte for byte.

## 3. Proposed changes, in reviewable steps

| Step | Change | Tests first |
|---|---|---|
| S1 | `documents.visibility` column (`private` default, `public`), migration with backfill `private`; repository reads it | migration up/down on local Postgres; existing rows read private |
| S2 | `public_stems()` in the registry layer; DB error → empty set | registry error yields empty anonymous scope, not corpus |
| S3 | `_resolve_owned_query_sources` and `_ensure_owned_sources` resolve the anonymous principal against `public_stems()`; picked non-public stem → 403 `forbidden_source` | picked private stem rejected; nothing picked → public stems only |
| S4 | `AuthorizedScope.allows` checks membership for every shape; `build_query_scope` never returns an unlisted public `all_sources` | scope built from an empty registry allows nothing |
| S5 | `check_state_scope` / `evidence_scope_violations` enforce for the anonymous scope; missing scope fails closed when the route is the HTTP surface (unit-test callers that pass no scope keep an explicit test-only builder) | the contract checks in `test_sec04_public_authz_contract.py` turn from strict xfail to pass |
| S6 | Typed public cache namespace and epoch bump on visibility change | hand-off to SEC-03 |
| S7 | Evaluation runners take an isolated corpus and explicit scope | manifest records the scope digest |

Each step is its own PR into `integ/modular-rag`, with exact-head CI and independent review. No step flips `AUTH_PROTECT_APP_APIS` or any production flag.

## 4. Contract checks in this proposal

`BE/tests/test_sec04_public_authz_contract.py` holds pure, in-process checks against `query_scope` and `AuthorizedScope`. No HTTP, no database, no attack replay.

- **Strict xfails** state the target for each gap in section 1. They fail today and must pass after S2–S5; a strict xfail that starts passing fails the suite, so no gap can close silently.
- **Guards** pin the protected behavior that must not change.

## 5. Decisions needed before implementation

| # | Question | Proposed answer | Who decides |
|---|---|---|---|
| Q1 | Who may mark a document public? | An operator-only path; no client field; audited | Owner |
| Q2 | What happens to open-mode uploads (owned by the shared "Anonymous" user)? | Stay private; usable only after explicit publish, or open mode becomes dev-only with an isolated corpus | Owner and Dot Business |
| Q3 | Should a public deployment be allowed with `AUTH_PROTECT_APP_APIS` off at all? | Only with the public registry in place; a startup check refuses an anonymous public surface without it | Owner (release gate) |
| Q4 | Which of the other open-mode call sites (uploads, deletes, quizzes, progress) are in SEC-04 scope? | SEC-04 covers read and retrieval surfaces; write surfaces get their own row | Dot Business (TASK-QUEUE) |

## 6. Limits

Static reading plus pure-function checks. No runtime reproduction, no production access, no exposure claim: whether any deployment runs with protection off is not established here.
