"""Offline acceptance model. No cache, checkpoint, authorization, or delivery code runs here.

The checked result, identities of the successful attempts, sent rows, and current
revisions are invented server inputs. Only fixture_locator_extension is integrated code.
"""
import json
from dataclasses import dataclass, replace
from unittest.mock import Mock

import pytest

from shared.interfaces import citation_carrier as carrier


@dataclass(frozen=True)
class Receipt:
    attempt: str
    scope: str
    sent: tuple[carrier.DisplayGenerationBinding, ...]


def sent_row(display_id, document, chunk, revision, unit):
    locator = carrier.SourceLocator(document, chunk, revision, unit)
    return carrier.DisplayGenerationBinding("đề-cương", chunk, document, revision, locator, display_id)


A = sent_row("5", "doc-A", "opaque-A", "rev7", "unit-A")
B = sent_row("9", "doc-B", "opaque-B", "rev3", "unit-B")
RECEIPT = Receipt("successful-attempt", "scope-A", (A, B))
CURRENT = {"doc-A": "rev7", "doc-B": "rev3"}
FIELD = "answer_citation_locators"
EXPECTED = {"version": "study-citation-locators-fixture-v2", "locators": [
    {"documentId": "doc-B", "chunkId": "opaque-B", "documentVersion": "rev3"},
    {"documentId": "doc-A", "chunkId": "opaque-A", "documentVersion": "rev7"},
]}


@pytest.fixture
def checked():
    return {"status": 200, "payload": {
        "evidence_status": "VERIFIED_PROVENANCE", "answer_render_mode": "checked_plaintext_v2",
        "answer": " Hai nguồn giả định. ", "answer_citations": [
            {"stem": "đề-cương", "chunk_id": "9"}, {"stem": "đề-cương", "chunk_id": "5"},
        ],
    }}


def wire(result):
    return json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def project_after_legacy_check(result, receipt, revisions, *, attempt, scope):
    # The outer policy already permitted the legacy result. On replay discard
    # any stored extension before testing receipt ownership and current revisions.
    legacy = {k: v for k, v in result["payload"].items() if k != FIELD}
    extra = {}
    if receipt is not None and (receipt.attempt, receipt.scope) == (attempt, scope):
        try:
            extra = carrier.fixture_locator_extension(legacy, receipt.sent, document_versions=revisions)
        except Exception:
            pass  # Only the optional projector is inside this exception boundary.
    return {**result, "payload": {**legacy, **extra}}


def publish(checked, receipt=RECEIPT):
    return project_after_legacy_check(checked, receipt, CURRENT, attempt="successful-attempt", scope="scope-A")


def test_publish_and_deliver_in_checked_order(checked):
    original = wire(checked)
    published = publish(checked)
    expected = {**checked, "payload": {**checked["payload"], FIELD: EXPECTED}}
    assert wire(published) == wire(expected)
    delivered = project_after_legacy_check(json.loads(wire(published)), RECEIPT, CURRENT,
                                           attempt="successful-attempt", scope="scope-A")
    assert wire(delivered) == wire(expected)
    assert wire(checked) == original


@pytest.mark.parametrize("origin_attempt", ["cached-answer-attempt", "resumed-answer-attempt"])
@pytest.mark.parametrize("failure", ["missing", "wrong-attempt", "wrong-scope"])
def test_replayed_result_requires_its_own_receipt(checked, origin_attempt, failure):
    original = wire(checked)
    valid = replace(RECEIPT, attempt=origin_attempt)
    stored = project_after_legacy_check(checked, valid, CURRENT, attempt=origin_attempt, scope="scope-A")
    assert stored["payload"][FIELD] == EXPECTED
    receipts = {"missing": None, "wrong-attempt": RECEIPT, "wrong-scope": replace(valid, scope="scope-B")}
    delivered = project_after_legacy_check(json.loads(wire(stored)), receipts[failure], CURRENT,
                                           attempt=origin_attempt, scope="scope-A")
    assert wire(delivered) == original


def test_current_document_can_change_while_scope_index_stays_fresh(checked):
    original = wire(checked)
    stored = {"scope_index_at_publication": "index-8", "result": publish(checked)}
    assert stored["result"]["payload"][FIELD] == EXPECTED
    current_scope_index = "index-8"
    assert stored["scope_index_at_publication"] == current_scope_index  # modeled legacy freshness
    delivered = project_after_legacy_check(json.loads(wire(stored["result"])), RECEIPT,
                                           {"doc-A": "rev8", "doc-B": "rev3"},
                                           attempt="successful-attempt", scope="scope-A")
    assert wire(delivered) == original


@pytest.mark.parametrize("sent", [(B,), (A, B, sent_row("9", "doc-A", "opaque-C", "rev7", "unit-C"))])
def test_missing_or_ambiguous_binding_omits_entire_extension(checked, sent):
    original = wire(checked)
    assert wire(publish(checked, replace(RECEIPT, sent=sent))) == original


@pytest.mark.parametrize("phase", ["publication", "delayed-delivery"])
def test_optional_projection_error_preserves_verified_response(checked, monkeypatch, phase):
    original = wire(checked)
    result = checked if phase == "publication" else json.loads(wire(publish(checked)))
    fault = Mock(side_effect=RuntimeError("invented projection failure"))
    monkeypatch.setattr(carrier, "fixture_locator_extension", fault)
    assert wire(publish(result)) == original
    fault.assert_called_once()
