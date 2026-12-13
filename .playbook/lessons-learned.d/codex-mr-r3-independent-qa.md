# Independent QA boundaries (2026-12-13)

- A green docs-only PR can skip backend integration; record exact SHA, event and job outcomes, not just workflow conclusion.
- Scoped search recall needs an exact authorized-subset oracle. Fraction-based overfetch can still miss every authorized result, even below its cap.
- A pre-write cache check is not atomic with a later embedding/Redis write. Force invalidation between those stages with Events.
- Provenance and semantic support are separate claims. A correct citation can accompany a wrong number or an unsupported second claim.
- Offline graph evaluation must isolate newly introduced deployment policy dependencies, including authentication flags, and preserve error semantics.
- A full test suite is not automatically offline: inspect external-source tests and prove isolated services before broad execution. Independent synthetic suites deny sockets explicitly.
- Candidate dataset validation must not silently enter frozen-only hash preflight. The independent validator now reports hash verification NOT RUN for a non-frozen candidate, and has a regression control for that boundary.
- Synthetic reviewer metadata tests a validator contract; it does not constitute human annotation.
