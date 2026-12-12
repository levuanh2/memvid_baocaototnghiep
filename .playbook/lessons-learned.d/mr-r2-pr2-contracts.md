# Round 2 PR-2: scope and evidence contracts

- A frozen dataclass alone does not prove that a scope came from the authorization route. Require a private construction token, validate the owner and cache scope in one factory, and keep deserialization for traces only. A `dataclasses.InitVar` token avoids storing a reusable token on the instance.
- Empty selected sources must retain their literal meaning: no source is allowed. Represent unrestricted public scope with an explicit `all_sources` flag. Under protected auth, even `all_sources` only covers the verified owned stems supplied by the route.
- Reranking should select existing evidence by index. Reject duplicate or out-of-range indices and partial score lists; only `rank` and `rerank_score` may change. This prevents the chunk, ID, and stem lists from drifting after reranking.
- In the existing graph, `retrieved_sources` is a unique first-appearance list, while chunks, IDs, and stems are per-item lists. Keep that difference explicit at the projection boundary and reject mismatches instead of truncating with `zip`.

## Review fixes (agy on 65d139bf)

- **P2-1, widening a built scope:** a frozen dataclass still has an instance `__dict__`, and it can be subclassed and unpickled without running the factory. All three widened an `AuthorizedScope`.
  - `slots=True`: no `__dict__`;
  - `__init_subclass__` raises;
  - `__reduce__` rebuilds through `from_json`, so pickle, copy and deepcopy re-run every check;
  - `EvidenceItem` and `EvidenceSet` rebuild through their constructors, so scope and duplicate checks run again.
  - `object.__setattr__` can still bypass any pure-Python guard. The type is a contract, not a sandbox.
- **P2-2, `user_id == "public"`:** it shared the anonymous cache scope. That id is now rejected (case- and space-insensitive).
- **P2-3, inconsistent rerank states:**
  - `applied` with no scores is rejected;
  - `then_rerank` scores must be a list or tuple;
  - duplicate `legacy_embedding_id` is rejected;
  - `to_legacy_lists` now carries `rerank_status`, so `from_legacy_lists(to_legacy_lists())` round-trips.
- **Nit-1:** `allows(non-str)` returns False.
- **Consequence for PR-3:** a retrieval-stage projection must not pass a stale `rerank_status` from an earlier round. Otherwise `applied` with no scores raises.
