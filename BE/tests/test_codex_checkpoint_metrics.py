"""Disposable SQLite drills and independent numerical controls."""
import csv
import hashlib
import math
import sqlite3

import pytest

from evaluation import metrics as metrics_module
from evaluation.metrics import bootstrap_ci, paired_bootstrap, retrieval_metrics
from evaluation.scripts.f1_at_k import summarize_csv
from scripts.checkpoint_lifecycle_report import _open_readonly


def test_local_backup_and_vacuum_into_restore_committed_wal(tmp_path):
    source = tmp_path / "synthetic.sqlite"
    backup = tmp_path / "backup.sqlite"
    compact = tmp_path / "compact.sqlite"
    with sqlite3.connect(source) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE checkpoint_fixture (id INTEGER PRIMARY KEY, pending INTEGER, value BLOB)")
        writer.executemany("INSERT INTO checkpoint_fixture VALUES (?, ?, ?)",
                           [(1, 1, b"synthetic pending"), (2, 0, b"synthetic complete")])
        writer.commit()
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO checkpoint_fixture VALUES (3, 0, X'00')")
        # Use an independent reader: uncommitted row 3 must not enter the backup.
        with sqlite3.connect(source) as reader, sqlite3.connect(backup) as dest:
            reader.backup(dest)
        writer.rollback()
        writer.execute("VACUUM INTO ?", (str(compact),))
        for path in (backup, compact):
            with sqlite3.connect(path) as restored:
                assert restored.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                assert restored.execute("SELECT id, pending FROM checkpoint_fixture ORDER BY id").fetchall() == [(1, 1), (2, 0)]


def test_immutable_reader_does_not_see_active_wal(tmp_path):
    path = tmp_path / "wal.sqlite"
    writer = sqlite3.connect(path)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE t (id)")
        writer.execute("INSERT INTO t VALUES (42)")
        writer.commit()
        with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as old:
            with pytest.raises(sqlite3.OperationalError, match="no such table"):
                old.execute("SELECT * FROM t")
        reader, included = _open_readonly(path)
        try:
            assert included and reader.execute("SELECT * FROM t").fetchall() == [(42,)]
        finally:
            reader.close()
    finally:
        writer.close()


def test_corrupt_checkpoint_read_refuses_without_modifying_source(tmp_path):
    path = tmp_path / "corrupt.sqlite"
    path.write_bytes(b"synthetic corrupt database")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    conn, _ = _open_readonly(path)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("PRAGMA integrity_check").fetchall()
    finally:
        conn.close()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_precision_recall_mrr_ndcg_have_independent_hand_calculation():
    result = retrieval_metrics([9, 2, 4], {2, 4, 8}, 3)
    assert result["precision@3"] == pytest.approx(2 / 3)
    assert result["recall@3"] == pytest.approx(2 / 3)
    assert result["mrr"] == .5
    assert result["ndcg@3"] == pytest.approx((1 / math.log2(3) + .5) / (1 + 1 / math.log2(3) + .5))
    assert retrieval_metrics([], set(), 3)["n_relevant"] == 0


def test_macro_f1_is_not_harmonic_of_means(tmp_path):
    path = tmp_path / "synthetic.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["experiment_id", "run_id", "n_relevant", "precision@6", "recall@6"])
        writer.writeheader()
        for p, r in [(1 / 6, 1.), (1., .5)]:
            writer.writerow({"experiment_id": "synthetic_R1", "run_id": "fixture", "n_relevant": 1,
                             "precision@6": p, "recall@6": r})
    result, = summarize_csv(path, samples=100)
    assert result["macro_f1@6"] == pytest.approx((2 / 7 + 2 / 3) / 2)
    assert result["macro_f1@6"] != pytest.approx(result["harmonic_of_means@6"])


def test_bootstrap_seed_and_pairing_are_reproducible():
    assert bootstrap_ci([0., .5, 1.], seed=42, samples=100) == bootstrap_ci([0., .5, 1.], seed=42, samples=100)
    assert paired_bootstrap([1., 2.], [1., 2.], samples=100)["ci95"] == [0., 0.]
    with pytest.raises(ValueError):
        paired_bootstrap([1.], [])


@pytest.mark.xfail(condition=getattr(metrics_module, "RETRIEVAL_METRIC_VERSION", "legacy") != "unique-credit-original-ranks-v2",
                   strict=True, reason="EVAL-DUP-01: legacy duplicate ranked IDs inflate recall above 1")
def test_duplicate_result_ids_cannot_inflate_recall():
    result = retrieval_metrics([7, 7, 7], {7}, 3)
    assert result["recall@3"] <= 1


from tests._codex_offline import codex_offline_network  # noqa: F401, E402
