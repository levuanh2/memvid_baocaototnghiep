## Backup gate accepted an archive the restore tool refuses (fixed V9.6, Codex #255 P2)

**Symptom (review):** `backup_gate._tar_ok` checked member names only. A fresh, checksummed
tar.gz with a symlink, hard link or FIFO member under a safe name passed the gate, but
`scripts/restore.sh` refuses link and special members, so the backup the deploy relied on could
not be restored.

**Root cause:** two tools read the same archive format with different rules.

**Fix:** the gate accepts plain files and directories only, the same contract as `restore.sh`.
**Regression:** `test_archive_with_a_member_restore_would_refuse_is_refused` (symlink, hard link,
FIFO). **Prevention:** when one tool accepts what another must later consume, the accepting check
is at least as strict as the consumer.
