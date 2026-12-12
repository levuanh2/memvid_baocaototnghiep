# Gate before you generate; a timeout around a paid call is not a cancel (Round 2 PR-1c, 2026-12-11)

- **Nearest neighbour is not "relevant".** A vector index always returns something. A path that answers whenever search returns a hit needs an explicit relevance decision, and that decision must sit before the LLM call, not after.
- **A similarity threshold belongs to one embedding space.** Squared L2 has a different scale per model and pooling. Store the identity the threshold was measured on next to the number, and ignore the number elsewhere. Until it is calibrated, use a rule that does not need a number (here: the question type) and say so in the route reason.
- **Changing a gate exposes the classifier behind it.** The new gate made a misclassified overview question ("nói về gì") take a worse path. When a decision starts depending on an existing heuristic, test the heuristic on the real phrases users type.
- **`run_with_timeout` stops waiting; it stops nothing else.** Put the timeout around the cheap, idempotent part (search). If it wraps a paid generation and a fallback generates again, every slow provider response is paid for twice.
- **Stored references go stale.** Ids frozen into a derived structure (tree `chunk_refs`) must be re-checked against the live index and the caller's scope at read time.
