from pathlib import Path
p=Path('BE/app/domains/documents/repository.py')
s=Path('../rev362',p).read_text().replace('from sqlalchemy import select\n','from sqlalchemy import select, text as sql_text\n')
s=s.replace('def replace_chunks(document_id: str, chunks: List[Dict[str, Any]]) -> int:', '''def replace_chunks(document_id: str, chunks: List[Dict[str, Any]], *,
                   expected_lineage: str, expected_revision: int) -> int:''')
s=s.replace('    n = 0\n    with session_scope() as s:\n        s.execute(sa_delete(DocumentChunk)', '''    # Offline slice only. Trusted attempt inputs are mandatory.
    if (type(expected_lineage) is not str or not expected_lineage.strip()
            or type(expected_revision) is not int
            or not 0 <= expected_revision < 2**63 - 1):
        raise ValueError("unknown source token")
    n = 0
    with session_scope() as s:
        # One shared physical corpus. Acquire its row before changing source.
        changed = s.execute(sql_text("""
            UPDATE source_head SET revision = revision + 1,
                phase = 'BLOCKED', active_generation = NULL
            WHERE singleton = 1 AND lineage = :lineage AND revision = :revision
              AND phase IN ('READY', 'PENDING', 'EMPTY', 'BLOCKED')
            RETURNING revision
        """), {"lineage": expected_lineage, "revision": expected_revision}).scalar_one_or_none()
        if changed != expected_revision + 1:
            raise ValueError("unavailable or stale source")
        live = s.execute(select(Document.id).where(
            Document.id == str(document_id), Document.status != "deleted"
        ).with_for_update()).scalar_one_or_none()
        if live is None:
            raise ValueError("missing or deleted document")
        s.execute(sa_delete(DocumentChunk)''')
p.write_text(s)
