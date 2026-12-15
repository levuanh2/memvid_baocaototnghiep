"""Offline first-cutover contract. All journals, archives and receipts are invented.

Cutoffs are store-local journal positions. This contract has no shared-cutoff mode.
"""
from hashlib import sha256

import pytest


# Independent fixture inputs: expected capture positions and the source-side journals.
CUTOFF = {"local": 2, "postgres": 1, "objects": 3}
JOURNAL = {
    "local": [(1, "doc-A"), (2, "index-A"), (3, "doc-B")],
    "postgres": [(1, "row-A"), (2, "row-B")],
    "objects": [(3, "object-A"), (4, "object-B")],
}


def snapshot(store, cutoff, journal):
    entries = [value for position, value in journal[store] if position <= cutoff]
    return "\n".join([store, *entries]).encode()


@pytest.fixture
def observations():
    # Literal archive bytes supplied independently of the expected journal replay.
    archives = {"local": b"local\ndoc-A\nindex-A", "postgres": b"postgres\nrow-A",
                "objects": b"objects\nobject-A"}
    receipts = {
        store: {"store": store, "cutoff": CUTOFF[store], "sha256": sha256(data).hexdigest()}
        for store, data in archives.items()
    }
    return archives, receipts


def evidence_complete(archives, receipts, journal):
    if set(receipts) != set(CUTOFF) or set(journal) != set(CUTOFF):
        return False
    if not set(archives) <= set(CUTOFF):
        return False
    for store, cutoff in CUTOFF.items():
        receipt = receipts[store]
        expected = snapshot(store, cutoff, journal)
        if store in archives:
            digest = sha256(archives[store]).hexdigest()
            if digest != sha256(expected).hexdigest():
                return False
            fields = {"store": store, "cutoff": cutoff, "sha256": digest}
        else:
            # Check the exclusion against the separate source inventory at this cutoff.
            if any(position <= cutoff for position, _ in journal[store]):
                return False
            fields = {"store": store, "cutoff": cutoff, "excluded": "empty at cutoff"}
        if receipt != fields or type(receipt["cutoff"]) is not int:
            return False
    return True


def test_each_store_has_a_bound_capture(observations):
    assert evidence_complete(*observations, JOURNAL)


@pytest.mark.parametrize("store", CUTOFF)
@pytest.mark.parametrize("fault", ["missing", "wrong_store", "wrong_digest", "wrong_cutoff",
                                   "missing_bytes", "post_cutoff_bytes", "shared_cutoff"])
def test_incomplete_or_unbound_evidence_stops(observations, store, fault):
    archives, receipts = observations
    receipt = receipts[store]
    if fault == "missing":
        del receipts[store]
    elif fault == "wrong_store":
        receipt["store"] = next(other for other in CUTOFF if other != store)
    elif fault == "wrong_digest":
        receipt["sha256"] = "0" * 64
    elif fault == "wrong_cutoff":
        receipt["cutoff"] += 1
    elif fault == "missing_bytes":
        del archives[store]
    elif fault == "post_cutoff_bytes":
        archives[store] = snapshot(store, CUTOFF[store] + 1, JOURNAL)
        receipt["sha256"] = sha256(archives[store]).hexdigest()
    else:
        receipt["shared_cutoff"] = True
    assert not evidence_complete(archives, receipts, JOURNAL)


@pytest.mark.parametrize("store", CUTOFF)
def test_explicit_exclusion_needs_independent_empty_inventory(observations, store):
    archives, receipts = observations
    del archives[store]
    receipts[store] = {"store": store, "cutoff": CUTOFF[store], "excluded": "empty at cutoff"}
    assert not evidence_complete(archives, receipts, JOURNAL)
    journal = {**JOURNAL, store: [(CUTOFF[store] + 1, "first entry after capture")]}
    assert not evidence_complete(archives, receipts, {k: v for k, v in journal.items() if k != store})
    assert evidence_complete(archives, receipts, journal)
