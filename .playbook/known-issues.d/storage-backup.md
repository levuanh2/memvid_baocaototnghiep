## Storage backup: cleartext key, world-readable objects, loose resume (fixed V9.6, Codex #254)

**Symptom (review, not production):** `storage_backup.project` checked only the host and ref, so
`SUPABASE_URL=http://<ref>.supabase.co` sent the service key in cleartext. Run directories and
`objects/<sha256>` files took the default umask (0755/0644 with umask 022): users' documents were
readable by every local account. `--resume` accepted any `.partial` path and skipped any object
whose size matched, even if it had been rewritten or belonged to another project or bucket.

**Root cause:** the trust checks covered the project identity but not the transport, the
on-disk permissions or the resume source.

**Fix:**
- Only the plain `https://<ref>.supabase.co` origin is accepted: no other scheme, port, userinfo,
  path or query.
- Directories are created 0700 and object files 0600. An existing `--out` (or resumed run) with
  group/other bits is refused.
- A resumed run must carry this ref in its name and, if it has a summary, the same ref and bucket.
  An object is skipped only when the listing's `updated_at` and size both match the earlier row.

**Regression tests (`test_storage_backup.py`):** http, other port, path, userinfo; modes under
umask 022 and a 0755 `--out` (POSIX only, so CI Linux); resume of another project, another bucket,
and an object rewritten at the same size. Mutations removing the https, resume-project and
resume-updated checks are killed locally; the private-dir mutation needs the POSIX tests (CI).

**Prevention:** a tool that holds a secret validates the full URL, not just the host. A tool that
writes personal data sets its own modes instead of relying on the umask.

**V9.6 round 2 (Codex #254 P2):** the resume identity check read `summary.json`, which is written
only after the download loop. A run interrupted mid-loop had rows but no summary, and was
accepted for another bucket on its name alone. Each run now writes `run.json` (ref, bucket, 0600)
before the first object. `--resume` refuses a run without it or with a different ref or bucket.
Regression: `test_resume_of_an_interrupted_run_refuses_another_bucket`,
`test_resume_without_run_identity_is_refused`, `test_resume_of_an_interrupted_run_finishes_it`.
Mutations removing either check are killed.
