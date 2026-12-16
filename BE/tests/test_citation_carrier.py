import json
from dataclasses import replace

import pytest

from shared.interfaces.citation_carrier import (
    GenerationBinding, SourceLocator, project_citation_carrier,
)


def binding(letter):
    locator = SourceLocator("invented-doc", letter, "v1", f"unit-{letter}")
    return GenerationBinding("invented", letter, "invented-doc", "v1", locator)


A, B = binding("A"), binding("B")


@pytest.mark.parametrize(("snapshot", "versions", "accepted"), [
    ((A, B), {"invented-doc": "v1"}, True),
    ((A, B), {"invented-doc": "v2"}, False),
    ((A, B), {}, False),
    (None, {"invented-doc": "v1"}, False),
    ((A, B), None, False),
    ((B,), {"invented-doc": "v1"}, False),
    ((A, B, B), {"invented-doc": "v1"}, False),
    ((A, B, replace(B, stem="alias")), {"invented-doc": "v1"}, False),
    ((A, replace(B, locator=A.locator)), {"invented-doc": "v1"}, False),
    ((A, replace(B, locator=replace(B.locator, document_version="old"))),
     {"invented-doc": "v1"}, False),
    ((A, replace(B, locator=replace(B.locator, source_unit_id=" "))),
     {"invented-doc": "v1"}, False),
])
def test_projects_only_complete_checked_order(snapshot, versions, accepted):
    checked = {
        "answer": "Invented  plaintext Ω.",
        "evidence_status": "VERIFIED_PROVENANCE",
        "answer_render_mode": "checked_plaintext_v2",
        "answer_citations": [{"stem": "invented", "chunk_id": key} for key in ("B", "A")],
    }
    original = json.dumps(checked, ensure_ascii=False).encode()
    carrier = project_citation_carrier(checked, snapshot, document_versions=versions)
    assert json.dumps(checked, ensure_ascii=False).encode() == original
    if accepted:
        assert carrier.locators == (B.locator, A.locator)
        assert carrier.semantic_support == "unknown"
    else:
        assert carrier is None
