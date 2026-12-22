# R4-03 follow-up: typed fixture terminal outcomes

Scope: offline Draft #313 only, reviewed base
`1e9602a7fc47e6f506ea308ce2c6803286858b87`. This addresses CL-R4-001/002 in
the [Claude review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321196425);
independent re-review is outstanding. No HTTP handler, provider, production
flags, or data was changed.

| Observation | Outcome |
| --- | --- |
| Invalid scope | An empty/unresolved selection is rejected before dispatch. A non-valid scope proof also fails closed. Contentless `FixtureTerminalError(INVALID_SCOPE)`, mapping to 403 and no pipeline ID. Verification abstention is not evaluated. Success, retrieval miss, and terminal G counters must not include it. |
| Successful authorized retrieval with empty or structurally insufficient evidence | Terminal G with a fixed pre-generation reason; a permitted, budgeted D-to-B retry can precede the terminal decision. |
| Retrieval throws, times out, or fails its contract | Contentless retrieval error or timeout, not empty evidence. Budget/cancellation stops keep a typed terminal error and any existing budget stop detail. |
| Evidence provenance/reranker fails its contract | Contentless terminal error, not G. |
| Draft fails claim or citation policy | Contentless `FixtureVerificationWithheld` in both verifier implementations. Diagnostic axes are fixed-label metadata; no draft is returned. Neither executable route nor G. |

The classifier and executable fixture registry expose A/B/D. The deprecated
`EMPTY` router input is removed: a normal empty result must come from an actual
successfully completed scoped fixture retrieval, not a caller-supplied flag.
The historical G column remains in routing summaries at zero for format
compatibility. A runs exactly once in shadow regardless of recommendation.

## Evidence

- Seven focused status tests and 114 complete offline tests passed; the existing
  backend CI entry point invokes the same suite and passed locally.
- All 150 scope-corrected development recommendations and route reasons are
  unchanged case by case. Declared-primary provisional agreement 80/135;
  separate all-row unknown-scope fallback 95/150. Shadow actual A once per row.
- Thirteen valid prior synthetic route cases are unchanged (11/13 proxy
  agreement). The old synthetic chooser-injected G record was retired; an
  independently checked completed-empty B/D case now tests terminal behavior.
  Old 12/14 router diagnostics have a different denominator and are historical.
- No held-out assessment, inference about answer quality, or runtime behavior.

Commands from `BE`:

```sh
python -m unittest -v evaluation.test_round4_terminal_contract
python -m unittest discover -s evaluation -p 'test_round4*.py' -q
python -m evaluation.round4_router_eval --timing-repeats 1
python -m evaluation.round4_shadow_execution_eval
```

## Follow-up checkpoint: reranker and Vietnamese routing regression

- R4-PD-004 was fixed at `78a61079c4828497e5b59461c182a0a879579cd6`.
  [Exact-head CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49162883989) and Personal Dot's
  scoped advisory review passed on that head; neither is serving approval.
- CL-R4-007: synthetic regression tests pin the existing conservative A route
  for Vietnamese folded lookalikes (`phân tích`, `phần mềm`, `mức tiêu thụ`),
  including decomposed Unicode. Positive controls keep D for explicit section
  and document summaries. Test-only, no router behavior or benchmark data changes.
- 115 offline tests passed with networking isolated and no corpus/dev/held-out
  assets; the default-development CLI aggregate test was omitted. No provider
  or serving execution. Fresh review applies only to the new exact head.
- CL-R4-003–006 remain open. Next dependency: pass the canonical carrier through
  fixture stages (003), then bind verification to context's included IDs (004).
  No serving change or adoption decision follows from these fixture checks.
