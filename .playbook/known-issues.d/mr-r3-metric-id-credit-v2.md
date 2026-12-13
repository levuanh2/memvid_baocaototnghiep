# Duplicate ranked IDs inflated retrieval metrics (EVAL-DUP-01)

Root cause: every ranked occurrence was counted as a distinct relevant document.
`retrieval_metrics([7,7,7], {7}, 3)` produced recall=3 and nDCG>1.

The default metric version is now unique-credit-original-ranks-v2. Only the first
occurrence receives credit; duplicates still consume their original rank slots.
Precision retains denominator K, recall counts unique gold IDs, MRR is the first
hit, nDCG discounts the original positions, and F1 uses the corrected P/R.

Explicit occurrence-credit-v1 reproduces historical numbers. Old run files are
never rewritten. New manifests and exported retrieval/ablation/aggregate metadata
carry the version; missing manifest versions are labelled v1. Do not pool versions.
Tests cover all metrics, legacy replay, unchanged unique rankings and export integrity.
