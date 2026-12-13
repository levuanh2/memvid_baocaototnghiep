# Test evidence

- **Executed independently, offline:** Git merge-tree composed `5b690bcfad84ad7465a72672f4daa4ff298e8f1d` with `5eae795607ee0c4b841f2a98002d19f55b21fe3b` without conflict. Tree `169fa9eff820642c1a19e4298e597b7a955d9a5c`; Git whitespace check clean. Two focused component checks: already-rejected terminal outcome demonstrated the status regression; ordinary empty evidence control retained INSUFFICIENT_EVIDENCE. Used the exact source helper and gate, no Flask server, retrieval/provider, secrets or network in the test.
- **Externally verified CI, not executed here:** [#319 integration push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49120194233), 14/14 success; [#311 PR run](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49119129525), required job success, 12 successful and two skipped jobs. These are different trees from the composition preview. [#313 PR run](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49090016387) required success, with non-applicable jobs skipped; no independent runtime test for #313 in this pass.
- **Not run:** full backend/browser/transport graph, E2E delivery parity, held-out evaluation, calibration, production probes, paid APIs. A passing CI job is not sign-off.

### Master SPEC #320

Exact head `76a9fa1ddebc1b9bad5df804ae5ea79eea6b5843`, base `5eae795607ee0c4b841f2a98002d19f55b21fe3b`. Independently ran Git whitespace/changed-path checks, checked 13 Markdown files for balanced fences, confirmed candidate/review file paths using Git tree metadata, and checked the manifest only. [Required docs CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49124822511) passed; 4 successful / 10 skipped. No candidate rows, model, serving or transport tests.


### Delta checks

- #320 head `869b042da26e3a9c254ac0203e45b14eb08b86ca`, base `5eae795607ee0c4b841f2a98002d19f55b21fe3b`: independent Git whitespace/diff and ten-file document delta review; [required docs CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49125869338) 4 successful, 10 skipped, no runtime.
- #313 head `b705a878bc7443684fbb5ef74ed0b65b6e837e9a`, base `dc01cb74d7d8fc10ab7d83d754ccd9188a911620`: 16/16 focused unittest tests in `test_round4_benchmark_parity`, `test_round4_routing_metadata`, `test_round4_token_budget` on archived source. Clean environment, Python socket audit guard (not OS-level network isolation), no dataset assets. No paid APIs, real model, held-out rows, or full runtime CI executed here.
