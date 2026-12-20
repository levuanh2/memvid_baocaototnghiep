import unittest
from replay import BM25, K, checked_span, load_metric, make_chunks


class ReplayTest(unittest.TestCase):
    def test_chunk_utf16_boundary_and_retrieval_policy(self):
        text = "😀 " + "x " * 89 + "y"
        chunks = make_chunks("invented", text, 1)
        self.assertEqual(len(chunks), 2)
        self.assertEqual((chunks[0].begin, chunks[0].end), (0, 180))
        self.assertEqual((chunks[1].begin, chunks[1].end), (181, 182))
        self.assertEqual(BM25(chunks).rank("y y Y"), [2])
        self.assertEqual(BM25(chunks).rank("z"), [])

    def test_chunk_ties_by_original_sequence(self):
        chunks = make_chunks("fake_A", "xy", 1) + make_chunks("fake_B", "xy", 2)
        self.assertEqual(BM25(chunks[::-1]).rank("XY"), [1, 2])

    def test_span_keeps_original_utf16_and_rejects_hybrids(self):
        docs = {"fake_A": ("test", "😀a".encode("utf-16-le"))}
        span = {"doc": "fake_A", "start": 2, "end": 3, "text": "a"}
        self.assertEqual(checked_span(span, docs, "test")[2:], (2, 3))
        with self.assertRaisesRegex(ValueError, "out of split"):
            checked_span(span, docs, "development")
        with self.assertRaisesRegex(ValueError, "span text mismatch"):
            checked_span({**span, "text": "b"}, docs, "test")

    def test_project_metrics_keep_original_ranks_and_fixed_k(self):
        row = load_metric()([1, 1, 2], {1, 2, 3}, K)
        self.assertEqual(row["precision@6"], 2 / K)
        self.assertEqual(row["recall@6"], 2 / 3)
        self.assertEqual(row["mrr"], 1)
        self.assertAlmostEqual(row["ndcg@6"], (1 + 1 / 2) / (1 + 1 / 1.584962500721156 + 1 / 2))

if __name__ == "__main__":
    unittest.main()

