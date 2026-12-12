# Minimal RAG module contracts (Round 2 PR-2)

This PR adds three stdlib-only, frozen value types in `BE/shared/interfaces/rag.py`. They make scope and evidence invariants explicit while the existing LangGraph `QueryState` lists remain the source of truth. No production query path uses these types yet.

## AuthorizedScope

`AuthorizedScope.from_authorized(user_id, stems, *, all_sources, auth_protected)` is the construction boundary. A route must verify ownership before passing stems to it. Direct dataclass construction is rejected. Source names are canonicalized with `shared.source_id.canonical_source_stem`; duplicates are removed in first-appearance order. The cache scope is derived from the verified user ID, or `public` when none is present. Under protected authentication, user ID is required and a public cache scope is rejected.

An empty `source_stems` tuple with `all_sources=False` allows nothing. Public `all_sources=True` allows any canonical stem. Under protected authentication, `all_sources=True` means all **listed, owner-verified** stems for that user; an empty list still allows nothing. `allows()` is a local invariant check, not a database ownership check. `to_json()` and `from_json()` round-trip and revalidate, but deserialized scopes are for traces only and must never grant access to a request.

## EvidenceItem and EvidenceSet

`EvidenceItem` binds `chunk_id`, canonical `source_stem`, text, optional retrieval and rerank scores, optional `legacy_embedding_id`, and rank. The legacy ID is the FAISS row/legacy chunk ID and is not stable across index rebuilds. IDs and stems must be nonempty; scores must be finite; rerank scores must lie in `[0,1]`.

`EvidenceSet` binds a scope, ordered items, a stage, and optional rerank status (`applied`, `skipped`, `fallback`, `failed`). Construction rejects out-of-scope items, duplicate chunk IDs, and rerank scores without `applied` status. `reorder_by()` and `then_rerank()` accept only unique existing indices: they may reorder or cut, and only rank and rerank score can change. They cannot add evidence or alter its text, ID, or stem. A partial score vector is rejected.

`to_legacy_lists()` projects to `retrieved_chunks`, `retrieved_chunk_ids`, `retrieved_stems`, `rerank_scores`, and `retrieved_sources`. The first three are parallel per-item lists. `rerank_scores` is parallel only when scoring was applied, otherwise it is empty, matching the graph. `retrieved_sources` is deduplicated in first-appearance order, so its length can be smaller than the chunk count. `from_legacy_lists()` checks lengths and source order instead of silently truncating. It maps an integer legacy ID to `chunk_id="legacy:<id>"`; a string ID remains a string ID. An absent `retrieval_score` in legacy state remains `None`.

PR-3 adapters will read the legacy keys, construct an `EvidenceSet` projection, validate and transform it, then project back with `to_legacy_lists()`. The legacy keys stay authoritative during Round 2–3. The contracts add no registry, planner, router, async execution, or new production path.

## Verification

From `BE/`, `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe -m pytest tests/test_rag_contracts.py -q`: 9 passed. The tests cover construction, scope, serialization, score bounds, rerank subset rules, and the two-document/six-chunk legacy round-trip. `mypy` was not installed in the specified venv, so the optional static check could not run; no package was installed.
