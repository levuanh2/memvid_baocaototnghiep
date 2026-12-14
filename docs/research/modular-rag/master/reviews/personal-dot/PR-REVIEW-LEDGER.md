# Personal Dot review ledger

| PR | Exact head | Exact reported PR base | Technical verdict | GitHub record |
| --- | --- | --- | --- | --- |
| #322 delta | `d407a6a51f8d70c6dc20ffb045995012b5eb7f3e` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE docs only; R3-PD-001 closed | [Exact advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321143042) |
| #320 follow-up | `869b042da26e3a9c254ac0203e45b14eb08b86ca` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | Docs APPROVE unchanged; rollout & benchmark BLOCKED | [Architecture/research review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321143525) |
| #322 | `6ef20aafbd5dd1e392ff2442873b2e95417dd83e` | `9918580a12f42c095ad89358e33b65ac34862681` | REQUEST_CHANGES (evidence attribution in closeout docs) | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321096340) |
| #311 integrated | `323aadb69c8050e1a3fa427ee3b491a7e326607f` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | SI-PD-001 fixed at `9918580a12f42c095ad89358e33b65ac34862681` (three offline component checks, not full approval) | [Integrated result](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321096340) |
| #313 base-sync | `399124e4d720b545cffae11b6f7161bde1ae5382` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE scoped offline sync; benchmark/serving BLOCKED | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321095935) |
| #320 delta | `869b042da26e3a9c254ac0203e45b14eb08b86ca` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | APPROVE docs only; SPEC-PD-001/002/003 closed in docs | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320578171) |
| #313 delta | `b705a878bc7443684fbb5ef74ed0b65b6e837e9a` | `dc01cb74d7d8fc10ab7d83d754ccd9188a911620` | APPROVE offline fixture/research-contract delta only; benchmark/serving BLOCKED | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6320578380) |
| #320 | `76a9fa1ddebc1b9bad5df804ae5ea79eea6b5843` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | REQUEST_CHANGES (SPEC research contract) | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320530078) |
| #311 | `5b690bcfad84ad7465a72672f4daa4ff298e8f1d` | `38edf6193ee841821096518ff61c82ae814bfb4c` | REQUEST_CHANGES on composition with integration `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311#pullrequestreview-6320480316) |
| #313 | `8331959b4370ed3a8a8a4868594e6a5a35ccb975` | `dc01cb74d7d8fc10ab7d83d754ccd9188a911620` | BLOCKED as quality/rollout evidence; offline Draft can continue | [Research comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6320480681) |

#311 inspected query_graph.py, evidence_gate.py, state.py and main.py. #313 inspected benchmark plan, scope-correction/audit/handoff, fixture/composition, router/shadow evaluator and metric schema/tests. See TEST-EVIDENCE for test scope. Findings split into status-contract correctness (SI-PD-001), architecture boundary (ARCHITECTURE-REVIEW), and research methodology (RES-PD-001). Comments are advisory, not GitHub approval. Reuse **neither** verdict nor approval for a new head or changed relevant dependency.

#320 inspected all 13 Master files, the pinned candidate builder/manifest, and #313 at `b705a878`. Exact docs CI 49124822511: 4 successful, 10 skipped. Independent cloud check: docs-only scope, clean diff, balanced fences, tracked artifact path metadata. No holdout rows read, runtime tests, or production evidence. See SPEC-PD-001 through -003 in SPEC-REVIEW.


Latest #320 reviews 10 changed Master docs against `76a9fa1`; required docs CI 49125869338 (4 successful, 10 skipped). Latest #313 reviewed scoped plan and parity/routing metadata/token budget fixture tests only, 16 independent passes; no broader technical approval. See TEST-EVIDENCE. #311 unchanged.

#322 delta: two documentation files; verified both raw CI job summaries (each 4574 pass, 103 skip, 7 xfail) and separate job/run provenance. Exact docs CI 49139256821 passed (4 success/10 skipped). #313 still Draft at `399124e4d720b545cffae11b6f7161bde1ae5382` on `9918580a12f42c095ad89358e33b65ac34862681`; no new head or dependency, so retain the previously posted 101-test scoped verdict and do not re-post.

## 2026-12-14 ICT — current exact-head delta reviews

All use base `9918580a12f42c095ad89358e33b65ac34862681`. Scoped technical verdicts are GitHub COMMENTs, not formal approval. Older verdicts are historical.

| PR | Reviewed exact head | Verdict / evidence |
|---|---|---|
| [#324](https://github.com/levuanh2/memvid_baocaototnghiep/pull/324#pullrequestreview-6321667616) | `6258aad088f2e635e40785fb0e6754b88757d94d` | APPROVE, scoped Redis/queue diagnostics; six independent checks, CI 7 passed / 7 skipped |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321668050) | `2172d8e5922830385bea1f62e0d8b0c0887373f5` | REQUEST_CHANGES, R4-PD-004; 110 data-free passes plus independent wrong-shape failure, CI 7 passed / 7 skipped |
| [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321668463) | `528053ebd945779fef002c09d3668ba1bddc4463` | REQUEST_CHANGES, R3-PD-002 ledger correction; three document delta, CI 4 passed / 10 skipped |
| [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321668943) | `2b968e6c15c11d67b69ab4ac00f652eca2a645aa` | APPROVE, documents only; decision/research/serving-contract delta, CI 4 passed / 10 skipped |

## 14 Dec 2026 ICT — second wake

Base for each row: `9918580a12f42c095ad89358e33b65ac34862681`. Advisory exact-head review; no older verdict transfers.

| PR | Head | Scope and decision |
|---|---|---|
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322231327) | `16225e583d3adcdb58856952ab070d5cd0ea53be` | REQUEST_CHANGES, SEC-PD-004 design; public-only storage/index and revision agreement missing |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322231796) | `78a61079c4828497e5b59461c182a0a879579cd6` | APPROVE offline only, R4-PD-004 resolved; 111 independent fixture tests |
| [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6322232198) | `034873bbab5216dc6f1c77644d1bd04d05773e9b` | APPROVE documents only, R3-PD-002 resolved |
| [#326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326#pullrequestreview-6322232690) | `10a7aa22d22fdf23e78104336b028d7f1dd3ecd6` | APPROVE scoped POSIX test coverage; three independent controls |

#320 and #324 unchanged. No runtime/benchmark or production approval.

## 14 Dec 2026 ICT — public design and Round 4 regression

| PR | Exact head | PR base | Verdict |
|---|---|---|---|
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322837776) | `dcb86903104cca47be3b3019e7455fbbdd96aa03` | `9918580a12f42c095ad89358e33b65ac34862681` | REQUEST_CHANGES (design only; SEC-PD-005 publication boundary) |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322838419) | `5a88154a1b745fd2847accee446fd45276eeedc1` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE (offline VN test-only delta; 112 data-free tests) |

#322 merged into integration at `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. The merge tree equals the reviewed #322 head's tree; the diff from `9918580a` is three Round 3 documentation files only. Engineering baseline unchanged. #320, #324 and #326 unchanged.

## 14 Dec 2026 ICT — publication design and canonical fixture

| PR | Exact head | PR base | Technical verdict |
|---|---|---|---|
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6323500663) | `d9021f786c022252c521caf0c0aa02f33dd4a2af` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE proposed design only; SEC-PD-005 addressed as design, no implementation proof |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6323501428) | `49341ff15aaf9efef3048104ba432a61040b6ad0` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE offline CL-R4-003 only; 115 independent tests; CL-R4-004 remains open |

Integration remained `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. No change to #320, #324 or #326.

## 14 Dec 2026 ICT — context membership and R7 tooling

| PR | Exact head | PR base | Technical verdict |
|---|---|---|---|
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324237229) | `0823c13eaf8122c3485a3f2b4f390691db93b03a` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE CL-R4-004 offline fixture only; 118 independent passes |
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324236565) | `f9827eb2c66ae00707f76d87a47a227dc9ea13c2` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE design only; updated implementation gates, Q5 pending |
| [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6324236340) | `2b968e6c15c11d67b69ab4ac00f652eca2a645aa` | `9918580a12f42c095ad89358e33b65ac34862681` | RES-PD-003 research tooling finding; docs approval unchanged |

Integration remained `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. #324 and #326 unchanged.

## 14 Dec 2026 ICT — Claude's handoff, Q5 and replay

- [#323](https://github.com/levuanh2/memvid_baocaototnghiep/pull/323#pullrequestreview-6324947120) `9ab92c44b943c57ecd9413be7ffd7ccdf31a4078`, base `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES (docs only). Historical verdicts stay; resumable handoff must distinguish current refs from past review state.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324947797) `757803f386b1d0b414b187415e7c780eeeae15a5`, base `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES (design only), SEC-PD-006. Honor owner Q5: no grace after the catalog change takes effect. Prove lock authority through handoff and realistic withdrawal bounds across workers, or leave unproved egress off.
- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324946780) `cb41e9e860a160ca58b21e9fae9c7846d1fce922`, base `9918580a12f42c095ad89358e33b65ac34862681`: APPROVE (synthetic replay only). 122 independent data-free tests, four CLI-named omissions, Python socket audit guard; CL-R4-006 remains open.

Integration remains `900b4a998ccdad4a7a496cd9d4ef29e70496162e`; runtime baseline remains `9918580a`. Exact CI runs 49214675394, 49214652443 and 49213514809 succeeded respectively. No real benchmark, serving or production release.

14 Dec ICT: [#323](https://github.com/levuanh2/memvid_baocaototnghiep/pull/323#pullrequestreview-6325171273) `ec14afc1fad187a8299898abfafde17b93dcecf6`, base `9918580a12f42c095ad89358e33b65ac34862681`: APPROVE docs only, handoff correction verified; CI 49216738683 succeeded. [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325172039) `4473be99bb73e9bc93dfa90ffe6c759e108e23e3`, same base: REQUEST_CHANGES on design only; SEC-PD-006 remains open; CI 49216560588 succeeded. Both static deltas, no runtime. #313 unchanged.

## 14 Dec ICT — metric export, benchmark preflight, public design

- [#327](https://github.com/levuanh2/memvid_baocaototnghiep/pull/327#pullrequestreview-6325425883) `b8aac991cdd01f6ca24e0b2bff94ddb8a759d33f` on `900b4a998ccdad4a7a496cd9d4ef29e70496162e`: REQUEST_CHANGES, COR-PD-003 unlabelled retrieval row silently stamped at export; reproduced with two invented runs.
- [#328](https://github.com/levuanh2/memvid_baocaototnghiep/pull/328#pullrequestreview-6325427997) `abc2931ed338662be54e3653df6dba99e608db12` on `900b4a998ccdad4a7a496cd9d4ef29e70496162e`: APPROVE, documents-only preflight; COR-03 and run conditions still pending.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325427064) `0ff1289c3e5d9d8e4933188cfea83a3b3562a98c` on `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES, design only; SEC-PD-007 require non-reused worker incarnation and lease-specific fence.

#327 static review plus local two-run data-free check (no full suite). #325/#328 static doc inspection. Integration unchanged, no benchmark or production authorization.
