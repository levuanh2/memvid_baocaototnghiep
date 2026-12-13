# Round 3 — Evidence Safety Gate (PR-R3-06)

Base: `origin/integ/modular-rag` at `c40aa2cd1d75ed8537efbf32a8c8918c35d908f3` (after #308 cache epoch and #309).
Branch: `feat/mr-r3-evidence-gate`. Playbook: `.playbook/known-issues.d/mr-r3-evidence-gate-citation-shape.md`.
Code: `BE/app/graphs/evidence_gate.py`. Tests: `BE/tests/test_mr_r3_evidence_gate.py`.

## Verdict

**IMPLEMENTED behind `RAG_EVIDENCE_GATE=1`, default off, not set in any production config.**
With the flag off the `/query` payload is byte-identical to the base (tested) and the
graph state gains no keys. With the flag on, evidence and citations are shown only under
`VERIFIED_PROVENANCE`; every other status withholds them and the answer text is still
returned unchanged. No RAG quality claim is made: nothing here was measured on a
dataset.

The gate checks **provenance and structure, not truth**. It is not semantic
verification, it calls no model and no network, and it never creates a citation.

## Statuses

| Status | Meaning (what the gate could show) | Evidence shown |
|---|---|---|
| `INVALID_SCOPE` | Scope missing or not revalidated by `AuthorizedScope.from_json`; public scope while auth is on; scope `cache_scope` differs from the state's; an evidence item, a shown source or a cited source outside the scope; an item whose stem cannot be read; an exception inside the gate | No |
| `STALE_EVIDENCE` | The data version read before retrieval differs from the live one | No |
| `INSUFFICIENT_EVIDENCE` | Retrieval answer with an empty in-scope evidence set (`retrieval_empty`, `empty_scope`, nothing returned) | No |
| `UNVERIFIED` | An answer exists but its provenance cannot be shown: Memory Tree summary without chunk evidence, cached answer (no evidence in this request), CRAG / generation fallback, unknown cited id, cited stem not matching the item, shown source not in the evidence, unparseable citation in the answer text, item without text or id, misaligned lists, evidence projection failed, unknown answer path | No |
| `VERIFIED_PROVENANCE` | Every cited id/source is an in-scope evidence item the retriever returned, with `chunk_id`, `source_stem` and non-empty text, and the set is not degraded | Yes, filtered to the allowed items |

Precedence (highest first): `INVALID_SCOPE > STALE_EVIDENCE > INSUFFICIENT_EVIDENCE > UNVERIFIED > VERIFIED_PROVENANCE`.
Each rule that fires adds a fixed reason code (`REASON_CODES`); the status is the highest
status among them. An unknown code forces `INVALID_SCOPE`.

Interpretation recorded for the owner: the rule "empty in-scope set → INSUFFICIENT_EVIDENCE"
applies to retrieval answers. A Memory Tree summary answer or a cached answer with no
chunk evidence is `UNVERIFIED`, because the owner rules list "memory-tree summary without
chunk provenance" as `UNVERIFIED` and a cache hit is a legacy path whose evidence was not
retrieved in this request. Both withhold evidence either way.

Exception inside the gate → `INVALID_SCOPE` with reason `gate_error`: the gate could not
show that what would be displayed is inside the scope, and `INVALID_SCOPE` is the only
status that withholds everything and cannot be outranked by a recorded verdict.

## API

`evaluate(scope, evidence_set, answer_sources, cited_ids, answer_kind, index_versions, auth_enabled, *, basis_sources, degraded, expected_cache_scope) -> GateResult(status, reasons, allowed_citations)`

- Pure and deterministic; no I/O, no clock, no model. `auth_enabled` must be a real bool
  (anything else fails closed).
- `allowed_citations` is a subset of the evidence items passed in and is empty unless the
  status is `VERIFIED_PROVENANCE`; the gate cannot add an item or widen the scope (tested).
- `index_versions = {"at_retrieval", "live"}`; a missing side is `index_version_unknown`
  (cannot decide, never `STALE_EVIDENCE`).
- `GateResult.to_state()` is `{"status", "reasons"}` with codes only: no text, stems,
  ids or question (tested).

## What it does NOT verify

- That the answer is true, that the evidence supports it, or that the model read it
  correctly (no NLI, no CRAG, no LLM judge; none is enabled by this PR).
- That a claim without an inline citation is grounded. Uncited sentences are not checked.
- That an altered file name in an answer citation is a typo: a cited stem outside the
  scope is `INVALID_SCOPE` by rule, even when it is a model typo (fails closed).
- Memory Tree node summaries (`memory_nodes`) are never treated as chunk provenance.

## Wiring (`RAG_EVIDENCE_GATE=1`)

| Place | Behaviour |
|---|---|
| `query_graph.retrieve_faiss_node` | Records `index_version_at_retrieval` = the `llm_cache.data_version(cache_scope)` value the retrieval cache already reads before retrieving (index mtime + PR-R3-07 epoch) |
| `query_graph.retrieve_memory_node` | Reads the same token before the Memory Tree reads its evidence; recorded on a hit |
| `query_graph.finalize_node` | Records `state["evidence_gate"] = {"status", "reasons"}`; changes nothing else (cache write, payload) |
| `main._finalize_query_job` (`/query`, `/query-resume`) | `_apply_evidence_gate` re-evaluates the final payload (which now has `chunks`) and keeps the stricter of that and the recorded verdict. Removes `chunks`, `sources`, `evidence`, `evidence_chunk_ids`, `memory_nodes` first and puts back only allowed items under `VERIFIED_PROVENANCE`; adds `evidence_status`; Memory Tree answers get `answer_label: "Trả lời dựa trên bản tóm tắt tài liệu"` whatever the status. Any error withholds evidence (`INVALID_SCOPE`) and the job still finishes |
| `main._finalize_from_cache` (single-flight follower) | Same, as a cached answer (`UNVERIFIED`, label kept for cached Memory Tree answers) |

Inputs come from the graph's final parallel lists (`retrieved_chunks`, `retrieved_chunk_ids`,
`retrieved_stems`, `retrieved_sources`), i.e. what the model saw and what `/query` shows,
plus the payload's `chunks`/`evidence`/`evidence_chunk_ids`/`sources`/`memory_nodes`
and citations in the answer text. Answer-text citations are read in both shapes,
`[Nguồn: stem, đoạn N]` (chunk tag) and `(Nguồn: stem, đoạn N)` (the generation
prompt's rule in `llm_factory.py`); any `Nguồn:` mention that does not parse is
`citation_unparsed` (`UNVERIFIED`). The scope is always the route-built
`authorized_scope`, revalidated through the factory; the gate never derives scope from
`selected_sources`. Legacy fallback paths keep every scope invariant: the gate only
removes, never adds, and runs after the PR-R3-02 CheckSources guard.

## Tests

| Run | Result |
|---|---|
| `tests/test_mr_r3_evidence_gate.py` | **67 passed** |
| Full suite (`python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider`, ci-env) | **3945 passed, 104 skipped, 1 xfailed, 0 failed** (240.8 s) |
| Related suites with `RAG_EVIDENCE_GATE=1` exported (CRAG graph, Memory Tree safety, authorized scope, query ownership, single-flight, cache epoch, HITL regression, query resume) | 155 passed, 2 skipped (informational: the flag does not break them) |
| `git diff --check` | clean |

Coverage: each status; every precedence combination plus end-to-end mixes; exception →
fail closed (gate and `/query` wiring); auth on + public scope; evidence item, shown source
and cited source outside the scope; evidence set of another scope/user; invented
citation ids in the payload and in the answer text; stem with commas; Memory Tree label
with and without chunk provenance, and from cache; STALE_EVIDENCE when the data version
moves during the query; unknown live version is not stale; flag off byte-identical
payload and identical graph state; follower path with flag off identical; determinism;
codes only in state; no network/model imports; flag default off; no production config
sets the flag; Flask `/query` route with the flag on (auth off FAISS, auth on Memory Tree)
and off.

## Limits

- `STALE_EVIDENCE` uses `data_version`, whose epoch also moves on another user's delete
  (corpus epoch). Concurrent deletes can mark an answer stale that was not affected:
  fails safe (evidence withheld), not measured in production. A cached answer cannot be
  checked for staleness here (its key already carries index version and epoch, PR-R3-07).
- Cached answers never show evidence under the flag (`UNVERIFIED`). Before this PR a
  cached FAISS answer showed no chunks either; a cached Memory Tree answer showed its
  `evidence` and `memory_nodes`, which the flag now withholds.
- Inline citations inside the answer text are checked, not removed: under a non-verified
  status the text may still contain them. Removing them would rewrite the model's answer;
  left for the owner to decide.
- PR-R3-05 (optional `index_version` on `EvidenceSet`) is read if present, not required.
- FE does not read `evidence_status` or `answer_label` yet; with the flag on, the label is
  only in the payload.
- Not run: any benchmark or quality evaluation (nothing to measure for a structural gate
  without a labelled set); production traffic (flag off, no deploy).
