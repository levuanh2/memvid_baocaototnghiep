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

Accounts authenticate through NKS. The operator does not see or set passwords.
1. Confirm identity (section 1).
2. Ask the identity provider (NKS) administrator to issue a reset to the registered address.
3. Log the request. Never send a password or reset link through any other channel.

## 3. Data export (N5 substitute)

Collect, for the verified user id only:

| Store | What | How |
|---|---|---|
| Postgres | `users` profile fields, `collections`, `documents` metadata, `quizzes`/`quiz_questions`, `quiz_attempts`/`quiz_answers`, `concept_masteries`, `review_plans`/`review_plan_items`, `knowledge_maps` (+ nodes, edges) | Read-only SQL filtered by `user_id` (read-only role) |
| Postgres | `usage_entitlements`, `usage_reservations`, `usage_events` | Read-only SQL by `user_id` |
| SQLite on the app volume | conversations + messages, mind maps, summaries, sessions, jobs | Read-only query by `user_id` |
| Supabase Storage | Original uploaded files under `<user_id>/<document_id>/` | Download the user's own prefix only |
| Browser | Notes (localStorage) | Not on the server; tell the user they live in their browser |

Deliver as one archive over a channel the user controls; delete the operator's copy after
delivery and log that.

## 4. Data deletion (N5 substitute)

1. Confirm identity and that the user wants deletion, in writing.
2. Run the export first if the user asked for one.
3. **Back up** before deleting (the database backup in force; note its time in the log).
4. Delete, for that user id only:
   - Storage objects under `<user_id>/` (check each against `documents.file_path` first; the
     SEC-4 runbook rules apply).
   - SQLite rows by `user_id` in conversations/messages, mind maps, summaries, sessions, jobs.
   - `guided_mindmap_jobs` rows by `user_id` (no foreign key; not removed by cascade).
   - The `users` row: foreign keys cascade to identities, collections, documents and their
     sections/chunks, knowledge maps, quizzes, attempts, masteries and review plans; `jobs.user_id`
     is set to NULL.
   - Usage ledger rows by `user_id` (`usage_*`, no foreign key).
5. **Vector index and caches:** chunk text of the user's documents can remain in the shared FAISS
   index and the Redis answer/retrieval cache. Rebuild the index from Postgres after the cascade
   removed the chunks (`python -m scripts.dung_lai_index_tu_postgres`), and flush cache keys of that
   user's scope or wait for the TTL (answers 48 h, retrieval 1 h).
6. Confirm to the user; log every step.

Hosted operations (Storage, database) follow the governance in force: they are not run from a
developer machine without the owner's explicit approval.
