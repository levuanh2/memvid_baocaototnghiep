# Keep evaluation scope separate from relevance labels

Preserve explicit experiment inputs through candidate-to-reviewed serialization. Never use
gold evidence as a fallback for a missing selected-source field, and don't confuse corpus
membership with selected sources for an evaluation item. Validate per-document span identity
and coverage on both sides of the export/import boundary.
