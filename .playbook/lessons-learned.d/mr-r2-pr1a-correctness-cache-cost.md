# Parallel lists, honest statuses and versioned caches (Round 2 PR-1a, 2026-12-11)

- **Parallel lists need one projection function.** Each node had its own copy of "reorder chunks, ids, stems". One copy forgot stems, and the UI named the wrong document. Several lists that must stay aligned are a single concept; reorder them in one place.
- **A fallback must say it is a fallback.** Swallowing an error and returning a plausible-looking result (identity order, score 0.0) passed every test and fooled telemetry and CRAG. Return the status with the result.
- **Score scales are part of the contract.** "Relevance score" meant logits for one backend, probabilities for two others and 0–10 for the LLM. A single sigmoid broke three of the four quietly.
- **A cache key must name the data version it was computed from.** Check it again at write time, inside the lock, or a query that began before a delete writes the deleted data back.
- **Fix the paid call, keep the behavior.** The per-query embedding probe fed a value nobody read. Before tightening an identity check, check what production's stored label actually says. Here it was wrong but self-consistent, and a stricter check would have silently turned off the main answer path. Unknown identity keeps the old behavior and is reported as unknown.
