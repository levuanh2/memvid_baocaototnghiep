# Round 2 PR-2: scope and evidence contracts

- A frozen dataclass alone does not prove that a scope came from the authorization route. Require a private construction token, validate the owner and cache scope in one factory, and keep deserialization for traces only. A `dataclasses.InitVar` token avoids storing a reusable token on the instance.
- Empty selected sources must retain their literal meaning: no source is allowed. Represent unrestricted public scope with an explicit `all_sources` flag. Under protected auth, even `all_sources` only covers the verified owned stems supplied by the route.
- Reranking should select existing evidence by index. Reject duplicate or out-of-range indices and partial score lists; only `rank` and `rerank_score` may change. This prevents the chunk, ID, and stem lists from drifting after reranking.
- In the existing graph, `retrieved_sources` is a unique first-appearance list, while chunks, IDs, and stems are per-item lists. Keep that difference explicit at the projection boundary and reject mismatches instead of truncating with `zip`.
