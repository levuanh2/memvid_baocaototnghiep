# Keep query and evaluation diagnostics free of payloads

The graph sink alone cannot undo logs written by nested retrieval, reranking,
or NLI fallbacks. A provider construction error could also propagate its raw
text. Evaluation preflight reasons are persisted and surfaced by the CLI, so
model identifiers and index artifact names do not belong in those reasons.

Use fixed messages and allowlisted exception classes at these boundaries,
preserving fallback behavior and preflight status. Synthetic privacy tests
cover provider construction, ranking fallback, and safe evaluation messages.
The change does not inspect, remove, or rewrite historical log files.
