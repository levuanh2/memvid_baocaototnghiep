"""Round 3 PR-R3-08 — offline Memory Tree calibration harness.

No model, no network: vectors are synthetic. The harness must
- read only the development split, and refuse anything that could be the test split;
- bind a threshold to one full embedding identity, never to a dimension;
- compute the same similarity as tree.find_memory_candidates (1/(1+squared L2));
- never call a result deployable while labels are AI-drafted.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import faiss
import numpy as np
import pytest

from evaluation.scripts import memory_tree_calibration as cal

BGE = "local/BAAI/bge-m3/encode"
FPT = "fpt/Vietnamese_Embedding/api_pooled"


@pytest.fixture
def work(tmp_path_factory):
    """A scratch dir with no held-out-like component anywhere in its resolved path.

    pytest's own `tmp_path` is named after the test (`test_<name>0`), which the path guard
    refuses by design; so use a neutral name, and fall back to the system temp dir if even
    the pytest base temp has such a component.
    """
    d = tmp_path_factory.mktemp("cal")
    cleanup = None
    if any(cal._HELD_OUT_NAME.search(x.lower()) for x in d.resolve().parts):
        d = cleanup = Path(tempfile.mkdtemp(prefix="mtcal-"))
    assert not any(cal._HELD_OUT_NAME.search(x.lower()) for x in d.resolve().parts)
    yield d
    if cleanup is not None:
        shutil.rmtree(cleanup, ignore_errors=True)


def _row(qid, split="development", cat="overview", ans="answerable", docs=("d1",)):
    return {"query_id": qid, "split": split, "benchmark_category": cat,
            "answerability_label": ans, "selected_doc_ids": list(docs), "query": "x"}


def _write(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


# ---- split -----------------------------------------------------------------------------

def test_loader_returns_only_development_rows(work):
    p = _write(work / "items.jsonl", [_row("a"), _row("b", split="test"), _row("c")])
    dev, skipped = cal.load_dev_items(p)
    assert [r["query_id"] for r in dev] == ["a", "c"] and skipped == 1


def test_loader_refuses_test_split_request(work):
    p = _write(work / "items.jsonl", [_row("a")])
    with pytest.raises(cal.Refused, match="development split only"):
        cal.load_dev_items(p, split="test")


@pytest.mark.parametrize("name", ["test.jsonl", "corpus_test.jsonl", "heldout.jsonl",
                                  "held_out_items.jsonl", "q-test-v2.jsonl"])
def test_loader_refuses_held_out_file_names(work, name):
    p = _write(work / name, [_row("a")])
    with pytest.raises(cal.Refused, match="held-out"):
        cal.load_dev_items(p)


@pytest.mark.parametrize("name", ["held-out.jsonl", "tests.jsonl", "testing.jsonl",
                                  "hold-out_v1.jsonl", "eval_TEST.jsonl", "holdout.jsonl"])
def test_loader_refuses_wider_held_out_names(work, name):
    p = _write(work / name, [_row("a")])
    with pytest.raises(cal.Refused, match="held-out"):
        cal.load_dev_items(p)


@pytest.mark.parametrize("dirname", ["test", "tests", "held-out", "heldout", "testing"])
def test_loader_refuses_file_inside_held_out_directory(work, dirname):
    (work / dirname).mkdir()
    p = _write(work / dirname / "items.jsonl", [_row("a")])
    with pytest.raises(cal.Refused, match="held-out"):
        cal.load_dev_items(p)


def test_loader_refuses_symlink_to_held_out_file(work):
    target = _write(work / "test.jsonl", [_row("a")])
    link = work / "items.jsonl"
    link.symlink_to(target)
    with pytest.raises(cal.Refused, match="held-out"):
        cal.load_dev_items(link)


def test_loader_refuses_file_under_symlinked_held_out_directory(work):
    (work / "heldout").mkdir()
    _write(work / "heldout" / "items.jsonl", [_row("a")])
    (work / "data").symlink_to(work / "heldout", target_is_directory=True)
    with pytest.raises(cal.Refused, match="held-out"):
        cal.load_dev_items(work / "data" / "items.jsonl")


def test_scores_path_guard_resolves_symlinks(work):
    items = _write(work / "items.jsonl", [_row("a")])
    target = work / "scores_test.jsonl"
    target.write_text(json.dumps({"query_id": "a", "best_similarity": 0.5, "identity": BGE}) + "\n")
    (work / "scores.jsonl").symlink_to(target)
    assert cal.main(["--items", str(items), "--scores", str(work / "scores.jsonl"),
                     "--identity", BGE]) == 3


def test_loader_accepts_names_that_only_contain_test_letters(work):
    p = _write(work / "latest_contest_items.jsonl", [_row("a")])
    assert len(cal.load_dev_items(p)[0]) == 1


def test_loader_refuses_row_without_split(work):
    r = _row("a")
    del r["split"]
    p = _write(work / "items.jsonl", [r])
    with pytest.raises(cal.Refused, match="no split"):
        cal.load_dev_items(p)


def test_scores_for_a_test_item_are_refused(work):
    dev = [_row("a")]
    with pytest.raises(cal.Refused, match="not a development item"):
        cal.join_scores(dev, [{"query_id": "t1", "best_similarity": 0.5, "identity": BGE}], BGE)


def test_cli_refusal_says_why(work, capsys):
    p = _write(work / "items.jsonl", [_row("a")])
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


@pytest.mark.parametrize("label", ["local/d_1024/encode", "local/1024d/encode",
                                   "local/dim-1024/encode", "local/dim1024/encode",
                                   "local/1024-dim/encode", "local/dimension=1024/encode",
                                   "local/DIM_1024/encode", "local/1024_dims/encode",
                                   "local/BAAI/1024/encode", "local/BAAI/unknown/encode",
                                   "1024d/model/encode", "local/model/dim-1024"])
def test_identity_refuses_more_dimension_forms(label):
    with pytest.raises(cal.Refused, match="dimension|unknown"):
        cal.parse_identity(label)


@pytest.mark.parametrize("label", [BGE, FPT, "local/intfloat/multilingual-e5-large/encode",
                                   "openai/text-embedding-3-small/api", "local/d2v-model/encode"])
def test_identity_accepts_real_model_names(label):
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

def test_synthetic_report_is_never_deployable(work, capsys):
    rows = ([_row(f"o{i}", docs=(f"d{i % 3}",)) for i in range(40)]
            + [_row(f"f{i}", cat="fact", docs=(f"d{i % 3}",)) for i in range(40)]
            + [_row(f"t{i}", split="test") for i in range(40)])
    p = _write(work / "items.jsonl", rows)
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


# ---- partial scores ---------------------------------------------------------------------

def _human_case(n_scored):
    dev = [_row(f"o{i}") for i in range(90)] + [_row(f"f{i}", cat="fact") for i in range(10)]
    scores = ([{"query_id": f"o{i}", "best_similarity": 0.9 - i * 0.001, "identity": BGE}
               for i in range(90)]
              + [{"query_id": f"f{i}", "best_similarity": 0.1, "identity": BGE} for i in range(10)])
    return dev, scores[:n_scored]


def test_partial_scores_are_refused_even_with_human_labels():
    dev, scores = _human_case(80)                      # 20 dev items have no score row
    with pytest.raises(cal.Refused, match="80 of 100 development items"):
        cal.build_report(dev, 0, scores, BGE, "h", labels_human_validated=True)
    full = cal.build_report(dev, 0, _human_case(100)[1], BGE, "h", labels_human_validated=True)
    assert full["status"] == "CALIBRATED" and full["deployable"] is True
    assert full["missing_scores"] == 0


def test_null_similarity_counts_as_scored():
    dev = [_row("a"), _row("b")]
    scores = [{"query_id": "a", "best_similarity": None, "identity": BGE},
              {"query_id": "b", "best_similarity": None, "identity": BGE}]
    rep = cal.build_report(dev, 0, scores, BGE, "h")
    assert rep["missing_scores"] == 0 and rep["no_candidate"] == 2


def test_cli_refuses_partial_scores_with_reason(work, capsys):
    items = _write(work / "items.jsonl", [_row("a"), _row("b")])
    sc = work / "scores.jsonl"
    sc.write_text(json.dumps({"query_id": "a", "best_similarity": 0.5, "identity": BGE}) + "\n")
    assert cal.main(["--items", str(items), "--scores", str(sc), "--identity", BGE]) == 3
    cap = capsys.readouterr()
    assert "REFUSED" in cap.err and "1 missing" in cap.err and cap.out == ""


# ---- --lexical-baseline stdout ------------------------------------------------------------

def test_quiet_app_import_redirects_stdout_and_restores_env(monkeypatch, capsys):
    monkeypatch.delenv("SKIP_DOTENV", raising=False)
    monkeypatch.setenv("SKIP_MODEL_LOAD", "0")
    with cal._quiet_app_import():
        assert os.environ["SKIP_DOTENV"] == "1" and os.environ["SKIP_MODEL_LOAD"] == "0"
        print("Active providers: [x]")
    assert "SKIP_DOTENV" not in os.environ and os.environ["SKIP_MODEL_LOAD"] == "0"
    cap = capsys.readouterr()
    assert cap.out == "" and "Active providers" in cap.err


def test_lexical_baseline_cli_stdout_is_one_json_document(work):
    """Fresh process, so the app import really happens: stdout must parse as JSON."""
    items = _write(work / "items.jsonl",
                   [dict(_row("o1"), query="Tóm tắt tài liệu này"),
                    dict(_row("o3", cat="fact"), query="Điểm đạt tối thiểu là bao nhiêu?"),
                    dict(_row("t1", split="test"), query="held out")])
    be = Path(cal.__file__).resolve().parents[2]
    env = {k: v for k, v in os.environ.items() if k not in ("SKIP_DOTENV", "SKIP_MODEL_LOAD")}
    proc = subprocess.run([sys.executable, "-m", "evaluation.scripts.memory_tree_calibration",
                           "--items", str(items), "--lexical-baseline"],
                          cwd=be, env=env, capture_output=True, text=True, timeout=55)
    assert proc.returncode == 0, proc.stderr[-2000:]
    out = json.loads(proc.stdout)
    assert out["split"] == "development" and out["n_dev_items"] == 2
    assert (out["tp"], out["fp"], out["fn"], out["tn"]) == (1, 0, 0, 1)
    assert "Active providers" not in proc.stdout
