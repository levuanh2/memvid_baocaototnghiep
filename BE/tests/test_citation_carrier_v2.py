import json
from dataclasses import replace
from pathlib import Path

import pytest

from shared.interfaces.citation_carrier import (
    DisplayGenerationBinding, GenerationBinding, SourceLocator, fixture_locator_extension,
)


def make_row(display_id, opaque_id, stem="đề-cương", document_id="fixture-doc", version="rev1"):
    locator = SourceLocator(document_id, opaque_id, version, "invented-unit")
    return DisplayGenerationBinding(stem, opaque_id, document_id, version, locator, display_id)


def checked_for(rows):
    return {
        "answer": "Hai nguồn giả định.",
        "evidence_status": "VERIFIED_PROVENANCE",
        "answer_render_mode": "checked_plaintext_v2",
        "answer_citations": [{"stem": row.stem, "chunk_id": row.display_chunk_id} for row in rows],
    }


def extension(checked, rows, versions):
    original = json.dumps(checked, ensure_ascii=False).encode()
    result = fixture_locator_extension(checked, rows, document_versions=versions)
    assert json.dumps(checked, ensure_ascii=False).encode() == original
    if not result:
        assert json.dumps({**checked, **result}, ensure_ascii=False).encode() == original
    return result


def test_shared_vector():
    vector = json.loads((Path(__file__).parent / "fixtures/citation_locators_v2.json").read_text("utf-8"))
    rows = tuple(make_row(row["displayChunkId"], row["chunkId"], row["stem"],
                          row["documentId"], row["documentVersion"]) for row in vector["manifest"])
    actual = extension(vector["checked"], rows, vector["documentVersions"])
    assert json.loads(json.dumps(actual)) == vector["extension"]


A = make_row("5", "chunk:opaque-a")
B = make_row("9", "chunk:opaque-b")
VERSIONS = {"fixture-doc": "rev1"}


@pytest.mark.parametrize(("rows", "versions"), [
    ((A,), VERSIONS),
    ((A, B), {}),
    ((A, B), {"fixture-doc": "rev2"}),
    ((A, replace(B, display_chunk_id="8")), VERSIONS),
    ((A, replace(B, display_chunk_id="")), VERSIONS),
    ((A, replace(B, display_chunk_id="5")), VERSIONS),
    ((A, replace(A, display_chunk_id="9")), VERSIONS),
    ((A, replace(B, locator=A.locator)), VERSIONS),
    ((A, replace(B, document_id="other")), VERSIONS),
])
def test_unresolved_mapping(rows, versions):
    assert extension(checked_for((A, B)), rows, versions) == {}


@pytest.mark.parametrize(("count", "checked_count", "valid"), [
    (256, 32, True), (257, 32, False), (256, 33, False),
])
def test_counts(count, checked_count, valid):
    rows = tuple(make_row(str(i), f"opaque-{i}") for i in range(count))
    assert bool(extension(checked_for(rows[:checked_count]), rows, VERSIONS)) == valid


@pytest.mark.parametrize(("display", "valid"), [
    ("0", True), ("012345678901", True), ("0123456789012", False),
    ("５", False), ("٥", False), (" 5", False), ("5 ", False), ("", False),
])
def test_display_grammar(display, valid):
    row = make_row(display, "opaque")
    assert bool(extension(checked_for((row,)), (row,), VERSIONS)) == valid


@pytest.mark.parametrize(("identifier", "valid"), [
    ("🪐" * 256, True), ("🪐" * 257, False), (" x", False), ("x\ufeff", False),
])
def test_identifier_code_points(identifier, valid):
    row = make_row("5", identifier)
    assert bool(extension(checked_for((row,)), (row,), VERSIONS)) == valid


def test_numeric_equal_id_legacy_binding():
    row = make_row("5", "5")
    legacy = GenerationBinding(row.stem, "5", row.document_id, row.document_version, row.locator)
    result = extension(checked_for((row,)), (legacy,), VERSIONS)
    assert result["answer_citation_locators"]["locators"][0]["chunkId"] == "5"


_FIXTURES = Path(__file__).parent / "fixtures"
_EDGE_VECTOR = json.loads((_FIXTURES / "citation_locators_v2_edges.json").read_text("utf-8"))


@pytest.mark.parametrize("case", _EDGE_VECTOR["cases"])
def test_shared_identifier_edges(case):
    vector = json.loads((_FIXTURES / _EDGE_VECTOR["baseFixture"]).read_text("utf-8"))
    checked = vector["checked"]
    target = _EDGE_VECTOR["targetDisplayChunkId"]
    rows = tuple(make_row(row["displayChunkId"],
                          case["chunkId"] if row["displayChunkId"] == target else row["chunkId"],
                          row["stem"], row["documentId"], row["documentVersion"])
                 for row in vector["manifest"])
    actual = extension(checked, rows, vector["documentVersions"])
    expected = vector["extension"]
    locators = expected["answer_citation_locators"]["locators"]
    for citation, locator in zip(checked["answer_citations"], locators, strict=True):
        if citation["chunk_id"] == target:
            locator["chunkId"] = case["chunkId"]
    serialized = json.dumps({**checked, **actual}, ensure_ascii=False).encode("utf-8")
    assert json.loads(serialized) == ({**checked, **expected} if case["emit"] else checked)


_ANSWER_VECTOR = json.loads((_FIXTURES / "citation_locators_v2_answers.json").read_text("utf-8"))


@pytest.mark.parametrize("case", _ANSWER_VECTOR["cases"], ids=lambda case: case["name"])
def test_shared_answer_vector(case):
    vector = json.loads((_FIXTURES / _ANSWER_VECTOR["baseFixture"]).read_text("utf-8"))
    checked = {**vector["checked"], "answer": case["answer"]}
    rows = tuple(make_row(row["displayChunkId"], row["chunkId"], row["stem"],
                          row["documentId"], row["documentVersion"]) for row in vector["manifest"])
    expected = vector["extension"]
    assert expected["answer_citation_locators"]["version"] == _ANSWER_VECTOR["version"]
    assert extension(checked, rows, vector["documentVersions"]) == (expected if case["emit"] else {})
