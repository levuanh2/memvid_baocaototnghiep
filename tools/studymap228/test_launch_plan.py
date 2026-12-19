import json
from pathlib import Path
import subprocess
import sys
import unittest

import launch_plan as p


class LaunchPlan(unittest.TestCase):
    def test_cli(self):
        def cli(*args):
            return subprocess.run([sys.executable, '-I', '-B', str(Path(p.__file__)), *args],
                                  capture_output=True, text=True, encoding='utf8', timeout=10)

        for args in [(), ('--run', 'sensitive')]:
            rejected = cli(*args)
            self.assertEqual(rejected.returncode, 2)
            self.assertFalse(rejected.stdout)
            self.assertNotIn('sensitive', rejected.stderr)
        dry = cli('--dry-run')
        self.assertEqual(dry.returncode, 1)
        self.assertEqual(json.loads(dry.stdout), p.plan())

    def test_routes(self):
        report = p.plan()
        self.assertEqual(report['status'], 'BENCHMARK NOT RUN')
        self.assertFalse(report['executable'])
        self.assertFalse(report['hitl_efficacy'])
        arms = report['arms']
        self.assertEqual(len(arms), 8)
        for i in range(8):
            arm = arms[f'E{i}']
            self.assertEqual(arm['metric_k'], 6)
            self.assertEqual(arm['metric_field'], 'retrieval.top_k' if i < 3 else 'rerank.top_n')
            self.assertIn('external_verifier_missing', arm['blockers'])
            for key in ('official_frozen_manifest', 'independent_scope', 'index_identity',
                        'retrieval_adapter', 'local_generator'):
                self.assertIn(key, arm['unverified'])
        for i in (0, 1):
            self.assertEqual(arms[f'E{i}']['graph'], 'hybrid_only')
        for i in (6, 7):
            self.assertEqual(arms[f'E{i}']['graph'], 'cli_missing_isolated_memory_answer')
        self.assertEqual(arms['E7']['evaluation'], 'PRE_REVIEW')
        self.assertEqual([arms[k]['retrieval_top_k'] for k in ('E2', 'E3')], [6, 20])
        for k in ('E2', 'E3'):
            self.assertIn('same_ordered_fusion_pool', arms[k]['unverified'])

    def test_closed_and_redacted(self):
        def unavailable(payload):
            raise RuntimeError('sensitive')

        for verifier in (None, True, unavailable, lambda payload: 1, lambda payload: False):
            result = p.plan(bindings={'index_identity': 'a'*64}, verifier=verifier)
            self.assertIn('index_identity', result['arms']['E0']['unverified'])
            self.assertNotIn('sensitive', json.dumps(result))
            self.assertNotIn('a'*64, json.dumps(result))
        result = p.plan(bindings={'verified': True, 'query': 'sensitive'}, verifier=self.fail)
        self.assertIn('invalid_receipt_references', result['blockers'])
        self.assertNotIn('sensitive', json.dumps(result))

    def test_verified_subset_cannot_launch(self):
        binding = {'index_identity': 'b'*64}

        def fixture(payload):
            request = json.loads(payload)
            return request['bindings'] == binding and request['plan']['code_reference'] == p.CODE

        report = p.plan(bindings=binding, verifier=fixture)
        self.assertFalse(report['executable'])
        self.assertNotIn('index_identity', report['arms']['E0']['unverified'])
        self.assertIn('independent_scope', report['arms']['E0']['unverified'])

    def test_historical_drift(self):
        with self.assertRaises(ValueError):
            p.check_historical_config('E0', b'retrieval: {top_k: 5}')

    def test_fixture_metric_only(self):
        from evaluation.metrics import retrieval_metrics, RETRIEVAL_METRIC_VERSION

        self.assertEqual(RETRIEVAL_METRIC_VERSION, p.METRIC)

        def fake_retrieve(depth):
            return [1, 2, 2, 3, 4, 5, 6][:depth]

        for spec in p.inventory().values():
            ranked = fake_retrieve(spec['candidate_k'])
            scores = retrieval_metrics(ranked, {2, 6}, spec['metric_k'], metric_version=p.METRIC)
            self.assertEqual(scores['recall@6'], 0.5)
            self.assertEqual(scores['mrr'], 0.5)
            self.assertTrue(0 < scores['ndcg@6'] < 1)
