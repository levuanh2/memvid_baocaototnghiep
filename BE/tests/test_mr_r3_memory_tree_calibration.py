"""Round 3 PR-R3-08 — offline Memory Tree calibration harness.

No model, no network: vectors are synthetic. The harness must
- read only the development split, and refuse anything that could be the test split;
- bind a threshold to one full embedding identity, never to a dimension;
- compute the same similarity as tree.find_memory_candidates (1/(1+squared L2));
- never call a result deployable while labels are AI-drafted.
"""

from __future__ import annotations

import json

import faiss
import numpy as np
import pytest

from evaluation.scripts import memory_tree_calibration as cal

BGE = "local/BAAI/bge-m3/encode"
FPT = "fpt/Vietnamese_Embedding/api_pooled"


def _row(qid, split="development", cat="overview", ans="answerable", docs=("d1",)):
    return {"query_id": qid, "split": split, "benchmark_category": cat,
            "answerability_label": ans, "selected_doc_ids": list(docs), "query": "x"}


def _write(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


# ---- split -----------------------------------------------------------------------------

def test_loader_returns_only_development_rows(tmp_path):
    p = _write(tmp_path / "items.jsonl", [_row("a"), _row("b", split="test"), _row("c")])
    dev, skipped = cal.load_dev_items(p)
    assert [r["query_id"] for r in dev] == ["a", "c"] and skipped == 1


def test_loader_refuses_test_split_request(tmp_path):
    p = _write(tmp_path / "items.jsonl", [_row("a")])
    with pytest.raises(cal.Refused, match="development split only"):
        cal.load_dev_items(p, split="test")


@pytest.mark.parametrize("name", ["test.jsonl", "corpus_test.jsonl", "heldout.jsonl",
                                  "held_out_items.jsonl", "q-test-v2.jsonl"])
def test_loader_refuses_held_out_file_names(tmp_path, name):
    p = _write(tmp_path / name, [_row("a")])
    with pytest.raises(cal.Refused, match="held-out"):
        cal.load_dev_items(p)


def test_loader_accepts_names_that_only_contain_test_letters(tmp_path):
    p = _write(tmp_path / "latest_contest_items.jsonl", [_row("a")])
    assert len(cal.load_dev_items(p)[0]) == 1


def test_loader_refuses_row_without_split(tmp_path):
    r = _row("a")
    del r["split"]
    p = _write(tmp_path / "items.jsonl", [r])
    with pytest.raises(cal.Refused, match="no split"):
        cal.load_dev_items(p)


def test_scores_for_a_test_item_are_refused(tmp_path):
    dev = [_row("a")]
    with pytest.raises(cal.Refused, match="not a development item"):
        cal.join_scores(dev, [{"query_id": "t1", "best_similarity": 0.5, "identity": BGE}], BGE)


def test_cli_refusal_says_why(tmp_path, capsys):
    p = _write(tmp_path / "items.jsonl", [_row("a")])
    assert cal.main(["--items", str(p), "--split", "test"]) == 3
    err = capsys.readouterr().err
    assert "REFUSED" in err and "development split only" in err
    assert "unrecognized arguments" not in err


# ---- identity --------------------------------------------------------------------------

def test_identity_parse_keeps_slashes_in_model_name():
    assert cal.parse_identity(BGE) == ("local", "BAAI/bge-m3", "encode")
    assert cal.parse_identity(FPT) == ("fpt", "Vietnamese_Embedding", "api_pooled")


@pytest.mark.parametrize("label", ["", "fpt", "fpt/1024", "unknown/x/y", "fpt/1024/api_pooled",
                                   "local/d1024/encode", "fpt/dim=1024/x", "a//b"])
def test_identity_refuses_incomplete_unknown_or_dimension(label):
    with pytest.raises(cal.Refused):
        cal.parse_identity(label)


def test_bge_scores_never_calibrate_fpt():
    dev = [_row("a")]
    with pytest.raises(cal.Refused, match="different embedding identity"):
        cal.join_scores(dev, [{"query_id": "a", "best_similarity": 0.9, "identity": BGE}], FPT)


# ---- similarity parity with tree.py ------------------------------------------------------

def test_similarity_matches_faiss_indexflatl2_mapping():
    rng = np.random.default_rng(1)
    nodes = rng.normal(size=(7, 8)).astype("float32")
    q = rng.normal(size=(1, 8)).astype("float32")
    idx = faiss.IndexFlatL2(8)
    idx.add(nodes)
    D, _ = idx.search(q, 1)
    want = 1.0 / (1.0 + float(D[0][0]))       # tree.find_memory_candidates
    assert cal.best_similarity(q[0], nodes) == pytest.approx(want, rel=1e-5)


# ---- selection ---------------------------------------------------------------------------

def test_wilson_all_correct_is_n_over_n_plus_z2():
    assert cal.wilson_lower(25, 25) == pytest.approx(25 / (25 + cal._Z95 ** 2), rel=1e-9)
    assert cal.wilson_lower(72, 72) < 0.95 <= cal.wilson_lower(73, 73)


def test_point_bound_matches_round2_choose_threshold():
    from scripts.calibrate_memory_threshold import choose_threshold as r2
    pairs = [(0.9, True), (0.8, True), (0.7, True), (0.6, True), (0.55, True),
             (0.5, False), (0.4, False), (0.3, True)]
    a = cal.choose_threshold(pairs, 0.95, 5, bound="point")
    b = r2(pairs, 0.95, 5)
    assert a["status"] == b["status"] == "CALIBRATED" and a["threshold"] == b["threshold"] == 0.55


def test_wilson_bound_refuses_small_support():
    pairs = [(0.9 - i * 0.01, True) for i in range(25)] + [(0.1, False)] * 10
    r = cal.choose_threshold(pairs, 0.95, 5, bound="wilson")
    assert r["status"] == "UNCALIBRATED" and r["max_reachable_wilson_lb95"] < 0.95
    big = [(0.9 - i * 0.001, True) for i in range(80)] + [(0.1, False)] * 10
    r = cal.choose_threshold(big, 0.95, 5, bound="wilson")
    assert r["status"] == "CALIBRATED" and r["threshold"] > 0.1


def test_label_rule_excludes_locate_and_ambiguous():
    assert cal.memory_ok_label(_row("a", cat="locate")) is None
    assert cal.memory_ok_label(_row("a", cat="unanswerable", ans="ambiguous")) is None
    assert cal.memory_ok_label(_row("a", cat="main_points")) is True
    assert cal.memory_ok_label(_row("a", cat="out_of_scope_topic_summary", ans="out_of_scope")) is False
    assert cal.memory_ok_label(_row("a", cat="fact")) is False


# ---- end to end on synthetic vectors -------------------------------------------------------

def test_synthetic_report_is_never_deployable(tmp_path, capsys):
    rows = ([_row(f"o{i}", docs=(f"d{i % 3}",)) for i in range(40)]
            + [_row(f"f{i}", cat="fact", docs=(f"d{i % 3}",)) for i in range(40)]
            + [_row(f"t{i}", split="test") for i in range(40)])
    p = _write(tmp_path / "items.jsonl", rows)
    code = cal.main(["--items", str(p), "--synthetic", "--bound", "point"])
    rep = json.loads(capsys.readouterr().out)
    assert code == 0 and rep["status"] == "CALIBRATED"
    assert rep["deployable"] is False and rep["labels_human_validated"] is False
    assert rep["identity"] == cal.SYNTHETIC_IDENTITY and rep["split"] == "development"
    assert rep["n_dev_items"] == 80 and rep["n_non_dev_rows_skipped"] == 40
    assert "MEMORY_TREE_MIN_SIMILARITY" not in json.dumps(rep)


def test_report_deployable_only_with_human_labels_and_real_identity():
    dev = [_row(f"o{i}") for i in range(80)] + [_row(f"f{i}", cat="fact") for i in range(10)]
    scores = ([{"query_id": f"o{i}", "best_similarity": 0.9 - i * 0.001, "identity": BGE}
               for i in range(80)]
              + [{"query_id": f"f{i}", "best_similarity": 0.1, "identity": BGE} for i in range(10)])
    ai = cal.build_report(dev, 0, scores, BGE, "h")
    assert ai["status"] == "CALIBRATED" and ai["deployable"] is False
    human = cal.build_report(dev, 0, scores, BGE, "h", labels_human_validated=True)
    assert human["deployable"] is True and human["identity"] == BGE


def test_report_has_no_question_text():
    dev = [dict(_row(f"o{i}"), query="SECRET QUESTION TEXT") for i in range(6)]
    scores = [{"query_id": f"o{i}", "best_similarity": 0.8, "identity": BGE} for i in range(6)]
    rep = cal.build_report(dev, 0, scores, BGE, "h", bound="point")
    assert "SECRET" not in json.dumps(rep)


def test_lexical_baseline_counts_without_text(monkeypatch):
    monkeypatch.setenv("SKIP_MODEL_LOAD", "1")
    dev = [dict(_row("o1"), query="Tóm tắt tài liệu này"),
           dict(_row("o2", cat="out_of_scope_topic_summary", ans="out_of_scope"),
                query="Tóm tắt chương trình vũ trụ của NASA"),
           dict(_row("o3", cat="fact"), query="Điểm đạt tối thiểu là bao nhiêu?")]
    out = cal.lexical_gate_baseline(dev)
    assert (out["tp"], out["fp"], out["fn"], out["tn"]) == (1, 0, 0, 2)
    assert "NASA" not in json.dumps(out)
