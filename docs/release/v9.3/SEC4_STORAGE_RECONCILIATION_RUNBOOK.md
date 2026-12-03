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

## 1b. Resolve labels to exact keys (private, operator's terminal only)

The owner approves labels; only the operator holds the exact key each label maps to, because a key
contains a user id and a file name. Resolve it on the app host, inside the backend container (same
command prefix as §1; a bare host shell has no `SUPABASE_*` variables and fails closed), in the
operator's terminal, and keep it there: never paste a key into the audit log, a ticket, chat or a
PR.

```bash
docker compose -f docker-compose.prod.yml --env-file /opt/memvid/env/.env exec -T backend python - <<'PY'
from app.domains.documents import storage
labels = {"<label from step 1>", "<another label>"}   # document ids or sha256:<12 hex>
for key in storage.list_keys():
    if key.startswith(storage.NON_DOCUMENT_PREFIXES):
        continue
    label = storage.document_id_of(key)
    if label in labels:
        print(label, key)
PY
```

Each label must resolve to exactly one key. A label with no key (already gone) or with several
keys is not deleted in this run; note it in the audit log by label.

**`sha256:` labels are never deleted by this runbook.** They mark a key that is not
`{user_id}/{document_id}/{file}`, so there is no document id for the in-flight check in §2. Record
them in the audit log by label and hand them to the owner for investigation (who wrote the object,
and when). Only `document_id=` labels continue to §2.

## 2. Before any deletion (every step, every candidate)

1. **Recheck DB references**, soft-deleted rows included (the script already does; re-run it).
   An object a soft-deleted document still points to is a deletion question for that user, not
   an orphan.
2. **In-flight check** (`document_id=` labels only): the candidate's document id has no `uploaded` or `processing` row and no
   queued/running ingest job (`jobs` table) or guided job referring to it.
3. **Grace period:** the object is older than **24 hours** (its creation time in the Storage
   dashboard; the script does not print it). Younger objects are left for the next run.
4. **Revalidate:** run the script again immediately before deleting; the label must still be
   listed, and step 1b must still resolve it to the same single key.
5. **Owner approval:** the owner approves the exact list of **labels** (count + labels) in writing.
   The operator, not the approver, holds the resolved keys.
6. Delete only the keys resolved from approved labels, one by one, from the same terminal:
   `storage.delete(key)` (the app's own client, secret key from the app environment; it returns
   `False` instead of raising, so check it). Re-run step 1:
   the deleted labels must be gone.

## 3. Audit log

One line per run in the private operations log:
`date | operator | candidates n | approved n | deleted n | document ids | approver`.
No user ids, file names or contents. Keep the log 1 year.

## 4. If something looks wrong

- Many candidates at once, or candidates younger than a day: stop; investigate the upload path
  (a broken DB write after a successful upload) before deleting anything.
- A candidate matches a document a user reports missing: restore the row from backup instead of
  deleting the object.
