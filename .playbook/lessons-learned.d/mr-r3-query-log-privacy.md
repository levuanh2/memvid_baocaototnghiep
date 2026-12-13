# Protect diagnostics at their source

Redact before emitting a diagnostic, not only at the graph or HTTP boundary.
Apply the same rule to exception messages intended for stderr or persisted run
status. Test that safe fallbacks and typed statuses still work after changes.
