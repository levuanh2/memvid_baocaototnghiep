"""Offline contract for the recorded M1 common-cutoff restore run.

Pure and offline: the recorded run (``docs/release/m1/evidence/common-cutoff-restore.json``,
written by ``tests/test_m1_common_cutoff_restore.py`` with ``M1_COMMON_CUTOFF_REPORT`` set)
is re-decided from its raw observations by the same gate. Every recorded verdict must match,
every control must be refused for exactly its own reason, and each single change to the
admitted re-entry's observations must refuse it. The record is bound to the harness files by
SHA-256, so a change to the harness needs a new recorded run.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests import _m1_common_cutoff as cc

BE_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = BE_ROOT.parent / "docs" / "release" / "m1" / "evidence" / "common-cutoff-restore.json"
ROUND = {"common_cutoff_admitted": "round1", "neg_missing_receipt": "round1",
         "neg_stale_archive": "round1", "neg_write_during_capture": "round2",
         "neg_archive_changed": "round1", "neg_write_after_restore": "round1"}


@pytest.fixture(scope="module")
def report():
    return json.loads(EVIDENCE.read_text(encoding="utf-8"))


def _decide(report, name, obs):
    cutoff = report["cutoffs"][ROUND[name]]
    m = report["markers"]
    return cc.decide(cutoff, obs["receipts"], obs["archive_sha256_now"], obs["restored"],
                     obs["read"], m["a"], m["b"])


HARNESS_FILES = ("tests/_m1_common_cutoff.py", "tests/test_m1_common_cutoff_restore.py")


def harness_binding_failures(binding) -> list:
    """Both canonical harness files, no others, each with its current full SHA-256."""
    if not isinstance(binding, dict):
        return ["binding_missing"]
    fails = [f"binding_missing:{rel}" for rel in HARNESS_FILES if rel not in binding]
    fails += [f"binding_extra:{rel}" for rel in sorted(set(binding) - set(HARNESS_FILES))]
    for rel in HARNESS_FILES:
        digest = binding.get(rel)
        if rel in binding and (not cc.is_sha256(digest) or cc.sha256_file(BE_ROOT / rel) != digest):
            fails.append(f"binding_stale:{rel}")
    return fails


def test_record_is_bound_to_the_current_harness(report):
    assert harness_binding_failures(report["harness_sha256"]) == []
    assert set(report["harness_sha256"]) == set(HARNESS_FILES)
    for rel, digest in report["harness_sha256"].items():
        assert cc.sha256_file(BE_ROOT / rel) == digest, f"{rel} changed: record a new run"
    assert report["synthetic"] is True
    assert "not Supabase" in report["object_store"]
    assert "not hosted" in report["postgres"]


def test_every_recorded_verdict_is_recomputed_and_expected(report):
    assert set(report["scenarios"]) == set(cc.EXPECTED) == set(ROUND)
    for name, obs in report["scenarios"].items():
        assert obs["cutoff"] == report["cutoffs"][ROUND[name]]["cutoff_id"], name
        got = _decide(report, name, obs)
        assert got == obs["verdict"], name
        assert got["failures"] == cc.EXPECTED[name], name
        assert got["admitted"] is (not cc.EXPECTED[name]), name
        if got["phase"] == "receipts":
            assert obs["target"] is None and obs["restored"] is None and obs["read"] is None, name


def test_one_cutoff_three_distinct_rounds(report):
    ids = [report["cutoffs"][r]["cutoff_id"] for r in ("round0", "round1", "round2")]
    assert len(set(ids)) == 3
    fps = [report["cutoffs"][r]["fingerprints"] for r in ("round0", "round1", "round2")]
    for store in cc.REQUIRED_STORES:  # each round saw a different state of every store
        assert len({fp[store] for fp in fps}) == 3, store


def test_admitted_reentry_restores_every_store_to_the_cutoff(report):
    ok = report["scenarios"]["common_cutoff_admitted"]
    cutoff = report["cutoffs"]["round1"]
    assert set(ok["receipts"]) == set(cc.REQUIRED_STORES)
    for store, r in ok["receipts"].items():
        assert r["cutoff_id"] == cutoff["cutoff_id"]
        assert r["fingerprint_after_capture"] == cutoff["fingerprints"][store]
    assert ok["restored"] == cutoff["fingerprints"]
    m = report["markers"]
    assert ok["read"]["documents"] == {"status": 200, "ids": [m["a"]]}
    assert ok["read"]["documents_anonymous"] == 401
    assert ok["read"][f"job_{m['a']}"] == 200 and ok["read"][f"job_{m['b']}"] == 404


def test_ledger_holds_only_the_admitted_reentry(report):
    ok = report["scenarios"]["common_cutoff_admitted"]
    assert report["ledger"] == [{
        "scenario": "common_cutoff_admitted", "cutoff_id": ok["cutoff"],
        "db": ok["target"]["db"], "oid": ok["target"]["oid"],
        "archives": {s: r["archive_sha256"] for s, r in ok["receipts"].items()},
    }]


def test_targets_are_fresh_and_never_the_source(report):
    targets = report["targets"]
    assert len(targets) == len(set(targets)) == 2
    assert "m1cut_source_test" not in targets
    m = report["markers"]
    assert report["source_documents_at_end"] == sorted([m["a"], m["b"], m["w"]])


def test_receipt_failures_stop_before_any_restore(report):
    for name, obs in report["scenarios"].items():
        if obs["verdict"]["phase"] == "receipts":
            assert obs["verdict"]["restore_allowed"] is False, name


def _mutations():
    out = []
    for store in cc.REQUIRED_STORES:
        out += [
            (f"drop_receipt:{store}", lambda o, m, s=store: o["receipts"].pop(s)),
            (f"cutoff_id:{store}", lambda o, m, s=store: o["receipts"][s].update(cutoff_id="other")),
            (f"store_label:{store}", lambda o, m, s=store: o["receipts"][s].update(store="elsewhere")),
            (f"moved:{store}", lambda o, m, s=store: o["receipts"][s].update(
                fingerprint_after_capture="0" * 64)),
            (f"archive_now:{store}", lambda o, m, s=store: o["archive_sha256_now"].update({s: "0" * 64})),
            (f"restored:{store}", lambda o, m, s=store: o["restored"].update({s: "0" * 64})),
            (f"not_restored:{store}", lambda o, m, s=store: o["restored"].pop(s)),
        ]
    out += [
        ("no_restore", lambda o, m: o.update(restored=None)),
        ("no_read", lambda o, m: o.update(read=None)),
        ("documents_500", lambda o, m: o["read"]["documents"].update(status=500)),
        ("documents_missing_a", lambda o, m: o["read"]["documents"].update(ids=[])),
        ("documents_show_b", lambda o, m: o["read"]["documents"]["ids"].append(m["b"])),
        ("anonymous_answered", lambda o, m: o["read"].update(documents_anonymous=200)),
    ]
    return out


@pytest.mark.parametrize("label,mutate", _mutations(), ids=[m[0] for m in _mutations()])
def test_any_single_change_to_the_admitted_reentry_refuses_it(report, label, mutate):
    obs = copy.deepcopy(report["scenarios"]["common_cutoff_admitted"])
    m = report["markers"]
    mutate(obs, m)
    got = _decide(report, "common_cutoff_admitted", obs)
    assert got["admitted"] is False, label
    assert got["failures"], label


@pytest.mark.parametrize("key,value", [("job_a", 404), ("job_b", 200), ("conv_a", 0), ("conv_b", 1)])
def test_job_and_conversation_reads_must_show_a_and_not_b(report, key, value):
    obs = copy.deepcopy(report["scenarios"]["common_cutoff_admitted"])
    m = report["markers"]
    marker = m["a"] if key.endswith("_a") else m["b"]
    if key.startswith("job"):
        obs["read"][f"job_{marker}"] = value
    else:
        obs["read"][f"conv_{marker}"]["n"] = value
    got = _decide(report, "common_cutoff_admitted", obs)
    assert got["admitted"] is False and len(got["failures"]) == 1, got


# --- identities are validated on both sides before comparison (Personal Dot 6367338569) ---

_ABSENT = object()
NON_IDENTITIES = [("absent", _ABSENT), ("null", None), ("blank", ""), ("spaces", " " * 64),
                  ("short", "a" * 63), ("long", "a" * 65), ("non_hex", "g" * 64),
                  ("upper", "A" * 64), ("prefixed", "sha256:" + "a" * 57), ("number", 0)]


def _set(d, key, value):
    if value is _ABSENT:
        d.pop(key, None)
    else:
        d[key] = value


def test_recorded_archive_and_fingerprint_identities_are_real_sha256(report):
    ok = report["scenarios"]["common_cutoff_admitted"]
    for store in cc.REQUIRED_STORES:
        assert cc.is_sha256(ok["receipts"][store]["archive_sha256"]), store
        assert cc.is_sha256(ok["archive_sha256_now"][store]), store
        assert cc.is_sha256(ok["receipts"][store]["fingerprint_after_capture"]), store
        assert cc.is_sha256(report["cutoffs"]["round1"]["fingerprints"][store]), store


@pytest.mark.parametrize("store", cc.REQUIRED_STORES)
@pytest.mark.parametrize("label,value", NON_IDENTITIES, ids=[n[0] for n in NON_IDENTITIES])
def test_matching_non_identities_on_both_archive_sides_refuse_before_restore(report, store,
                                                                            label, value):
    obs = copy.deepcopy(report["scenarios"]["common_cutoff_admitted"])
    _set(obs["receipts"][store], "archive_sha256", value)
    _set(obs["archive_sha256_now"], store, value)
    got = _decide(report, "common_cutoff_admitted", obs)
    assert got == {"admitted": False, "phase": "receipts", "restore_allowed": False,
                   "failures": [f"archive_identity_invalid:{store}"]}, (label, got)


@pytest.mark.parametrize("store", cc.REQUIRED_STORES)
@pytest.mark.parametrize("label,value", NON_IDENTITIES, ids=[n[0] for n in NON_IDENTITIES])
def test_a_non_identity_observation_against_a_real_receipt_refuses(report, store, label, value):
    obs = copy.deepcopy(report["scenarios"]["common_cutoff_admitted"])
    _set(obs["archive_sha256_now"], store, value)
    got = _decide(report, "common_cutoff_admitted", obs)
    assert got["admitted"] is False and got["restore_allowed"] is False, label
    assert got["failures"] == [f"archive_observation_invalid:{store}"], (label, got)


@pytest.mark.parametrize("store", cc.REQUIRED_STORES)
@pytest.mark.parametrize("label,value", NON_IDENTITIES, ids=[n[0] for n in NON_IDENTITIES])
def test_matching_non_identity_fingerprints_refuse_before_restore(report, store, label, value):
    obs = copy.deepcopy(report["scenarios"]["common_cutoff_admitted"])
    cutoff = copy.deepcopy(report["cutoffs"]["round1"])
    _set(obs["receipts"][store], "fingerprint_after_capture", value)
    _set(cutoff["fingerprints"], store, value)
    m = report["markers"]
    got = cc.decide(cutoff, obs["receipts"], obs["archive_sha256_now"], obs["restored"],
                    obs["read"], m["a"], m["b"])
    assert got["admitted"] is False and got["restore_allowed"] is False, label
    assert got["failures"] == [f"fingerprint_identity_invalid:{store}"], (label, got)


@pytest.mark.parametrize("label,value", [("absent", _ABSENT), ("null", None), ("blank", ""),
                                         ("spaces", "  ")], ids=lambda v: str(v)[:8])
def test_cutoff_without_an_identity_admits_nothing(report, label, value):
    obs = copy.deepcopy(report["scenarios"]["common_cutoff_admitted"])
    cutoff = copy.deepcopy(report["cutoffs"]["round1"])
    _set(cutoff, "cutoff_id", value)
    for store in cc.REQUIRED_STORES:
        _set(obs["receipts"][store], "cutoff_id", value)
    m = report["markers"]
    got = cc.decide(cutoff, obs["receipts"], obs["archive_sha256_now"], obs["restored"],
                    obs["read"], m["a"], m["b"])
    assert got["failures"] == ["cutoff_identity_invalid"] and not got["admitted"], (label, got)


@pytest.mark.parametrize("store", cc.REQUIRED_STORES)
@pytest.mark.parametrize("label,value", NON_IDENTITIES, ids=[n[0] for n in NON_IDENTITIES])
def test_a_restored_target_without_a_real_fingerprint_is_not_at_the_cutoff(report, store,
                                                                         label, value):
    obs = copy.deepcopy(report["scenarios"]["common_cutoff_admitted"])
    _set(obs["restored"], store, value)
    got = _decide(report, "common_cutoff_admitted", obs)
    assert got["failures"] == [f"restored_not_at_cutoff:{store}"] and not got["admitted"], label


def test_real_hash_positive_and_mismatch_controls_are_kept(report):
    ok = report["scenarios"]["common_cutoff_admitted"]
    assert _decide(report, "common_cutoff_admitted", ok)["admitted"] is True
    changed = report["scenarios"]["neg_archive_changed"]
    s = "object_standin"
    assert cc.is_sha256(changed["receipts"][s]["archive_sha256"])
    assert cc.is_sha256(changed["archive_sha256_now"][s])
    assert changed["receipts"][s]["archive_sha256"] != changed["archive_sha256_now"][s]
    assert _decide(report, "neg_archive_changed", changed)["failures"] == [f"archive_changed:{s}"]


@pytest.mark.parametrize("rel", HARNESS_FILES)
def test_a_record_that_omits_a_harness_file_is_not_bound(report, rel):
    binding = dict(report["harness_sha256"])
    binding.pop(rel)
    assert harness_binding_failures(binding) == [f"binding_missing:{rel}"]


@pytest.mark.parametrize("label,binding", [
    ("empty", {}), ("not_a_dict", None),
    ("extra", "extra"), ("stale", "stale"), ("blank", "blank")])
def test_a_harness_binding_must_be_exact(report, label, binding):
    b = dict(report["harness_sha256"])
    if binding == "extra":
        b["tests/other.py"] = "0" * 64
    elif binding == "stale":
        b[HARNESS_FILES[0]] = "0" * 64
    elif binding == "blank":
        b[HARNESS_FILES[1]] = ""
    else:
        b = binding
    assert harness_binding_failures(b), label
