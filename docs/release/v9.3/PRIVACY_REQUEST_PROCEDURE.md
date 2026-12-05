# Manual privacy and account-recovery procedure (until N3 / N5 ship)

V9.3 has no in-app password recovery (N3) and no in-app data export or deletion (N5). Until
they ship in V9.4, the operator below handles these requests by hand. This procedure must be
operational before V9.3 is released.

- **Operator:** the owner, or a maintainer the owner names in writing.
- **Channel:** the support contact shown to users (owner to publish it before release).
- **Target time:** acknowledge within 3 working days; complete within 30 days.
- **Log:** one line per request in the private operations log: date, request type, internal
  user id, actions taken, operator. No document content, no file names, no passwords.

## 1. Verify the requester

1. Reply only to the email address registered on the account.
2. Ask the requester to confirm from that address. Never act on a request from another address,
   a chat message or a phone call alone.
3. Look up the internal user id once (`users` table by email) and use only that id afterwards.

## 2. Account recovery (N3 substitute)

Two kinds of account exist (`users` row; `identities` row only for NKS):
- **NKS accounts** (`identities.provider = 'nks'`): the password belongs to NKS. Ask the NKS
  administrator to issue a reset to the registered address.
- **Local StudyMap accounts** (email + password, `users.password_hash`, no `identities` row):
  since V9.5 the operator never sets or sees a password. After verifying the requester, run on
  the app host, inside the backend container:
  `python -m scripts.tao_link_dat_lai_mat_khau --user-id <id> --base-url https://<app host>`.
  `--base-url` must be one of the origins in the backend's `CORS_ORIGINS` (with `*` or unset the
  tool refuses). It prints one link (`/reset-password#<token>`). Send only that link, only to the registered
  address. The user picks the new password. The link works once, expires after 30 minutes, dies
  if the user's sessions are revoked or the password changes, and its use signs out every
  existing session. NKS accounts are refused by the tool. If the link expires, make a new one.

Log the request either way. Never send a password, and never send a reset link through any other channel.

## 3. Data export (N5 substitute)

Collect, for the verified user id only. Child tables have no `user_id`; select them through their
parent ids.

| Store | What | How |
|---|---|---|
| Postgres | `users` profile fields, `identities`, `collections`, `documents` metadata, `jobs`, `guided_mindmap_jobs` | Read-only SQL by `user_id` (read-only role) |
| Postgres | `quizzes` -> `quiz_questions`; `quiz_attempts` -> `quiz_answers`; `knowledge_maps` -> `knowledge_nodes`, `knowledge_edges`; `review_plans` -> `review_plan_items`; `concept_masteries` | Parent by `user_id`, children joined on the parent id |
| Postgres | `usage_entitlements`, `usage_reservations`, `usage_events` | Read-only SQL by `user_id` |
| SQLite, app volume | `conversations.sqlite`: `conversations` by `user_id`, then `conversation_messages` by those conversation ids (no `user_id` column); mind maps, summaries, sessions, jobs by `user_id` | Read-only query |
| SQLite, app volume | `checkpoints.sqlite` (graph state of the user's jobs, keyed by `thread_id` = job id) | By the user's job ids |
| Supabase Storage | Original uploaded files under the user's prefix | Download that prefix only |
| Browser | Notes (localStorage) | Not on the server; tell the user they live in their browser |

`logs.sqlite` (node timings, kept 7 days) is operational, not exported; it is purged by retention.

Deliver as one archive over a channel the user controls; delete the operator's copy after
delivery and log that.

## 4. Data deletion (N5 substitute)

1. Confirm identity and that the user wants deletion, in writing.
2. Run the export first if the user asked for one.
3. **Back up** before deleting (the database backup in force; note its time in the log).
4. **Live documents first, through the app's own deletion path.** For each of the user's documents
   that is not soft-deleted, run the same code as `DELETE /sources/<source_id>` (`delete_source_v2`
   in `BE/app/main.py`) from a shell on the app host: it removes the input file, the Storage object,
   the document's vectors from the active index, its memory-tree nodes, its registry entry and its
   mind maps. It returns 404 for soft-deleted documents; step 7 covers those. There is no admin
   endpoint for this in V9.3 (V9.4 N5 should add one).
5. Delete, for that user id only, in this order:
   - SQLite: `conversation_messages` for the user's conversation ids, then `conversations`; mind
     maps, summaries, sessions, jobs by `user_id`; checkpoints whose `thread_id` is one of the
     user's job ids.
   - Postgres usage ledger: `usage_events`, then `usage_reservations` (an event references its
     reservation with `ON DELETE RESTRICT`), then `usage_entitlements`.
   - `guided_mindmap_jobs` by `user_id` (no foreign key).
   - The `users` row: foreign keys cascade to identities, collections, all documents (soft-deleted
     included) and their sections/chunks, knowledge maps, quizzes, attempts, masteries and review
     plans; `jobs.user_id` is set to NULL.
6. **Storage leftovers:** list the user's Storage prefix; anything still there after steps 4-5 is
   deleted now (the document rows are gone, so these are the user's own files, not SEC-4 orphans).
7. **Retrieval index, always:** step 4 removes vectors but the chunk text store
   (`chunks.sqlite` in the index directory) keeps rows, and soft-deleted documents were skipped.
   Rebuild from Postgres after the cascade: `python -m scripts.dung_lai_index_tu_postgres --thuc-hien`
   (add `--persist` when remote index persistence is on, or a restarted instance restores the old
   `index/` copy). Without `--thuc-hien` it is a dry run and changes nothing. Promotion replaces the
   whole active index directory, chunk text store included, but moves the old one to an
   `<index>_backup_<time>` directory: delete the backups that predate this rebuild, they still hold
   the user's text. If no other user's chunk remains the script refuses to promote an empty index;
   then remove the index directory contents by hand. Memory-tree nodes of soft-deleted documents
   are not covered by the rebuild: purge them by source stem with the same helper step 4 uses
   (`_purge_memory_tree`). Flush the Redis answer/retrieval cache for that user's scope or wait for
   the TTL (answers 48 h, retrieval 1 h).
8. Confirm to the user; log every step.

Hosted operations (Storage, database) follow the governance in force: they are not run from a
developer machine without the owner's explicit approval.
