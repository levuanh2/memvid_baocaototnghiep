"""V93-SEC-4: list private storage objects that no document row points to.

    python -m scripts.doi_soat_object_storage                          # detect, READ-ONLY
    python -m scripts.doi_soat_object_storage --delete <id> [<id> ...] # dry run
    python -m scripts.doi_soat_object_storage --delete <id> ... --yes  # delete (owner-approved)

A failed upload deletes its object and, when that delete fails, logs
`STORAGE_ORPHAN document_id=<id>`. Detect mode confirms such keys against the database: it lists
every object key in the bucket (skipping the vector index and the storage probe) and prints the
ones no `documents.file_path` refers to (soft-deleted rows included). It deletes nothing.

Delete mode (V9.4) replaces the runbook's hand-typed key resolution. It takes the owner-approved
`document_id` labels, re-reads Storage and the database in the same run, and deletes a label's
object only when all hold (`plan_deletions`):
- the label is a document UUID (`sha256:` labels and anything else are refused);
- exactly one unreferenced document object carries it (not under `index/` or the probe prefix);
- no `documents` row has that id (in flight, soft-deleted or otherwise known);
- no pending/running job mentions it (`jobs.input_json` or `result_id`);
- the object is older than 24 hours by Storage's `created_at` (unknown age is refused).
Without `--yes` it only prints what it would delete. After deleting it lists Storage again and
reports a label whose object is still there. Exit 0 only when every requested label was deleted
(or, in a dry run, would be).

Reads SUPABASE_URL / SUPABASE_SECRET_KEY / SUPABASE_STORAGE_BUCKET and the app database URL
from the environment. Prints counts and document ids only: never secrets, keys, user ids or
file names.
"""

from __future__ import annotations

import argparse
import uuid
from datetime import datetime, timedelta, timezone

GRACE = timedelta(hours=24)
ACTIVE_JOB_STATUSES = ("pending", "running")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _file_paths() -> list:
    from sqlalchemy import select

    from app.db import session_scope
    from app.db.models import Document

    # Every row, soft-deleted included: an object a deleted document still points to is a
    # deletion question, not an upload orphan.
    with session_scope() as session:
        return list(session.execute(select(Document.file_path)).scalars())


def _db_blockers(labels) -> tuple:
    """(document ids that have a row, document ids a pending/running job mentions)."""
    from sqlalchemy import Text, cast, or_, select

    from app.db import session_scope
    from app.db.models import Document, Job

    labels = list(labels)
    if not labels:
        return set(), set()
    with session_scope() as session:
        rows = {str(i) for i in session.execute(
            select(Document.id).where(Document.id.in_(labels))).scalars()}
        busy = set()
        for label in labels:
            hit = session.execute(select(Job.id).where(
                Job.status.in_(ACTIVE_JOB_STATUSES),
                or_(cast(Job.input_json, Text).contains(label), Job.result_id == label),
            ).limit(1)).first()
            if hit:
                busy.add(label)
    return rows, busy


def _is_uuid(label: str) -> bool:
    try:
        return str(uuid.UUID(label)) == label
    except (ValueError, TypeError, AttributeError):
        return False


def _age_ok(created_at, now: datetime) -> bool:
    if not created_at:
        return False
    try:
        t = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    except ValueError:
        return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return now - t >= GRACE


def plan_deletions(labels, objects, file_paths, rows, busy, now) -> list:
    """[(label, key or None, "ok" | "refused: <reason>")] for each requested label. Pure."""
    from app.domains.documents import storage

    created = {o["key"]: o.get("created_at") for o in objects}
    orphans = storage.orphan_keys(list(created), file_paths)
    out = []
    for label in labels:
        if not _is_uuid(label):
            out.append((label, None, "refused: only document_id labels are deleted"))
            continue
        keys = [k for k in orphans if storage.document_id_of(k) == label]
        if len(keys) != 1:
            why = "no unreferenced object" if not keys else "several objects"
            out.append((label, None, f"refused: {why} with this label"))
        elif label in rows:
            out.append((label, None, "refused: a documents row has this id"))
        elif label in busy:
            out.append((label, None, "refused: a pending/running job refers to it"))
        elif not _age_ok(created[keys[0]], now):
            out.append((label, None, "refused: younger than 24 h or age unknown"))
        else:
            out.append((label, keys[0], "ok"))
    return out


def _detect() -> int:
    from app.domains.documents import storage

    keys = storage.list_keys()
    paths = _file_paths()
    orphans = storage.orphan_keys(keys, paths)
    print(f"objects={len(keys)} document_rows={len(paths)} orphans={len(orphans)}")
    # Document ids only: keys also hold the user id and the file name (Codex P2 on #239).
    # A key that is not `{user}/{uuid}/{file}` prints as sha256:<12 hex> (storage.document_id_of).
    for key in orphans:
        print(f"ORPHAN document_id={storage.document_id_of(key)}")
    return 0


def _delete(labels, yes: bool) -> int:
    from app.domains.documents import storage

    uuids = [lab for lab in labels if _is_uuid(lab)]
    rows, busy = _db_blockers(uuids)
    plan = plan_deletions(labels, storage.list_objects(), _file_paths(), rows, busy, _now())
    ok = True
    deleted = []
    for label, key, verdict in plan:
        if verdict != "ok":
            print(f"REFUSED document_id={label}: {verdict.removeprefix('refused: ')}")
            ok = False
        elif not yes:
            print(f"WOULD DELETE document_id={label}")
        elif storage.delete(key):
            deleted.append((label, key))
        else:
            print(f"DELETE FAILED document_id={label}")
            ok = False
    if deleted:
        remaining = set(storage.list_keys())
        for label, key in deleted:
            if key in remaining:
                print(f"STILL PRESENT document_id={label}")
                ok = False
            else:
                print(f"DELETED document_id={label}")
    print(f"requested={len(labels)} deleted={len(deleted)} dry_run={not yes}")
    return 0 if ok else 1


def main(argv=None) -> int:
    from app.domains.documents import storage

    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--delete", nargs="+", metavar="DOCUMENT_ID",
                   help="owner-approved document_id labels to delete (dry run without --yes)")
    p.add_argument("--yes", action="store_true", help="really delete")
    a = p.parse_args(argv)
    if a.yes and not a.delete:
        p.error("--yes needs --delete")
    if not storage.is_configured():
        print("Storage chưa cấu hình (SUPABASE_URL / SUPABASE_SECRET_KEY): không có gì để đối soát.")
        return 0 if not a.delete else 1
    return _delete(a.delete, a.yes) if a.delete else _detect()


if __name__ == "__main__":
    raise SystemExit(main())
