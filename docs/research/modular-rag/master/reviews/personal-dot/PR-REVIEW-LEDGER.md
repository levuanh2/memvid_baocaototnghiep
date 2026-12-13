# Personal Dot review ledger

| PR | Exact head | Exact reported PR base | Technical verdict | GitHub record |
| --- | --- | --- | --- | --- |
| #320 | `76a9fa1ddebc1b9bad5df804ae5ea79eea6b5843` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | REQUEST_CHANGES (SPEC research contract) | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320530078) |
| #311 | `5b690bcfad84ad7465a72672f4daa4ff298e8f1d` | `38edf6193ee841821096518ff61c82ae814bfb4c` | REQUEST_CHANGES on composition with integration `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311#pullrequestreview-6320480316) |
| #313 | `8331959b4370ed3a8a8a4868594e6a5a35ccb975` | `dc01cb74d7d8fc10ab7d83d754ccd9188a911620` | BLOCKED as quality/rollout evidence; offline Draft can continue | [Research comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6320480681) |

#311 inspected query_graph.py, evidence_gate.py, state.py and main.py. #313 inspected benchmark plan, scope-correction/audit/handoff, fixture/composition, router/shadow evaluator and metric schema/tests. See TEST-EVIDENCE for test scope. Findings split into status-contract correctness (SI-PD-001), architecture boundary (ARCHITECTURE-REVIEW), and research methodology (RES-PD-001). Comments are advisory, not GitHub approval. Reuse **neither** verdict nor approval for a new head or changed relevant dependency.

#320 inspected all 13 Master files, the pinned candidate builder/manifest, and #313 at `b705a878`. Exact docs CI 49124822511: 4 successful, 10 skipped. Independent cloud check: docs-only scope, clean diff, balanced fences, tracked artifact path metadata. No holdout rows read, runtime tests, or production evidence. See SPEC-PD-001 through -003 in SPEC-REVIEW.
