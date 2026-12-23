"""Read-only reconciliation report after scripts/restore.sh (M1, run by restore.sh while traffic is held).

    python -m scripts.restore_reconcile [--index-dir /app/index]

The EC2 data (the FAISS index, its index.json and chunk text) comes back from an archive taken at
one moment; PostgreSQL keeps running and knows every document accepted since. This compares the
two and gives EVERY document one disposition, so none is left unaccounted:

  index_metadata_present
                   PostgreSQL has chunk rows and every one of their ids is a key of the restored
                   index.json. This is metadata membership only: it does not show that the FAISS
                   vectors, the chunk text, the document or its revision agree; a bound read does.
  retry_required   PostgreSQL has chunk rows the restored index lacks (accepted after the archive's
                   cutoff, or partly indexed): the owner has it uploaded again, or rebuilds
  no_chunks        PostgreSQL has no chunk rows for it (failed, archived or still pending); its
                   status is reported as it is

plus the index entries that no PostgreSQL chunk names (orphans), and id_reuse_rows: PostgreSQL
chunk rows whose embedding id is absent from the restored index and at or above the index's next
id. The index numbers new chunks from its own maximum, so the next uploads would reuse those ids
and two rows would carry one id (seen on scratch run 51393013024: a re-uploaded document's hit
was credited to the old one); duplicate_id_rows counts ids two PostgreSQL rows already carry.
The owner reopens only on a report with clean = true. It reads PostgreSQL with SELECT
only and opens index.json read-only; it changes nothing, and it decides nothing: the owner reads
the report before traffic is reopened.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--index-dir", default="/app/index")
    args = p.parse_args()

    meta_path = Path(args.index_dir) / "index.json"
    if not meta_path.is_file():
        print(json.dumps({"error": f"no index.json under {args.index_dir}"}))
        return 2
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    index_ids = {str(k) for k in meta if k != "__meta__"}

    from sqlalchemy import text
    from app.db import get_engine

    with get_engine().connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        docs = conn.execute(text(
            "SELECT d.id::text, d.status, count(c.id) AS chunks, "
            "array_remove(array_agg(c.embedding_id), NULL) AS emb "
            "FROM documents d LEFT JOIN document_chunks c ON c.document_id = d.id "
            "GROUP BY d.id, d.status ORDER BY d.id")).all()
        all_ids = [str(r[0]) for r in conn.execute(text(
            "SELECT embedding_id FROM document_chunks WHERE embedding_id IS NOT NULL")).all()]
    named = set(all_ids)
    held = {}
    for e in all_ids:
        held[e] = held.get(e, 0) + 1

    numeric = [int(k) for k in index_ids if k.lstrip("-").isdigit()]
    next_id = max(numeric) + 1 if numeric else 0
    rows, counts = [], {"index_metadata_present": 0, "retry_required": 0, "no_chunks": 0}
    for doc_id, status, chunks, emb in docs:
        emb = [str(e) for e in (emb or [])]
        missing = [e for e in emb if e not in index_ids]
        reuse = [e for e in missing if e.lstrip("-").isdigit() and int(e) >= next_id]
        dup = [e for e in emb if held.get(e, 0) > 1]
        if chunks == 0:
            disp = "no_chunks"
        elif len(emb) == chunks and not missing:
            disp = "index_metadata_present"
        else:
            disp = "retry_required"
        counts[disp] += 1
        rows.append({"document_id": doc_id, "status": status, "chunks": int(chunks),
                     "in_index": len(emb) - len(missing), "id_reuse_rows": len(reuse), "duplicate_id_rows": len(dup),
                     "embedding_ids": sorted(emb), "disposition": disp})
    report = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "read_only": True, "index_entries": len(index_ids),
              "orphan_index_entries": len(index_ids - named), "next_index_id": next_id,
              "id_reuse_rows": sum(r["id_reuse_rows"] for r in rows),
              "duplicate_id_rows": sum(r["duplicate_id_rows"] for r in rows),
              # A report the owner may reopen on: nothing to retry, no id a new upload would
              # reuse, no id two rows carry (Dot Business 8002185723).
              "clean": counts["retry_required"] == 0 and all(r["id_reuse_rows"] == 0 and r["duplicate_id_rows"] == 0 for r in rows),
              "counts": counts, "documents": rows}
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
