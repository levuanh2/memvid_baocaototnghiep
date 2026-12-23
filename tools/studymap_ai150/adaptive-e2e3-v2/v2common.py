"""Shared helpers for the v2 analysis scripts. Pure numpy and stdlib; no model or network."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

CONFIGS = ('Fixed E2', 'Fixed E3', 'Adaptive')
SHORT = {'Fixed E2': 'E2', 'Fixed E3': 'E3', 'Adaptive': 'Adaptive'}
METRICS = ('recall_at_6', 'precision_at_6', 'mrr_at_6', 'ndcg_at_6', 'hit_at_6', 'top1_relevant')
LABEL = {'recall_at_6': 'Recall@6', 'precision_at_6': 'Precision@6', 'mrr_at_6': 'MRR@6', 'ndcg_at_6': 'nDCG@6',
         'hit_at_6': 'Hit@6', 'top1_relevant': 'Top-1'}
STAGES = ('routing_ms', 'bm25_ms', 'embedding_ms', 'dense_search_ms', 'fusion_ms', 'reranking_ms', 'unattributed_ms')
PRIMARY = 'ndcg_at_6'


def read_jsonl(path: Path):
    rows = []
    with Path(path).open(encoding='utf-8') as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def require(ok, message='v2 analysis contract mismatch'):
    if not ok:
        raise ValueError(message)


def quality_table(rows):
    """Return (query ids in roster order, {config: {metric: array over 150}}, meta per query)."""
    rows = [r for r in rows if r['phase'] == 'quality']
    by = {(r['query_id'], r['configuration']): r for r in rows}
    qids = sorted({r['query_id'] for r in rows}, key=lambda q: next(r['anon_id'] for r in rows if r['query_id'] == q))
    for q in qids:
        for c in CONFIGS:
            require((q, c) in by, f'missing quality row {q} {c}')
    table = {c: {m: np.array([np.nan if by[(q, c)][m] is None else float(by[(q, c)][m]) for q in qids]) for m in METRICS}
             for c in CONFIGS}
    meta = [dict(query_id=q, anon_id=by[(q, 'Adaptive')]['anon_id'], eligible=by[(q, 'Adaptive')]['eligible'],
                 route=by[(q, 'Adaptive')]['selected_route'], reason=by[(q, 'Adaptive')]['decision_reason'],
                 intent=by[(q, 'Adaptive')]['detected_intent'], gold_status=by[(q, 'Adaptive')]['gold_status'],
                 label_type=by[(q, 'Adaptive')].get('label_type'), gold_docs=by[(q, 'Adaptive')].get('gold_docs') or [],
                 rows={c: by[(q, c)] for c in CONFIGS}) for q in qids]
    return qids, table, meta


def mean_metric(values, metric):
    v = values[~np.isnan(values)]
    return float(v.sum()) if metric == 'top1_relevant' else float(v.mean())


def nearest_rank(sorted_values, p):
    """Nearest-rank percentile, the v1 convention for p95 (index ceil(p*n)-1)."""
    n = len(sorted_values)
    return float(sorted_values[max(0, math.ceil(p * n) - 1)])


def latency_stats(values):
    v = np.sort(np.asarray(values, dtype=float))
    p50 = float(np.median(v))
    return dict(n=int(len(v)), mean=float(v.mean()), sd=float(v.std(ddof=1)) if len(v) > 1 else 0.0,
                min=float(v[0]), p50=p50, p90=nearest_rank(v, .90), p95=nearest_rank(v, .95),
                p99=nearest_rank(v, .99), max=float(v[-1]), total=float(v.sum()),
                p95_over_p50=nearest_rank(v, .95) / p50 if p50 else None)


def holm(pvalues):
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def mcnemar_exact(b, c):
    """Two-sided exact McNemar on discordant counts b and c."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def sign_flip_test(d, B, rng):
    """Paired permutation test (random sign flips) for mean(d) = 0, two-sided, with (b+1)/(B+1)."""
    d = np.asarray(d, dtype=float)
    observed = abs(d.mean())
    if not np.any(d):
        return 1.0, 0
    hits, done = 0, 0
    while done < B:
        n = min(20000, B - done)
        signs = rng.choice((-1.0, 1.0), size=(n, len(d)))
        hits += int((np.abs((signs * d).mean(axis=1)) >= observed - 1e-12).sum())
        done += n
    return (hits + 1) / (B + 1), B


def bootstrap_mean(d, B, rng):
    d = np.asarray(d, dtype=float)
    out = np.empty(B)
    for s in range(0, B, 20000):
        n = min(20000, B - s)
        idx = rng.integers(0, len(d), size=(n, len(d)))
        out[s:s + n] = d[idx].mean(axis=1)
    return out


def ci(samples, level=.95):
    lo, hi = np.quantile(samples, [(1 - level) / 2, 1 - (1 - level) / 2])
    return float(lo), float(hi)


def write_csv(path: Path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    fields = fields or list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fields, extrasaction='raise')
        w.writeheader()
        for r in rows:
            w.writerow({k: fmt(r.get(k)) for k in fields})


def fmt(v):
    if isinstance(v, float):
        if math.isnan(v):
            return ''
        return repr(round(v, 10))
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return '' if v is None else v


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def doc_alias(meta):
    """Stable D1..D5 aliases for the five Test documents, by first appearance in roster order."""
    names = []
    for m in meta:
        for d in m['gold_docs']:
            if d not in names:
                names.append(d)
    return {d: f'D{i}' for i, d in enumerate(names, 1)}


# Release boundary: the only files and columns that may leave the private directory.
_Q = [f'{c}_{m}' for c in ('E2', 'E3', 'Adaptive') for m in METRICS] + [f'delta_E3_E2_{m}' for m in METRICS]
RELEASE_SCHEMA = {
    'benchmark_summary.csv': ['configuration', 'n_total', 'n_eligible', *METRICS, 'reranked_queries', 'reranker_batches',
                              'reranker_pairs', 'fast', 'quality', 'success', 'errors', 'outcomes'],
    'per_query_quality.csv': ['anon_id', 'eligible', 'detected_intent', 'selected_route', 'decision_reason', *_Q],
    'routing_distribution.csv': ['group', 'value', 'total', 'eligible', 'other'],
    'group_comparison.csv': ['group', 'metric', 'n', 'improved', 'worsened', 'unchanged', 'mean_delta', 'median_delta',
                             'sd_delta', 'ci95_normal_low', 'ci95_normal_high', 'sum_delta', 'E2_value', 'E3_value', 'Adaptive_value'],
    'routing_error_analysis.csv': ['anon_id', 'detected_intent', 'decision_reason', 'selected_route', 'better_branch',
                                   'adaptive_chose_lower', 'ndcg_E2', 'ndcg_E3', 'delta_ndcg', 'first_relevant_rank_E2',
                                   'first_relevant_rank_E3', 'relevant_in_pool', 'relevant_total', 'relevant_in_top6_E2',
                                   'relevant_in_top6_E3'],
    'v1_vs_v2_quality.csv': ['configuration', 'metric', 'v1', 'v2', 'abs_diff', 'rel_diff', 'match'],
    'v1_vs_v2_latency.csv': ['configuration', 'metric', 'v1', 'v2', 'abs_diff', 'rel_diff', 'match', 'note'],
    'v1_vs_v2.csv': ['configuration', 'metric', 'v1', 'v2', 'abs_diff', 'rel_diff', 'match', 'note'],
    'prior_group_recheck.csv': ['item', 'prior', 'v2', 'match'],
    'random_baseline_summary.csv': ['design', 'metric', 'B', 'seed', 'n_eligible', 'e2_budget', 'sim_mean', 'sim_median', 'sim_sd',
                                    'sim_p2_5', 'sim_p97_5', 'sim_mean_ci95_low', 'sim_mean_ci95_high', 'theory_expectation',
                                    'theory_minus_sim', 'fixed_e2', 'fixed_e3', 'adaptive', 'adaptive_minus_sim_mean',
                                    'share_ge_adaptive', 'p_tail_mc', 'p_tail_mc_se', 'adaptive_percentile'],
    'bootstrap_ci.csv': ['comparison', 'metric', 'role', 'n', 'mean_diff', 'ci95_low', 'ci95_high', 'B', 'seed', 'method',
                         'effect_size_dz', 'count_diff'],
    'statistical_tests.csv': ['comparison', 'metric', 'role', 'n', 'mean_diff', 'p_value', 'method', 'permutations',
                              'nonzero_pairs', 'discordant_x_only', 'discordant_y_only', 'p_holm_secondary'],
    'document_sensitivity.csv': ['left_out_document', 'comparison', 'metric', 'n', 'mean_diff'],
    'per_query_latency.csv': ['anon_id', 'configuration', 'repetition_id', 'selected_route', 'adaptive_route', 'execution_order',
                              'position_in_order', 'sequence', *STAGES, 'total_latency_ms', 'reranker_invoked',
                              'reranker_batch_count', 'candidate_count', 'success'],
    'latency_summary.csv': ['configuration', 'group', 'repetition', 'n', 'mean', 'sd', 'min', 'p50', 'p90', 'p95', 'p99', 'max',
                            'total', 'p95_over_p50', 'reranked_queries', 'total_per_pass_ms'],
    'latency_breakdown.csv': ['configuration', 'group', 'n_rows', 'mean_total_ms', *[f'{s}_{k}' for s in STAGES for k in ('mean', 'share')],
                              'reranker_batches_per_pass', 'reranker_pairs_per_pass'],
    'latency_ci.csv': ['quantity', 'estimate', 'ci95_low', 'ci95_high', 'B', 'method', 'relative', 'relative_ci95_low', 'relative_ci95_high'],
    'latency_diagnostics.csv': ['kind', 'configuration', 'key', 'value', 'n'],
    'benchmark_summary.json': None, 'random_baseline_hist.json': None, 'latency_point.json': None, 'verification.json': None,
    'BANG_SO_LIEU_BAI_BAO.xlsx': None,
}
