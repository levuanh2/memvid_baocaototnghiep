## SEC-4 orphan delete stays dry-run only (V9.5 Phase E)

The guarded delete (#251) re-checks Storage, database and both job stores immediately before
each delete, but the re-check and `storage.delete()` remain two operations. A writer outside the
app (an operator, manual SQL) can attach the old key in that gap (Codex residual P2). The race is
not closed in code. Closing it needs a claim/quarantine step (move to a quarantine prefix,
re-check, delete after a grace period) or a write-path lock in the app.

**Decision taken here:** `--yes` is refused (exit 2) and nothing is deleted from the command line.
Detect and dry-run plans still work. The delete logic stays covered by tests through `_delete()`.
Re-enabling needs owner decision 12 and a reviewed code change. No risk was accepted on the
owner's behalf.
