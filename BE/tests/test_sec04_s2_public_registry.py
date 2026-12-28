"""S2 projection only; no HTTP/anonymous route or provider calls."""
from contextlib import contextmanager

import pytest

from app.domains.documents.public_registry import (
    DENIED, SQL, PublicDocument, PublicSnapshot, project_rows, read_public_registry,
)

ID = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"


def row(id=ID, vis="public", rev=1, gen=1, stem="report"):
    return dict(singleton=1, generation=gen, document_id=id, visibility=vis,
                visibility_revision=rev, status="completed", title="report.txt", source_stem=stem)


def empty_row():
    return dict(singleton=1, generation=0, document_id=None, visibility=None,
                visibility_revision=None, status=None, title=None, source_stem=None)


def test_registry_identity_and_generation():
    assert project_rows([row()]) == PublicSnapshot(1, (PublicDocument(ID, 1, "report"),))
    assert project_rows([row(vis="private", rev=None, gen=0)]) == PublicSnapshot(0)
    assert project_rows([empty_row()]) == PublicSnapshot(0)
    assert project_rows([]) == DENIED
    assert PublicSnapshot(0) != DENIED
    assert project_rows([row(), row(id=OTHER, vis="private", rev=None, stem="other")]) == PublicSnapshot(
        1, (PublicDocument(ID, 1, "report"),)
    )


@pytest.mark.parametrize("rows", [
    [row(gen=None)], [row(gen=-1)], [row(gen=True)], [dict(row(), singleton=True)],
    [dict(row(), singleton=2)], [row(), row()], [row(id="not-a-uuid")],
    [row(rev=None)], [row(rev=-1)], [row(rev=True)], [row(gen=0)],
    [row(vis="unknown")], [dict(row(), status="deleted")],
    [row(), row(id=OTHER, stem="REPORT")],
    [row(), row(id=OTHER, vis="private", rev=None, stem="REPORT")],
    [row(), row(id=OTHER, gen=2, stem="other")],
    [dict(empty_row(), title="not empty")], [empty_row(), row()],
    [dict(row(), status=None)], [dict(row(), source_stem=object())],
])
def test_malformed_or_ambiguous_projection_denies(rows):
    assert project_rows(rows) == DENIED


def test_db_error_fails_closed(monkeypatch):
    import app.db

    @contextmanager
    def unavailable():
        raise RuntimeError("synthetic unavailable")
        yield

    monkeypatch.setattr(app.db, "session_scope", unavailable)
    assert read_public_registry() == DENIED


def test_registry_reads_generation_and_membership_in_one_statement(monkeypatch):
    import app.db

    class Result:
        def mappings(self):
            return [row()]

    class Session:
        calls = []

        def execute(self, statement):
            self.calls.append(str(statement))
            return Result()

    session = Session()

    @contextmanager
    def scoped():
        yield session

    monkeypatch.setattr(app.db, "session_scope", scoped)
    assert read_public_registry() == PublicSnapshot(1, (PublicDocument(ID, 1, "report"),))
    assert session.calls == [SQL]
