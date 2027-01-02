"""Synthetic checks for private-resume binding without downloading model data."""

import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import benchmark as b
import resume_guard as g


LOCK = dict(chunks=3, queries=2, metric=b.RETRIEVAL_METRIC_VERSION, counts={'eligible': 1, 'other_status': 1})
QUERIES = {'a': 'invented one', 'b': 'invented two'}
LABELS = {'a': ('eligible', [1]), 'b': ('other_status', [])}
INPUT = Path('unused')


class ResumeTests(unittest.TestCase):
    def execute(self, directory, arm, search):
        ticks = iter([0, 1000000, 1000000, 2000000])
        with (patch('benchmark.prepare', return_value=(LOCK, QUERIES, LABELS, ['one', 'two', 'three'])),
              patch('resume_guard.importlib.metadata.version', return_value='fixture'),
              patch('stages.stage', return_value=search),
              patch('benchmark.time.perf_counter_ns', side_effect=lambda: next(ticks)),
              contextlib.redirect_stdout(io.StringIO())):
            b.run(INPUT, directory, arm)

    def receipt(self, directory, arm):
        with patch('resume_guard.importlib.metadata.version', return_value='fixture'):
            return g.checkpoint(directory, arm, LOCK, LABELS)

    def read(self, path):
        return json.loads(path.read_text())

    def overwrite(self, path, value):
        path.write_text(json.dumps(value, sort_keys=True), encoding='utf8')

    def interrupt_after_first(self, directory, arm):
        def search(query, pool):
            if query == QUERIES['b']:
                raise RuntimeError('synthetic interruption')
            return list(pool or [1, 2])
        with self.assertRaisesRegex(RuntimeError, 'synthetic interruption'):
            self.execute(directory, arm, search)

    def test_clean_equals_resumed(self):
        with TemporaryDirectory() as one, TemporaryDirectory() as two:
            clean, resumed = Path(one), Path(two)
            search = lambda query, pool: [1, 2]
            self.execute(clean, 'E0', search)
            self.interrupt_after_first(resumed, 'E0')
            def only_remaining(query, pool):
                self.assertEqual(query, QUERIES['b'])
                return [1, 2]
            self.execute(resumed, 'E0', only_remaining)
            self.assertEqual(self.read(clean/'E0.json'), self.read(resumed/'E0.json'))

    def test_reject_legacy_or_changed_binding(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.interrupt_after_first(folder, 'E0')
            part = next(folder.glob('*.part'))
            saved = self.read(part)
            for stale in ({'arm': 'E0', 'lock': b.digest(LOCK), 'key': 'a', 'row': saved['row']},
                          {**saved, 'binding': '0'*64}):
                self.overwrite(part, stale)
                with self.assertRaises(ValueError):
                    self.execute(folder, 'E0', lambda query, pool: [1, 2])
                self.assertFalse((folder/'E0.json').exists())

    def test_reject_changed_predecessor_and_pool(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.execute(folder, 'E1', lambda query, pool: [1, 2, 3])
            self.execute(folder, 'E2', lambda query, pool: [1, 2, 3])
            self.interrupt_after_first(folder, 'E3')
            earlier = self.receipt(folder, 'E2')
            rewritten = self.read(folder/'E2.json')
            rewritten['rows']['b']['pool'] = [2, 1, 3]
            rewritten['rows']['b']['rank'] = [2, 1, 3]
            self.overwrite(folder/'E2.json', rewritten)
            later = self.receipt(folder, 'E2')
            self.assertNotEqual(earlier['pool_sha256'], later['pool_sha256'])
            self.assertNotEqual(earlier['source_sha256'], later['source_sha256'])
            with self.assertRaises(ValueError):
                self.execute(folder, 'E3', lambda query, pool: list(pool))
            self.assertFalse((folder/'E3.json').exists())

    def test_reject_forged_score_and_out_of_range(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.interrupt_after_first(folder, 'E0')
            part = next(folder.glob('*.part'))
            saved = self.read(part)
            for change in ({'scores': {'mrr': 0.5}}, {'pool': [1, 5], 'rank': [1, 5]},
                           {'pool': [1, 1], 'rank': [1, 1]}, {'rank': [2, 1]}):
                self.overwrite(part, {**saved, 'row': {**saved['row'], **change}})
                with self.assertRaises(ValueError):
                    self.execute(folder, 'E0', lambda query, pool: [1, 2])

    def test_reject_cross_pool_reranking(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.execute(folder, 'E1', lambda query, pool: [1, 2])
            self.execute(folder, 'E2', lambda query, pool: list(pool))
            with self.assertRaises(ValueError):
                self.execute(folder, 'E3', lambda query, pool: [1, 3])

    def test_exact_artifact_bound_even_if_pool_does_not_change(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.execute(folder, 'E1', lambda query, pool: [1, 2])
            self.execute(folder, 'E2', lambda query, pool: list(pool))
            self.interrupt_after_first(folder, 'E3')
            early = self.receipt(folder, 'E2')
            p = folder/'E2.json'
            p.write_bytes(p.read_bytes()+b'\n')
            later = self.receipt(folder, 'E2')
            self.assertEqual(early['pool_sha256'], later['pool_sha256'])
            self.assertNotEqual(early['source_sha256'], later['source_sha256'])
            with self.assertRaises(ValueError):
                self.execute(folder, 'E3', lambda query, pool: list(pool))
