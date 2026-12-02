"""V93-SEC-4: list private storage objects that no document row points to. READ-ONLY.

    python -m scripts.doi_soat_object_storage

A failed upload deletes its object and, when that delete fails, logs
`STORAGE_ORPHAN document_id=<id>`. This script confirms such keys against the database: it lists every
object key in the bucket (skipping the vector index and the storage probe) and prints the ones no
`documents.file_path` refers to (soft-deleted rows included). It deletes nothing; removing a confirmed orphan is a separate,
deliberate operator action.

Reads SUPABASE_URL / SUPABASE_SECRET_KEY / SUPABASE_STORAGE_BUCKET and the app database URL
from the environment. Prints counts and document ids only: never secrets, user ids or file names.
"""

from __future__ import annotations


def main() -> int:
    from sqlalchemy import select

    from app.db import session_scope
    from app.db.models import Document
    from app.domains.documents import storage

    if not storage.is_configured():
        print("Storage chưa cấu hình (SUPABASE_URL / SUPABASE_SECRET_KEY): không có gì để đối soát.")
        return 0
    keys = storage.list_keys()
    # Every row, soft-deleted included: an object a deleted document still points to is a
    # deletion question, not an upload orphan.
    with session_scope() as session:
        paths = list(session.execute(select(Document.file_path)).scalars())
    orphans = storage.orphan_keys(keys, paths)
    print(f"objects={len(keys)} document_rows={len(paths)} orphans={len(orphans)}")
    # Document ids only: keys also hold the user id and the file name (Codex P2 on #239).
    # An operator who must act looks the object up by document id in the storage dashboard.
    # A key that is not `{user}/{uuid}/{file}` prints as sha256:<12 hex> (storage.document_id_of).
    for key in orphans:
        print(f"ORPHAN document_id={storage.document_id_of(key)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
