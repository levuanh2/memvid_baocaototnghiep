"""Unit tests for the v2 analysis on fabricated rows. These numbers are test fixtures, never results."""
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

import itertools

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import v2common as c  # noqa: E402

CONFIGS = c.CONFIGS


def fake_rows(seed=1, reps=5):
    rng = random.Random(seed)
    quality, latency = [], []
    statuses = ['answerable'] * 116 + ['partially_answerable'] * 7 + ['ambiguous'] * 5 + ['out_of_scope'] * 22
    for i in range(150):
        q = f'T{i:03d}'
        eligible = i < 123
        fast = (i % 5 == 0)
        gold = [rng.randint(1, 39)] if eligible else []
        pool = rng.sample(range(1, 40), 20)
        if eligible and rng.random() < .9:
            pool[rng.randint(0, 9)] = gold[0] if gold[0] not in pool else pool[0]
        top2 = pool[:6]
        top3 = sorted(pool, key=lambda x: (x not in gold, rng.random()))[:6] if rng.random() < .7 else top2
        for phase, rep_list, out in (('quality', [0], quality), ('latency', list(range(1, reps + 1)), latency)):
            for rep in rep_list:
                perm = list(itertools.permutations(CONFIGS))[(i + rep) % 6]
                for cfg in CONFIGS:
                    route = 'FAST' if cfg == 'Fixed E2' or (cfg == 'Adaptive' and fast) else 'QUALITY'
                    top = top2 if route == 'FAST' else top3
                    hits = [int(x in gold) for x in top]
                    s = dict.fromkeys(c.METRICS)
                    if eligible:
                        rr = next((1 / k for k, h in enumerate(hits, 1) if h), 0.0)
                        idcg = 1.0
                        s = dict(recall_at_6=sum(hits) / len(gold), precision_at_6=sum(hits) / 6, mrr_at_6=rr,
                                 ndcg_at_6=sum(h / math.log2(k + 1) for k, h in enumerate(hits, 1)) / idcg,
                                 hit_at_6=int(rr > 0), top1_relevant=int(rr == 1))
                    rerank = route == 'QUALITY'
                    stages = dict(routing_ms=.05 if cfg == 'Adaptive' else None, bm25_ms=1.0 + rng.random(),
                                  embedding_ms=60 + 30 * rng.random(), dense_search_ms=.1, fusion_ms=.02,
                                  reranking_ms=(4000 + 3000 * rng.random()) if rerank else None, unattributed_ms=.01)
                    total = sum(v for v in stages.values() if v)
                    out.append(dict(run_id='x', synthetic=True, phase=phase, repetition_id=rep, query_id=q,
                                    anon_id=f'q{i + 1:03d}', configuration=cfg, key=f'{phase}|{rep}|{q}|{cfg}',
                                    execution_order='>'.join(perm), position_in_order=perm.index(cfg) + 1, sequence=i, eligible=eligible,
                                    label_state='eligible' if eligible else 'other_status', query_words=5 + i % 7,
                                    gold_status=statuses[i], label_type=None, relevant_ids=gold, relevance_labels={},
                                    gold_docs=[f'doc{(i % 5) + 1}'] if eligible else [],
                                    policy_intent='numerical' if fast else 'unknown', policy_route='FAST' if fast else 'QUALITY',
                                    policy_reason='single_source_lookup' if fast else 'uncertain_intent',
                                    detected_intent=('numerical' if fast else 'unknown') if cfg == 'Adaptive' else None,
                                    decision_reason=('single_source_lookup' if fast else 'uncertain_intent') if cfg == 'Adaptive' else 'fixed_configuration',
                                    selected_route=route, success=True, error_type=None, query_status='ok',
                                    candidate_ids=pool, candidate_scores=[0.0] * 20, top6_ids=top, candidate_count=20,
                                    reranker_invoked=rerank, reranker_batch_count=4 if rerank else 0,
                                    total_latency_ms=total, **stages, **s))
    return quality, latency


def write(rows, path):
    with path.open('w') as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')


class StatsTest(unittest.TestCase):
    def test_mcnemar(self):
        self.assertAlmostEqual(c.mcnemar_exact(0, 0), 1.0)
        # b=10, c=0: two-sided exact p = 2 * 0.5**10
        self.assertAlmostEqual(c.mcnemar_exact(10, 0), 2 * 0.5 ** 10)
        self.assertAlmostEqual(c.mcnemar_exact(3, 3), 1.0)

    def test_holm(self):
        self.assertEqual([round(x, 6) for x in c.holm([0.01, 0.04, 0.03])], [0.03, 0.06, 0.06])

    def test_nearest_rank(self):
        v = np.arange(1, 151, dtype=float)
        self.assertEqual(c.nearest_rank(v, .95), 143.0)

    def test_sign_flip_zero(self):
        p, _ = c.sign_flip_test(np.zeros(10), 1000, np.random.default_rng(0))
        self.assertEqual(p, 1.0)


class PipelineTest(unittest.TestCase):
    def test_scripts(self):
        import analyze_paired_results, simulate_random_routing, bootstrap_analysis, analyze_latency, verify_results
        quality, latency = fake_rows()
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            priv, res = d / 'private', d / 'synthetic-results'
            priv.mkdir()
            write(quality, priv / 'quality.jsonl')
            write(latency, priv / 'latency.jsonl')
            analyze_paired_results.main(priv, res)
            simulate_random_routing.main([str(priv), str(res), '--B', '20000'])
            bootstrap_analysis.main([str(priv), str(res), '--B', '2000', '--perm', '2000'])
            analyze_latency.main([str(priv), str(res), '--B', '500'])
            import csv
            sim = {(r['design'], r['metric']): r for r in csv.DictReader((res / 'random_baseline_summary.csv').open())}
            r = sim[('uniform150', 'nDCG@6')]
            # simulated mean must agree with the closed form 0.2*E2 + 0.8*E3 within Monte Carlo error
            self.assertLess(abs(float(r['theory_minus_sim'])), 4 * float(r['sim_sd']) / math.sqrt(20000) + 1e-9)
            report = verify_results.main([str(priv), str(res)])
            self.assertTrue(report['ok'], report)


if __name__ == '__main__':
    unittest.main()
