# SEC-4: Storage orphan reconciliation runbook

Finds uploaded files in private Storage that no document row points to. The script is
**read-only**; nothing is deleted automatically. Deleting a confirmed orphan is a separate,
deliberate, owner-approved action.

- **Who:** the owner, or a maintainer the owner delegates in writing.
- **When:** daily during the first production week; weekly afterwards; and after any Storage or
  upload incident (failed deploy mid-upload, Storage outage, `STORAGE_ORPHAN` log line).
- **Where:** on the app host with the app's own environment. Not from a developer machine, and
  never against production Storage without the owner's go-ahead for that run.

## 1. Detect (read-only)

```bash
cd BE && python -m scripts.doi_soat_object_storage
```

It lists every object key in the bucket (skipping `index/` and the storage probe prefix) and
prints the keys no `documents.file_path` refers to, **soft-deleted rows included**. Output is
counts and document ids only: no secrets, user ids or file names. Also search the app log for
`STORAGE_ORPHAN document_id=<id>` since the last run.

## 2. Before any deletion (every step, every candidate)

1. **Recheck DB references**, soft-deleted rows included (the script already does; re-run it).
   An object a soft-deleted document still points to is a deletion question for that user, not
   an orphan.
2. **In-flight check:** the candidate's document id has no `uploaded` or `processing` row and no
   queued/running ingest job (`jobs` table) or guided job referring to it.
3. **Grace period:** the object is older than **24 hours** (its creation time in the Storage
   dashboard; the script does not print it). Younger objects are left for the next run.
4. **Revalidate:** run the script again immediately before deleting; the candidate must still be
   listed.
5. **Owner approval:** the owner approves the exact list of keys (count + document ids) in writing.
6. Delete only the approved keys, one by one, through the Storage API with the app's secret key.

## 3. Audit log

One line per run in the private operations log:
`date | operator | candidates n | approved n | deleted n | document ids | approver`.
No user ids, file names or contents. Keep the log 1 year.

## 4. If something looks wrong

- Many candidates at once, or candidates younger than a day: stop; investigate the upload path
  (a broken DB write after a successful upload) before deleting anything.
- A candidate matches a document a user reports missing: restore the row from backup instead of
  deleting the object.
