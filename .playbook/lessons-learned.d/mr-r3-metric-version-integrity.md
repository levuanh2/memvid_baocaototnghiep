# Validate metric-version integrity before labeling or filtering

When the manifest establishes a run's semantics, verify any explicit row
version agrees instead of overwriting evidence of disagreement. Validate
the run even if some rows will later be excluded from scoring. Missing
historical metadata and explicit unsupported metadata are distinct cases.
