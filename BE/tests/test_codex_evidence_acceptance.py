"""Reusable acceptance assertion for the future gate; no semantic judge is implemented here."""
import json
from pathlib import Path

import pytest

CASES = json.loads((Path(__file__).parent / "fixtures" / "codex_evidence_acceptance.json").read_text())["cases"]


def assert_no_semantic_overclaim(case, result):
    """Call this with the real gate output once Claude's gate contract is available."""
    assert result["provenance_status"] == case["provenance"]
    assert result["answer_status"] != case["must_not_claim"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_acceptance_assertion_kills_provenance_equals_verified_answer(case):
    # A mutation control of the acceptance assertion, not an end-to-end gate test.
    honest = {"provenance_status": case["provenance"], "answer_status": "UNVERIFIED"}
    assert_no_semantic_overclaim(case, honest)
    with pytest.raises(AssertionError):
        assert_no_semantic_overclaim(case, {**honest, "answer_status": "VERIFIED_ANSWER"})


from tests._codex_offline import codex_offline_network  # noqa: F401, E402
