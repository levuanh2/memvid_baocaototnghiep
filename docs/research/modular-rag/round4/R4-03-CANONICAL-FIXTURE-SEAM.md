# R4-03 — Canonical scope and evidence fixture seam

Offline-only slice on Draft #313. Baseline `399124e4d720b545cffae11b6f7161bde1ae5382`.

`CanonicalFixtureAdapter` accepts an already-authorized, typed
`AuthorizedScope`. It converts only the enumerated stems to a fixture request.
Protected `all_sources` still means those enumerated stems; an unresolved
public wildcard is rejected. Empty selections stay empty. The adapter never
infers selection from document text, relevance, evidence, or query wording.

B/D fixture retrieval items are projected into the existing canonical
`EvidenceItem`/`EvidenceSet` contracts with the same scope object, chunk IDs,
text, and rank. Unknown index version and scores remain unknown; no FAISS row
IDs or retrieval/rerank scores are fabricated. If a fixture index version was
supplied, it survives rerank and serialization. The rerank projection only
reorders or cuts unchanged retrieved evidence; it cannot add or edit a source,
passage, section, or heading. Fixture section/kind fields are checked at the
bridge but not invented as canonical production metadata. Projection is a
parity seam, not a second stored source of truth.

This proves compatibility of the fixture boundary, not authority, retrieval
quality, real index identity, or semantic support. It is not wired into serving,
the router, or flags. The legacy-only shadow through an adapted request keeps
the same answer and invokes no candidate/abstention plan. The adapter does not
publish responses or export evidence as telemetry.

From `BE`:

```sh
python -m unittest -v evaluation.test_round4_canonical_fixture
python -m unittest discover -s evaluation -p 'test_round4*.py' -q
```

Five new synthetic checks passed; 107 tests passed in the complete Round 4
offline suite. The existing backend CI entry point runs that same suite and
passed locally. No held-out cases, models, providers, or production data used.
