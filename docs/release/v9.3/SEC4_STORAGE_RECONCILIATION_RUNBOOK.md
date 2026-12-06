# SEC-4: Storage orphan reconciliation runbook

Finds uploaded files in private Storage that no document row points to. The detect mode is
**read-only**; nothing is deleted automatically. Deleting a confirmed orphan is a separate,
deliberate, owner-approved action.

- **Who:** the owner, or a maintainer the owner delegates in writing.
- **When:** daily during the first production week; weekly afterwards; and after any Storage or
  upload incident (failed deploy mid-upload, Storage outage, `STORAGE_ORPHAN` log line).
- **Where:** on the app host with the app's own environment. Not from a developer machine, and
  never against production Storage without the owner's go-ahead for that run.

## 1. Detect (read-only)

Run it inside the running backend container on the app host (its working directory is `/app`,
the contents of `BE/`; the `SUPABASE_*` variables and the database URL come from its environment),
from the deploy checkout, with the same compose file and env file the deploy scripts use
(`scripts/_lib.sh`):

```bash
docker compose -f docker-compose.prod.yml --env-file /opt/memvid/env/.env exec -T backend python -m scripts.doi_soat_object_storage
```

It lists every object key in the bucket (skipping `index/` and the storage probe prefix) and
reports the objects no `documents.file_path` refers to, **soft-deleted rows included**. It never
prints a key: keys are `{user_id}/{document_id}/{file name}`, so it prints a **label** per orphan,
`ORPHAN document_id=<uuid>`, or `sha256:<12 hex>` for a key of any other shape. Output is safe to
paste into the audit log. Also search the app log for `STORAGE_ORPHAN document_id=<id>` since the
last run.

## 1b. `sha256:` labels

**`sha256:` labels are never deleted by this runbook** (the script refuses them). They mark a key
that is not `{user_id}/{document_id}/{file}`, so there is no document id for the in-flight check.
Record them in the audit log by label and hand them to the owner for investigation (who wrote the
object, and when). Only `document_id=` labels continue to §2.

## 2. Deleting approved labels (V9.4: guarded script mode)

The operator no longer resolves keys by hand: the script does it and never prints a key.

1. **Owner approval:** the owner approves the exact list of `document_id` labels (count + labels)
   in writing, from a §1 run.
2. **Dry run** (same command prefix as §1):
   `... exec -T backend python -m scripts.doi_soat_object_storage --delete <id> <id> ...`
   It re-reads Storage and the database in that run and prints `WOULD DELETE document_id=<id>`
   or `REFUSED document_id=<id>: <reason>` per label. A label is refused unless **all** hold:
   - it is a document UUID (`sha256:` and other labels refused);
   - exactly one object in the bucket carries it, and no `documents.file_path` points to it
     (soft-deleted rows count as references; `index/` and the probe prefix are never candidates);
   - no `documents` row has that id (uploaded, processing, soft-deleted or any other status);
   - no active job (`pending`, `queued`, `running`, `processing`, `interrupted`) mentions it in any
     job store: Postgres `jobs`, the guided ledger `guided_mindmap_jobs` (production) and the
     legacy `jobs.sqlite`. A store that cannot be read stops the run;
   - Storage's `created_at` is more than **24 hours** ago (unknown age is refused).
   An argument that is not a document UUID is reported by position, never echoed. Repeating a
   label is an error.
3. **Delete: DISABLED since V9.5.** `--yes` now exits 2 and deletes nothing. The text below
   describes the delete path as written and tested (`_delete()`), kept for the owner decision
   (decision 12: fund a claim/quarantine step or a write-path lock, or accept the residual race).
   Re-enabling it is a code change that needs its own review. As written: Each label is checked again (Storage, database, job
   stores) immediately before its delete and deleted only if it still passes. This narrows but
   does not close the gap between that check and the delete; the 24 h rule and the fact that the
   app never reuses a document id for a new upload cover it. Each delete's result is checked, then
   Storage is listed again and each label prints `DELETED`, `DELETE FAILED` or `STILL PRESENT`.
   Exit code 0 only if every requested label was deleted.
4. Re-run §1: the deleted labels must be gone. A refused label is left for the next run or for
   investigation; never delete it by another route.

Scenarios (fake Storage, no network): `BE/tests/test_storage_guarded_delete.py`.

## 3. Audit log

One line per run in the private operations log:
`date | operator | candidates n | approved n | deleted n | document ids | approver`.
No user ids, file names or contents. Keep the log 1 year.

## 4. If something looks wrong

- Many candidates at once, or candidates younger than a day: stop; investigate the upload path
  (a broken DB write after a successful upload) before deleting anything.
- A candidate matches a document a user reports missing: restore the row from backup instead of
  deleting the object.
