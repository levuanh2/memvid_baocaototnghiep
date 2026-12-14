# Test evidence

- **Executed independently, offline:** Git merge-tree composed `5b690bcfad84ad7465a72672f4daa4ff298e8f1d` with `5eae795607ee0c4b841f2a98002d19f55b21fe3b` without conflict. Tree `169fa9eff820642c1a19e4298e597b7a955d9a5c`; Git whitespace check clean. Two focused component checks: already-rejected terminal outcome demonstrated the status regression; ordinary empty evidence control retained INSUFFICIENT_EVIDENCE. Used the exact source helper and gate, no Flask server, retrieval/provider, secrets or network in the test.
- **Externally verified CI, not executed here:** [#319 integration push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49120194233), 14/14 success; [#311 PR run](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49119129525), required job success, 12 successful and two skipped jobs. These are different trees from the composition preview. [#313 PR run](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49090016387) required success, with non-applicable jobs skipped; no independent runtime test for #313 in this pass.
- **Not run:** full backend/browser/transport graph, E2E delivery parity, held-out evaluation, calibration, production probes, paid APIs. A passing CI job is not sign-off.

### Master SPEC #320

Exact head `76a9fa1ddebc1b9bad5df804ae5ea79eea6b5843`, base `5eae795607ee0c4b841f2a98002d19f55b21fe3b`. Independently ran Git whitespace/changed-path checks, checked 13 Markdown files for balanced fences, confirmed candidate/review file paths using Git tree metadata, and checked the manifest only. [Required docs CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49124822511) passed; 4 successful / 10 skipped. No candidate rows, model, serving or transport tests.


### Delta checks

- #320 head `869b042da26e3a9c254ac0203e45b14eb08b86ca`, base `5eae795607ee0c4b841f2a98002d19f55b21fe3b`: independent Git whitespace/diff and ten-file document delta review; [required docs CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49125869338) 4 successful, 10 skipped, no runtime.
- #313 head `b705a878bc7443684fbb5ef74ed0b65b6e837e9a`, base `dc01cb74d7d8fc10ab7d83d754ccd9188a911620`: 16/16 focused unittest tests in `test_round4_benchmark_parity`, `test_round4_routing_metadata`, `test_round4_token_budget` on archived source. Clean environment, Python socket audit guard (not OS-level network isolation), no dataset assets. No paid APIs, real model, held-out rows, or full runtime CI executed here.

## Round 3 integration and Round 4 base-sync

- #311/integration: three offline terminal-contract component checks independently passed on `9918580a12f42c095ad89358e33b65ac34862681`, tree `dd951c077fa5a49bfda65fbd90f0c56563f28cbc`. Actual transaction/transport tests not run independently. [Push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018): exact ref, 14 of 14 jobs, no deployment.
- #313: `399124e4d720b545cffae11b6f7161bde1ae5382` clean-merge tree `7b697bf4731b80b200ade5765870d1b28fbf0b1f`. Ran 101 fixture unittest tests with a process-level socket guard and no data assets. The CLI development dataset case was not included in the passing selection; initial discovery without assets reached that missing-data error. Not a full 102-run or held-out evaluation. [Exact PR CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49136877300): seven successful/seven skipped.

## Exact heads checked at latest wake

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321668050), `2172d8e5922830385bea1f62e0d8b0c0887373f5`: archived `BE/evaluation` and `BE/shared` without data assets; 110 unittest fixture tests passed with socket audit hook; excluded four CLI-named tests (not a full-suite result). A separate benign stub returning `None` from B's reranker raises uncaught `TypeError` before the typed terminal; acceptance in R4-PD-004. CI 49150525826 7 successful / 7 skipped.
- [#324](https://github.com/levuanh2/memvid_baocaototnghiep/pull/324#pullrequestreview-6321667616), `6258aad088f2e635e40785fb0e6754b88757d94d`: archived three implementation modules with no env credentials, Redis/RQ stubs and socket audit hook. Checked fixed connection log, backoff/unknown category, fail-closed, fallback, stats and reconciliation. No real Redis/RQ or Flask run. CI 49141330506 7 successful / 7 skipped.
- [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321668943) and [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321668463): Git whitespace clean, docs-delta inspection; CI 49150034994 and 49140899116 each 4 successful / 10 skipped. No #319 mutation run by Personal Dot.

## Second wake

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322231796): 111 exact-head data-free fixture unittests passed; four CLI-named tests omitted, Python socket audit hook, no dataset/models. CI 49162883989 (7 successful, 7 skipped).
- [#326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326#pullrequestreview-6322232690): independent stdlib controls from the exact-head archive on the POSIX idle-worker lease fixture. Observed readiness then lease release for all three; timeout 1.50s, cancellation 0.09s, typed FAILED/no aggregates or runtime directory 1.50s. Not a pytest rerun, escaping descendants or real-model evidence. CI 49152657015 (7 successful, 7 skipped).
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322231327) static design/contract inspection only; no security-gap reproduction. CI 49151834675 (7 successful, 7 skipped). [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6322232198) docs diff only; CI 49152055396 (4 successful, 10 skipped).

## Third wake

[#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322838419): 112 exact-head fixture unittests passed with no data assets and Python socket guard; four CLI-named tests omitted. Unicode regression covers NFC/NFD and positive explicit scope controls. CI 49175696460 had seven successful and seven skipped jobs. [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322837776): one docs-file delta; Git whitespace and static review only. CI 49164912437 had seven successful and seven skipped. No real-model evaluation.

## Canonical and design delta

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6323501428): 115 fixture unittests independently passed on a data-free archive with Python socket audit guard; four CLI-named omissions. Scope/reorder/fallback checks apply to canonical offline B/D only. CI 49188397361 seven successful/seven skipped. No real models or providers.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6323500663): static review of one design file and Git whitespace only. CI 49177574370 seven successful/seven skipped. No runtime or security reproduction.

## Context membership / SEC-04 gates

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324237229): 118 exact-head data-free fixture unittest passes, four CLI-named omissions, Python socket guard; no corpus/assets/models/network. Verifier membership follows trusted builder IDs, not proof of semantic support. CI 49201894537 seven successful/seven skipped.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324236565): single documentation delta and Git whitespace check; no runtime. CI 49190406948 seven successful/seven skipped.

## Replay and handoff delta

[#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324946780) passed 122 independent data-free fixture unittests, four CLI-named omissions. #323/#325 static docs review only. No runtime/benchmark.

## 14 Dec ICT — metric export, benchmark preflight, public design

- [#327](https://github.com/levuanh2/memvid_baocaototnghiep/pull/327#pullrequestreview-6325425883) `b8aac991cdd01f6ca24e0b2bff94ddb8a759d33f` on `900b4a998ccdad4a7a496cd9d4ef29e70496162e`: REQUEST_CHANGES, COR-PD-003 unlabelled retrieval row silently stamped at export; reproduced with two invented runs.
- [#328](https://github.com/levuanh2/memvid_baocaototnghiep/pull/328#pullrequestreview-6325427997) `abc2931ed338662be54e3653df6dba99e608db12` on `900b4a998ccdad4a7a496cd9d4ef29e70496162e`: APPROVE, documents-only preflight; COR-03 and run conditions still pending.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325427064) `0ff1289c3e5d9d8e4933188cfea83a3b3562a98c` on `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES, design only; SEC-PD-007 require non-reused worker incarnation and lease-specific fence.

#327 static review plus local two-run data-free check (no full suite). #325/#328 static doc inspection. Integration unchanged, no benchmark or production authorization.
