# Round 3 — Evidence Safety Gate (PR-R3-06)

The original gate design and test history below are superseded for answer delivery
by the [publication-contract proposal](EVIDENCE-PUBLICATION-CONTRACT.md) (PR #318): the
gate verdict is the only thing that releases answer text, and only
`VERIFIED_PROVENANCE` releases it. Where a section below says that the answer text is
returned unchanged under another status, or names `_apply_evidence_gate`, it describes
#311 before #318. The answer-text citation section, the tests of the final round and the
limits are current for branch `final/mr-r3-evidence-gate` (`610bdc7f` checked publication
plus the detector of the combination round).

**`VERIFIED_PROVENANCE` is not semantic verification.** It means every citation the gate
could find names an in-scope evidence item that this request retrieved, with fresh data
versions. It does not mean the answer is true, that the evidence supports it, or that
every citation in the text was found (see "Still not detected").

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

Detection is best-effort normalisation plus pattern matching, not a parser of every
possible citation form. Under the PR #318 publication boundary its job is to keep any
citation the gate cannot check away from `VERIFIED_PROVENANCE`: a non-verified answer is
then not published at all (see [EVIDENCE-PUBLICATION-CONTRACT.md](EVIDENCE-PUBLICATION-CONTRACT.md)).
Detection was hardened in the combination round (PR #318 review P1-1: 42 spellings were
`VERIFIED_PROVENANCE` on `3ee075a7`); the code was ported from the unpushed attempt
`8819c70f`, without its neutralise-and-publish policy, onto `610bdc7f`, whose checked
publication releases only plain prose plus server-built `answer_citations` (the FE renders
the prose literally). Detection and publication read the same `_split_answer`.

1. Normalisation: format characters (Unicode category `Cf`) and other default-ignorable
   fillers are removed, U+FE30 is mapped to `:`, then NFKC.
2. Strict parser on the normalised text: `[` or `(`, `Nguồn:`, a stem of 1 to 256
   characters without `]`, `)`, `;` or newline, `, đoạn`, 1 to 12 ASCII digits, `]` or `)`.
   Each parsed citation is checked against the evidence items exactly.
3. FE chip links: `#cite:<encodeURIComponent(stem)>:<chunk id>`, the syntax
   `FE/src/utils/evidence.js` writes and `parseCiteHref` reads (markdown `[1](#cite:…)`
   and HTML `<a href='#cite:…'>`), after HTML character references are decoded (twice,
   for `&amp;#58;`). A link is read only when its href ends where the FE href would end,
   the chunk id is 1 to 12 digits and the stem percent-decodes; it is then checked against
   the evidence items like a strict citation (out-of-scope stem: `INVALID_SCOPE`; unknown
   id: `UNVERIFIED`). Any other `#cite` + colon is a mention.
4. Mention detection on detection copies of what steps 2 and 3 did not consume: character
   references decoded, markdown marks (`* _ ~ ` \ |`) removed, with and without HTML tags,
   look-alike letters (a subset of UTS #39 confusables: Cyrillic, Greek, Armenian, Latin
   small capitals) mapped to Latin, casefolded, diacritics removed (`đ` → `d`). Any of
   these is `citation_unparsed` (`UNVERIFIED`):
   - `nguon` (also `ngu on` split by up to two spaces or a line break) or `source(s)`,
     then on the same line within 64 characters a digit or any colon look-alike (ASCII,
     fullwidth, small, ratio, modifier, Devanagari, Mongolian, Lisu, Syriac and others);
   - a locator: a comma, then `doan` / `chunk` / `para(graph)` / `trang` / `page` and a
     number (`doc_b, đoạn 5`, `(doc_a, đoạn 99)`, `[doc_b, đoạn 5](https://x)`). The comma
     must come directly before the word, so `giai đoạn 2` (phase 2) is not one;
   - a label `tài liệu`, `tham khảo`, `trích dẫn`, `reference(s)`, `citation(s)`,
     `ref(s)`, `cite(d)`, then a colon and, on the same line within 64 characters, a digit;
   - a markdown footnote definition `[^x]:`.
5. Cost: answers longer than 200 000 characters (before or after NFKC) are not scanned
   (`answer_too_long_for_gate`, `UNVERIFIED`). Every pattern starts at a fixed token and
   has a bounded window, so the scan is linear. Measured locally (CPython 3.11, review
   probe `p_timing.py` plus the new patterns): worst 0.27 s per scan for adversarial
   answers at the cap; normal answers well under 1 ms. There is no answer cache in the
   scan (no answer text is retained); the answer is scanned at most about four times per
   request (preflight is evidence only; Finalize, publication, HITL preview, resume).

### Still not detected (strict xfail in `test_mr_r3_evidence_gate_detection.py`)

A citation with no keyword, locator word, label, chip link or footnote:

- a bare document name in prose: `Theo doc_b thì …`;
- a name with a bare number: `(doc_b - 5)`, `doc_b #5`, `doc_b (5)`;
- a locator word without the comma: `doc_b đoạn 5` (no comma), `đoạn 5 của doc_b`;
- a label with a colon but no digit within 64 characters on the same line
  (`Tài liệu: doc_b`), and any keyword-free spelling not listed above;
- confusable letters outside the explicit map (UTS #39 has thousands; Python's
  `unicodedata` has none), and an HTML tag longer than 256 characters inside a keyword.

Such text names a source without an id the FE can link; it is shown as plain text under
`VERIFIED_PROVENANCE` because the gate cannot tell it from prose. Under checked
publication the FE renders that prose literally and draws chips only from the server's
`answer_citations`; a `#cite:` link in the answer text, even an in-scope one, withholds
the answer.

### False positives (fail-safe, not free)

Ordinary prose can match: `Nguồn năng lượng tái tạo chiếm 30%` (`nguon` then a digit),
`**Nguồn lực**: …` (`nguon` then a colon), `…, trang 12` in an answer about a book. The
answer is then `UNVERIFIED`, which the publication boundary does not publish: the user
gets the fixed 422 "cannot verify source" notice instead of the answer. Checked
publication also withholds prose holding `[`, `]`, `{`, `}`, `<`, `>`, `&`, `\`, `@`,
emoji or any other symbol outside the plain-prose and inert-notation sets
(`unsupported_answer_annotation`): a Markdown link, an image, HTML or a code block with
braces is withheld. Synthetic estimate (not model output; no labelled answer set): 307
answer-shaped texts built from corpus_v2 evidence spans, one valid citation each, plain,
with a bold lead, as a dash list and as a numbered list: 0.7% withheld in every style (two
spans with `nguồn` and a number). Before inert Markdown and math notation were accepted,
`610bdc7f` withheld 11.7% of the plain texts and 100% of the bold ones. Controls that stay
`VERIFIED_PROVENANCE` are in `test_controls` and `test_checked_publication_controls`.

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

### Final round (PR #318 review fixes, branch `final/mr-r3-evidence-gate`)

Base `610bdc7f7c56dbdce9f3ce882af2f2ba582ec896` (PR #318 head after Codex's checked
publication fix; `integ/modular-rag` not merged in). Ported from the combination branch
(`combo/mr-r3-evidence-gate`, head `8839d171`): the detector (`c60fd75d`), the bounded
`main`/`parity` chunk-tag regexes (`9287c00d`), the fixed server notices (P2-4,
`ad133f8b`), the detection and delivery test files (re-targeted to checked publication)
and the playbook entries. Not ported: `e212880f` (`610bdc7f` already moved the P2-5 test
to the split Memory adapter, which passes with the flag on and off). New in this round:
inert Markdown and math notation accepted as checked prose (false-positive fix above), a
publication check of every detected spelling with stems that have no underscore, and a
value check of results stored without a release proof. Test counts, negative controls
and probes are in the delta review of this branch.

NOT RUN here: real Redis, least-privilege PostgreSQL, Playwright and the full frontend
suite (the lead runs them on the integration SHA); any quality or false-positive-rate
measurement on model output.

### Earlier rounds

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
- Citation detection limit: the forms listed under "Still not detected" are shown as
  plain text under `VERIFIED_PROVENANCE` (never as a chip or link); false positives
  withhold the whole answer (fixed 422 notice). Neither rate is measured on model output. A file name that NFKC changes (ligatures,
  fullwidth letters) is read in its NFKC form and can be reported `INVALID_SCOPE` (fails
  closed).
- Cached answers never show evidence under the flag (`UNVERIFIED`). Before this PR a
  cached FAISS answer showed no chunks either; a cached Memory Tree answer showed its
  `evidence` and `memory_nodes`, which the flag now withholds.
- Inline citations inside the answer text are checked, then detached from the published
  prose and returned as structured `answer_citations` (checked_plaintext_v2; history stores
  the prose only). Since #318 a non-verified answer is not published at all, so no
  unchecked citation reaches the user through the gate; the unpushed `8819c70f` alternative (publish the answer with its
  citations removed) was not adopted.
- PR-R3-05 (`index_version` on `EvidenceSet`) is deliberately not read (different token,
  see Freshness policy).
- FE does not read `evidence_status` or `answer_label` yet; with the flag on, the label is
  only in the payload.
- Not run: any benchmark or quality evaluation (nothing to measure for a structural gate
  without a labelled set); production traffic (flag off, no deploy).
