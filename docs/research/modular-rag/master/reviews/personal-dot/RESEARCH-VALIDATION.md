# Research validation

## RES-PD-001 — identify what the verification contrast measures

Before registering the benchmark, compare paired pre-generation admission, realized routes, input context, fallback, and generation settings across adaptive arms. The prototype has an explicit strict preflight plus a changed post-generation verdict/publication. We did **not** observe or prove pre-generation divergence on valid typed inputs. If parity cannot be established, label the measured effect a verification-policy bundle, not the causal effect of a claim verifier alone.

Keep the all-query denominator paired (include failures, skips and abstentions), pre-register eligible B/D analysis and an A-route negative control, and account for correlation within source-document clusters. Fixed B identifies only adaptive-vs-B, not superiority over all static options. Acceptance: freeze the above assumptions before any held-out run and report them alongside versioned models and seeds.

The corrected comparison is 80/135 vs 69/135 on the same development subset, against provisional labels. 95/150 contains 15 forced legacy fallback rows and is separate. Neither is held-out accuracy. The synthetic corpus is not human-validated; no Memory Tree calibration, model-quality or rollout claim is supported by this review.

## Follow-up — Master SPEC

#313 `b705a878` explicitly labels a verification-policy bundle and prespecifies parity and paired reporting. That addresses the labeling part of RES-PD-001; actual runtime parity and a genuine benchmark remain NOT RUN. The remaining candidate-split and B–D preregistration gates are in [the #320 review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320530078).

## R7 follow-up

[RES-PD-002](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321143525): gate still rejects unresolved multi-document scope. Accept only source access scopes independently declared before evidence review and versioned; do not use evidence-derived IDs as execution scope. The committed v2 candidate split is not blind. Verified protocol requirements, not candidate rows or human results. Import only canonical adjudicated labels with provenance; keep independent rater packets locked and report missingness/coarse/fine agreement separately. Synthetic checks are tooling evidence. No benchmark.

## Current Master SPEC delta

[#320 exact-head review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321668943) confirms 78+78 priority labels pending, tentative second rater, adjudication separate, answer graders separate from corpus annotations, and committed candidate-test exploratory. Independent math sanity check with no data: idealized 78 independent pairs, McNemar exact two-sided conditional test gives 42.46% at d=.20 and +10 pp; passes 85% at 16 pp for d=.20 (15 pp is 84.42%) and 19 pp for d=.30 (18 pp is 80.97%). Not corpus power, runtime parity, or a result. Held-out rows not opened. Benchmark NOT RUN.

## RES-PD-003: label exposure before first ratings

[Finding](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6324236340), static inspection of the review UI. The current screen shows AI proposals before Save. Separate reviewer IDs are not protection from shared anchoring. Acceptance: source-first view and payload start with question, independently declared scope and source text only; lock raw blind-to-peer first ratings before optional AI reveal; report source-first and AI-assisted agreement separately. Optional calibration on invented/development cases, excluded from agreement and benchmark. No rows or human ratings checked.
