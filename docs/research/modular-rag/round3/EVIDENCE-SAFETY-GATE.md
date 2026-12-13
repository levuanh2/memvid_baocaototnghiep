# Round 3 — Evidence Safety Gate (PR-R3-06)

The original gate design and test history below are superseded for answer delivery
by the [publication-contract proposal](EVIDENCE-PUBLICATION-CONTRACT.md).

Base: `origin/integ/modular-rag` at `c40aa2cd1d75ed8537efbf32a8c8918c35d908f3` (after #308 cache epoch and #309);
first PR head `5f5a1c0f`. Then merged with `origin/integ/modular-rag` at
`48047a662d5f64992375318517be3c149ffa0266` (includes #310, PR-R3-05 EvidenceSet consumers;
merge commit `af88823a`), and the PR #311 review fixes (P1-1, P1-2, P2-1 to P2-5) on top.
Branch: `feat/mr-r3-evidence-gate`. Playbook: `.playbook/known-issues.d/mr-r3-evidence-gate-citation-shape.md`.
Code: `BE/app/graphs/evidence_gate.py`. Tests: `BE/tests/test_mr_r3_evidence_gate.py`.

## Verdict

**IMPLEMENTED behind `RAG_EVIDENCE_GATE=1`, default off, not set in any production config.**
With the flag off the `/query` payload is byte-identical to the base (tested, including
the single-flight follower with a non-string cached answer) and the graph state gains no
keys. With the flag on, evidence and citations are shown only under
`VERIFIED_PROVENANCE`; every other status withholds them and the answer text is still
returned unchanged. No RAG quality claim is made: nothing here was measured on a
dataset.

The gate checks **provenance and structure, not truth**. It is not semantic
verification, it calls no model and no network, and it never creates a citation.

## Statuses

| Status | Meaning (what the gate could show) | Evidence shown |
|---|---|---|
| `INVALID_SCOPE` | Scope missing or not revalidated by `AuthorizedScope.from_json`; public scope while auth is on; scope `cache_scope` differs from the state's; an evidence item, a shown source or a cited source outside the scope; an item whose stem cannot be read; an exception inside the gate | No |
| `STALE_EVIDENCE` | The data version read before retrieval differs from the live one (both known) | No |
| `INSUFFICIENT_EVIDENCE` | Retrieval answer with an empty in-scope evidence set (`retrieval_empty`, `empty_scope`, nothing returned) | No |
| `UNVERIFIED` | An answer exists but its provenance cannot be shown: Memory Tree summary without chunk evidence, cached answer (no evidence in this request), CRAG / generation fallback, unknown cited id, cited stem not matching the item, shown source not in the evidence, unparseable citation in the answer text, answer longer than the scan cap, payload without an answer, data version unknown before retrieval or at evaluation, item without text or id, misaligned lists, evidence projection failed, unknown answer path | No |
| `VERIFIED_PROVENANCE` | Every cited id/source is an in-scope evidence item the retriever returned, with `chunk_id`, `source_stem` and non-empty text, the set is not degraded, and both data versions are known and equal | Yes, filtered to the allowed items, one entry per item, shown text bound to the item text |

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
- `index_versions = {"at_retrieval", "live"}`; a missing or None side is
  `index_version_unknown`, which is `UNVERIFIED` (see Freshness policy), never
  `STALE_EVIDENCE`.
- `GateResult.to_state()` is `{"status", "reasons"}` with codes only: no text, stems,
  ids or question (tested).

## Freshness policy (unknown data version)

`llm_cache.data_version` is None while a delete or reindex is in progress
(`read_epoch`, local busy counter or the Redis busy key) and while Redis is configured
but unreachable. A retrieval that ran during a delete of the cited document is the most
likely stale case, so an unknown version on either side (before retrieval or at
evaluation) cannot rule out stale evidence: the status is `UNVERIFIED` with reason
`index_version_unknown` and the evidence is withheld. Trade-off, recorded for the owner:
with the flag on, evidence is not shown at all while Redis is configured but down, or
while any data change is in progress. If availability is preferred, the reason can be
made informational again, but then `STALE_EVIDENCE` fails open on None and this
document must say so.

Only the gate's own token (`index_version_at_retrieval`, `data_version` read before
retrieval) is compared with the live `data_version`. The PR-R3-05 (#310)
`evidence_set["index_version"]` is not used: it is `llm_cache.index_version()` (no cache
epoch) read after retrieval, a different token; comparing it with `data_version` would
mark every answer `STALE_EVIDENCE` when `RAG_EVIDENCE_SET=1` (found while merging #310,
regression test added).

## Answer-text citations

1. Normalisation: format characters (Unicode category `Cf`: zero-width space/joiners,
   BOM, soft hyphen, bidi controls) and other default-ignorable fillers (variation
   selectors, Hangul fillers, CGJ) are removed, then NFKC (fullwidth brackets, colons and
   digits, NBSP, NFD-decomposed text).
2. Strict parser on the normalised text: `[` or `(`, `Nguồn:`, a stem of 1 to 256
   characters without `]`, `)`, `;` or newline, `, đoạn`, 1 to 12 ASCII digits, `]` or `)`.
   Each parsed citation is checked against the evidence items exactly as before (stem in
   scope, id among the items, stem matches the item).
3. Mention detection on what the strict parser did not consume, casefolded and with
   diacritics removed (`đ` → `d`): `nguon` or `source(s)`, then any colon (ASCII,
   fullwidth, small, ratio and other look-alikes), with or without a bracket of any kind.
   Any such mention is `citation_unparsed` (`UNVERIFIED`), so a citation the gate cannot
   read is never next to `VERIFIED_PROVENANCE`. Several citations in one bracket
   (`; `) are now `citation_unparsed` instead of an `INVALID_SCOPE` stem.
4. Cost: answers longer than 200 000 characters (before or after NFKC) are not scanned
   (`answer_too_long_for_gate`, `UNVERIFIED`). Every pattern is bounded with no competing
   quantifiers, so the scan is linear: about 0.15 s locally for adversarial answers at
   the cap (was 121 s for 280 KB at the reviewed SHA), under 1 ms for a 1 MB answer
   (not scanned). The parse is memoised (LRU of 16 answers), so Finalize and `/query`
   parse each answer once per request.

Known detection limit: a reference that does not use `Nguồn:`/`Source:` (for example a
markdown link `[doc_b đoạn 5](…)` or prose "theo đoạn 5 của doc_b") is not detected and
does not affect the status. Treating every `đoạn N` as a citation would flag ordinary
literature answers ("đoạn 2 của bài thơ"); owner decision.

## Displayed evidence binding

Under `VERIFIED_PROVENANCE`, `chunks` and `evidence` entries are kept only when they name
an allowed item (stem and id, or id alone for an empty stem), at most one entry per item
(duplicates dropped), and their `snippet`/`text` equals the item text, with or without
the chunk tag, or is a prefix of it (the 600-character cut with its ellipsis).
`evidence_chunk_ids` and `sources` are deduplicated the same way. A payload without an
answer (error payload) is `UNVERIFIED` (`answer_missing`) and the gate also runs then, so
evidence keys never pass unfiltered with the flag on.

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
| `main._finalize_query_job` (`/query`, `/query-resume`) | Runs with and without an answer. `_apply_evidence_gate` re-evaluates the final payload (which now has `chunks`) and keeps the stricter of that and the recorded verdict. Removes `chunks`, `sources`, `evidence`, `evidence_chunk_ids`, `memory_nodes` first and puts back only allowed items under `VERIFIED_PROVENANCE`; adds `evidence_status`; Memory Tree answers get `answer_label: "Trả lời dựa trên bản tóm tắt tài liệu"` whatever the status. Any error withholds evidence (`INVALID_SCOPE`) and the job still finishes |
| `main._finalize_from_cache` (single-flight follower) | Same, as a cached answer (`UNVERIFIED`, label kept for cached Memory Tree answers). The flag is checked before the cached answer is read, so flag off never touches it |

Inputs come from the graph's final parallel lists (`retrieved_chunks`, `retrieved_chunk_ids`,
`retrieved_stems`, `retrieved_sources`), i.e. what the model saw and what `/query` shows,
plus the payload's `chunks`/`evidence`/`evidence_chunk_ids`/`sources`/`memory_nodes`
and citations in the answer text (see Answer-text citations). The scope is always the route-built
`authorized_scope`, revalidated through the factory; the gate never derives scope from
`selected_sources`. Legacy fallback paths keep every scope invariant: the gate only
removes, never adds, and runs after the PR-R3-02 CheckSources guard.

## Tests

Review-fix round (after the merge of `48047a66`), env `ci-env.sh` (local Postgres
`studymap_test`, Redis db 0):

| Run | Result |
|---|---|
| `tests/test_mr_r3_evidence_gate.py`, flag unset / `RAG_EVIDENCE_GATE=1` | **153 passed** / **153 passed** |
| Full suite (`python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider`), flag unset | **4074 passed, 104 skipped, 1 xfailed, 0 failed** (240.3 s) |
| Full suite with `RAG_EVIDENCE_GATE=1` exported | **4074 passed, 104 skipped, 1 xfailed, 0 failed** (241.4 s) |
| Related suites with `RAG_EVIDENCE_GATE=1` (cache ownership, conversation cache safety, CRAG graph, evidence span projection, HITL fail closed / graph / regression, ingest provenance, llm_cache, Memory Tree safety, authorized scope, cache epoch, evidence consumers, evidence gate, scoped FAISS, provenance, query ownership, query resume, retrieval hot-path cache, single-flight) | **513 passed, 2 skipped** |
| Gate + PR-R3-05 consumers with `RAG_EVIDENCE_GATE=1 RAG_EVIDENCE_SET=1 RAG_EVIDENCE_PARITY=1` | **196 passed** |
| `git diff --check` | clean |

Before `RAG_EVIDENCE_GATE="0"` was pinned in `test_mr_r3_evidence_consumers._full_env`,
two PR-R3-05 tests failed with the flag exported: in that test, `retrieval_put` cannot
serialise the stub chunks, marks Redis unavailable, the live data version becomes None
and the gate (P2-1 policy) withholds the evidence those tests read. Expected by policy;
with `REDIS_URL` unset they passed (43 passed).

Timing (local, CPython 3.11): adversarial answers at the 200 000-character cap scan in
40 to 150 ms; a 1 MB answer returns `answer_too_long_for_gate` in under 1 ms. The test
bound is 2 s per call (1 s for the 1 MB case) to avoid flakiness.

First PR head `5f5a1c0f` (before the review): gate tests 67 passed; full suite 3945
passed, 104 skipped, 1 xfailed, 0 failed.

Coverage: every reviewer probe (`rv311-probes/probe1-5.py`) as a regression test (41
answer-citation variants, forged/duplicate payload entries, snippet text binding, Memory
Tree, scope/version/record cases, follower non-string answers with the flag off and on,
linear scan timing); answer parsed once per request; unknown data version is UNVERIFIED;
payload without an answer is filtered; PR-R3-05 `evidence_set.index_version` does not
cause STALE; each status; every precedence combination plus end-to-end mixes; exception →
fail closed (gate and `/query` wiring); auth on + public scope; evidence item, shown source
and cited source outside the scope; evidence set of another scope/user; invented
citation ids in the payload and in the answer text; stem with commas; Memory Tree label
with and without chunk provenance, and from cache; STALE_EVIDENCE when the data version
moves during the query; flag off byte-identical
payload and identical graph state; follower path with flag off identical; determinism;
codes only in state; no network/model imports; flag default off; no production config
sets the flag; Flask `/query` route with the flag on (auth off FAISS, auth on Memory Tree)
and off.

## Limits

- `STALE_EVIDENCE` false positives: `data_version` is the mtime/size of the shared
  `index.json` and Memory Tree files plus the cache epoch. It moves on **any** ingest,
  reindex or Memory Tree build by **any** user, and the corpus epoch moves on another
  user's delete. An answer whose evidence was not affected can then be marked stale. This
  fails safe (evidence withheld); the rate is not measured in production. A cached answer
  cannot be checked for staleness here (its key already carries index version and epoch,
  PR-R3-07).
- Unknown data version is `UNVERIFIED` (Freshness policy): evidence is withheld while a
  data change is in progress or while Redis is configured but down.
- Same-name upload gap (pre-existing TOCTOU, not a regression): the scope check is by
  canonical stem. Cross-user same-stem collisions rely on the route-time
  `_stem_exclusive_to` check; a same-stem upload by another user between scope build and
  retrieval is not detectable by this gate.
- Citation detection limit: references without `Nguồn:`/`Source:` are not detected (see
  Answer-text citations). A file name that NFKC changes (ligatures, fullwidth letters) is
  read in its NFKC form and can be reported `INVALID_SCOPE` (fails closed).
- Cached answers never show evidence under the flag (`UNVERIFIED`). Before this PR a
  cached FAISS answer showed no chunks either; a cached Memory Tree answer showed its
  `evidence` and `memory_nodes`, which the flag now withholds.
- Inline citations inside the answer text are checked, not removed: under a non-verified
  status the text may still contain them. Removing them would rewrite the model's answer;
  left for the owner to decide.
- PR-R3-05 (`index_version` on `EvidenceSet`) is deliberately not read (different token,
  see Freshness policy).
- FE does not read `evidence_status` or `answer_label` yet; with the flag on, the label is
  only in the payload.
- Not run: any benchmark or quality evaluation (nothing to measure for a structural gate
  without a labelled set); production traffic (flag off, no deploy).
