"""Independent consistency checks of the v2 rows and the exported aggregates.

Recomputes every quality metric from top-6 ids and relevant ids with its own code (not
evaluation.metrics), recomputes the summary means, re-runs the random-routing simulation for nDCG@6
from its recorded seed, and scans the public results for fields or text that must stay private.

Usage: python verify_results.py PRIVATE_DIR RESULTS_DIR [--input PRIVATE_INPUT_JSON]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

from v2common import CONFIGS, METRICS, read_jsonl, write_json

PRIVATE_FIELDS = ('relevant_ids', 'candidate_ids', 'top6_ids', 'relevance_labels', 'query_id', 'bm25_ids', 'dense_ids',
                  'candidate_scores', 'rerank_scores', 'gold_docs')


def own_metrics(top, gold):
    gold = set(gold)
    seen, hits = set(), []
    for x in top[:6]:
        hits.append(int(x in gold and x not in seen))
        seen.add(x)
    rr = next((1 / k for k, h in enumerate(hits, 1) if h), 0.0)
    idcg = sum(1 / math.log2(k + 1) for k in range(1, min(len(gold), 6) + 1))
    return dict(recall_at_6=sum(hits) / len(gold), precision_at_6=sum(hits) / 6, mrr_at_6=rr,
                ndcg_at_6=sum(h / math.log2(k + 1) for k, h in enumerate(hits, 1)) / idcg,
                hit_at_6=int(rr > 0), top1_relevant=int(rr == 1))


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('results', type=Path)
    p.add_argument('--input', type=Path)
    a = p.parse_args(argv)
    checks = {}
    q = read_jsonl(a.private_dir / 'quality.jsonl')
    keys = Counter(r['key'] for r in q)
    checks['quality_rows_450'] = len(q) == 450
    checks['quality_no_duplicate_keys'] = max(keys.values()) == 1
    qids = {r['query_id'] for r in q}
    checks['queries_150'] = len(qids) == 150
    elig = {r['query_id'] for r in q if r['eligible']}
    checks['eligible_123'] = len(elig) == 123
    checks['all_quality_rows_success'] = all(r['success'] for r in q)
    bad = 0
    for r in q:
        if r['eligible']:
            m = own_metrics(r['top6_ids'], r['relevant_ids'])
            bad += any(abs(m[k] - r[k]) > 1e-12 for k in METRICS)
        else:
            bad += any(r[k] is not None for k in METRICS)
    checks['metrics_recomputed_independently'] = bad == 0
    by = {(r['query_id'], r['configuration']): r for r in q}
    same_pool = all(by[(x, 'Fixed E2')]['candidate_ids'] == by[(x, 'Fixed E3')]['candidate_ids'] == by[(x, 'Adaptive')]['candidate_ids'] for x in qids)
    checks['same_candidate_pool_all_configs'] = same_pool
    twin = all(by[(x, 'Adaptive')]['top6_ids'] == by[(x, 'Fixed E2' if by[(x, 'Adaptive')]['selected_route'] == 'FAST' else 'Fixed E3')]['top6_ids'] for x in qids)
    checks['adaptive_equals_chosen_branch'] = twin
    checks['adaptive_route_label_free'] = all(by[(x, 'Adaptive')]['selected_route'] == by[(x, 'Adaptive')]['policy_route'] for x in qids)
    checks['reranker_really_ran'] = all((r['reranking_ms'] or 0) > 1.0 for r in q if r['reranker_invoked']) and \
        sum(r['reranker_invoked'] for r in q) > 0
    checks['embedding_really_ran'] = all((r['embedding_ms'] or 0) > 0.5 for r in q)
    # summary means from rows
    summary = {r['configuration']: r for r in csv.DictReader((a.results / 'benchmark_summary.csv').open(encoding='utf-8'))}
    mism = 0
    for cfg in CONFIGS:
        for k in METRICS:
            vals = [by[(x, cfg)][k] for x in sorted(elig)]
            v = sum(vals) if k == 'top1_relevant' else sum(vals) / len(vals)
            mism += abs(v - float(summary[cfg][k])) > 1e-9
    checks['summary_recomputed_from_rows'] = mism == 0
    # random simulation reproducibility (nDCG@6, uniform150)
    sim = {(r['design'], r['metric']): r for r in csv.DictReader((a.results / 'random_baseline_summary.csv').open(encoding='utf-8'))}
    r = sim[('uniform150', 'nDCG@6')]
    from simulate_random_routing import simulate
    order = sorted(qids, key=lambda x: by[(x, 'Adaptive')]['anon_id'])
    eligible = np.array([x in elig for x in order])
    m2 = np.array([by[(x, 'Fixed E2')]['ndcg_at_6'] or 0.0 for x in order])
    m3 = np.array([by[(x, 'Fixed E3')]['ndcg_at_6'] or 0.0 for x in order])
    n_fast = sum(by[(x, 'Adaptive')]['selected_route'] == 'FAST' for x in qids)
    k = METRICS.index('ndcg_at_6')
    vals = simulate(m2, m3, eligible, n_fast, int(r['B']), np.random.default_rng([int(r['seed']), k, 0])) / eligible.sum()
    checks['random_simulation_reproducible'] = abs(float(vals.mean()) - float(r['sim_mean'])) < 1e-9
    checks['random_mean_matches_theory'] = abs(float(r['theory_minus_sim'])) < 4 * float(r['sim_sd']) / math.sqrt(int(r['B'])) + 1e-9
    # latency pass
    lat_path = a.private_dir / 'latency.jsonl'
    if lat_path.exists():
        lat = [x for x in read_jsonl(lat_path) if x['phase'] == 'latency']
        lk = Counter(x['key'] for x in lat)
        reps = sorted({x['repetition_id'] for x in lat})
        checks['latency_rows_at_least_2250'] = len(lat) >= 2250
        checks['latency_reps_at_least_5'] = len(reps) >= 5
        checks['latency_no_duplicate_keys'] = max(lk.values()) == 1
        checks['latency_complete_grid'] = len(lat) == 150 * 3 * len(reps)
        checks['latency_all_success'] = all(x['success'] for x in lat)
        orders = Counter(x['execution_order'] for x in lat if x['position_in_order'] == 1)
        checks['execution_orders_balanced'] = len(orders) == 6 and max(orders.values()) - min(orders.values()) <= len(reps)
        checks['latency_rank_equals_quality'] = all(x['top6_ids'] == by[(x['query_id'], x['configuration'])]['top6_ids'] for x in lat)
        checks['stage_times_not_double_counted'] = all(x['unattributed_ms'] >= -1e-6 for x in lat)
    # public files: no private fields, no query text
    leaks = []
    texts = []
    if a.input and a.input.exists():
        data = json.loads(a.input.read_text(encoding='utf-8'))
        texts = [v['query'] for v in data['final'].values() if len(v['query']) > 12]
        texts += [d['text'][i:i + 60] for d in data['documents'] for i in range(0, len(d['text']), 400)]
    for f in sorted(a.results.rglob('*')):
        if f.suffix not in ('.csv', '.json', '.md'):
            continue
        content = f.read_text(encoding='utf-8')
        head = content.splitlines()[0] if f.suffix == '.csv' else content
        leaks += [f'{f.name}:{fld}' for fld in PRIVATE_FIELDS if (f',{fld},' in f',{head},' if f.suffix == '.csv' else f'"{fld}"' in head)]
        leaks += [f'{f.name}:text' for t in texts if t and t in content]
    checks['public_results_free_of_private_fields'] = not leaks
    checks['text_scan_done'] = bool(texts)
    synthetic = any(x['synthetic'] for x in q)
    ok = all(v for k, v in checks.items() if k != 'text_scan_done')
    report = dict(ok=ok, synthetic=synthetic, checks=checks, leaks=leaks[:20])
    write_json(a.results / 'verification.json', report)
    print(json.dumps(report, indent=1))
    return report


if __name__ == '__main__':
    raise SystemExit(0 if main()['ok'] else 1)
