"""Latency of the repeated CPU pass: per repetition and pooled, stage breakdown, cluster bootstrap CIs.

Unit of resampling is query_id: a bootstrap draw takes 150 query ids with replacement and keeps all of
their repetitions and all three configurations together. Repetitions are never treated as queries.
Percentiles: p50 = median; p90/p95/p99 = nearest rank (the v1 convention).

Usage: python analyze_latency.py PRIVATE_DIR RESULTS_DIR [--B 10000] [--seed 20261222]
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from v2common import CONFIGS, SHORT, STAGES, latency_stats, read_jsonl, require, write_csv, write_json

V1_LAT = {'Fixed E2': (98.769567, 342.091571), 'Fixed E3': (5850.2964065, 20442.104182), 'Adaptive': (5583.079369, 19691.766175)}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('results', type=Path)
    p.add_argument('--B', type=int, default=10000)
    p.add_argument('--seed', type=int, default=20261222)
    a = p.parse_args(argv)
    done = json.loads((a.private_dir / 'latency_done.json').read_text())
    keep = set(done['complete_repetitions'])
    allrows = [r for r in read_jsonl(a.private_dir / 'latency.jsonl') if r['phase'] == 'latency']
    rows = [r for r in allrows if r['repetition_id'] in keep]
    reps = sorted(keep)
    for rep in reps:
        require(len({r['session_id'] for r in rows if r['repetition_id'] == rep}) == 1, f'repetition {rep} mixes sessions')
    qids = sorted({r['query_id'] for r in rows}, key=lambda q: next(r['anon_id'] for r in rows if r['query_id'] == q))
    require(len(qids) == 150 and len(reps) >= 5, f'{len(qids)} queries, {len(reps)} repetitions')
    require(len(rows) == 150 * 3 * len(reps), f'{len(rows)} rows')
    require(all(r['success'] for r in rows), 'failed rows in latency pass')
    by = {(r['query_id'], r['configuration'], r['repetition_id']): r for r in rows}
    route = {q: by[(q, 'Adaptive', reps[0])]['selected_route'] for q in qids}
    # every repetition must give the same ranking as the quality pass
    quality = {(r['query_id'], r['configuration']): r for r in read_jsonl(a.private_dir / 'quality.jsonl')}
    mismatched = sum(by[(q, c, rep)]['top6_ids'] != quality[(q, c)]['top6_ids'] for q in qids for c in CONFIGS for rep in reps)
    route_flips = sum(by[(q, 'Adaptive', rep)]['selected_route'] != route[q] for q in qids for rep in reps)

    per_query = []
    for r in sorted(rows, key=lambda r: (r['repetition_id'], r['sequence'], r['position_in_order'])):
        per_query.append(dict(anon_id=r['anon_id'], configuration=r['configuration'], repetition_id=r['repetition_id'],
                              selected_route=r['selected_route'], adaptive_route=route[r['query_id']],
                              execution_order=r['execution_order'], position_in_order=r['position_in_order'],
                              sequence=r['sequence'], **{k: r[k] for k in STAGES}, total_latency_ms=r['total_latency_ms'],
                              reranker_invoked=r['reranker_invoked'], reranker_batch_count=r['reranker_batch_count'],
                              candidate_count=r['candidate_count'], success=r['success']))
    write_csv(a.results / 'per_query_latency.csv', per_query)

    summary = []
    mats = {c: np.array([[by[(q, c, rep)]['total_latency_ms'] for rep in reps] for q in qids]) for c in CONFIGS}
    groups = {'all': [True] * 150, 'adaptive_FAST': [route[q] == 'FAST' for q in qids],
              'adaptive_QUALITY': [route[q] == 'QUALITY' for q in qids]}
    for c in CONFIGS:
        for g, sel in groups.items():
            sel = np.array(sel)
            for j, rep in enumerate(reps):
                summary.append(dict(configuration=c, group=g, repetition=rep, **latency_stats(mats[c][sel, j]),
                                    reranked_queries=sum(by[(q, c, rep)]['reranker_invoked'] for q, s in zip(qids, sel) if s)))
            pooled = mats[c][sel].ravel()
            summary.append(dict(configuration=c, group=g, repetition='pooled', **latency_stats(pooled),
                                total_per_pass_ms=float(mats[c][sel].sum() / len(reps)),
                                reranked_queries=sum(by[(q, c, reps[0])]['reranker_invoked'] for q, s in zip(qids, sel) if s)))
            summary.append(dict(configuration=c, group=g, repetition='per_query_median_of_reps',
                                **latency_stats(np.median(mats[c][sel], axis=1))))
    write_csv(a.results / 'latency_summary.csv', summary)

    # stage breakdown (pooled over repetitions)
    breakdown = []
    for c in CONFIGS:
        for g, sel in groups.items():
            rs = [by[(q, c, rep)] for q, s in zip(qids, sel) if s for rep in reps]
            total = float(np.mean([r['total_latency_ms'] for r in rs]))
            rec = dict(configuration=c, group=g, n_rows=len(rs), mean_total_ms=total)
            for st in STAGES:
                v = [r[st] for r in rs if r[st] is not None]
                m = float(np.sum(v) / len(rs)) if v else 0.0  # mean over all rows; absent stage counts as 0
                rec[f'{st}_mean'] = m
                rec[f'{st}_share'] = m / total if total else None
            rec['reranker_batches_per_pass'] = sum(r['reranker_batch_count'] for r in rs) / len(reps)
            rec['reranker_pairs_per_pass'] = sum(r['candidate_count'] for r in rs if r['reranker_invoked']) / len(reps)
            breakdown.append(rec)
    write_csv(a.results / 'latency_breakdown.csv', breakdown)

    # cluster bootstrap CIs; the same query draw for all configurations
    ci_rows = []
    rng = np.random.default_rng([a.seed, 42])
    nq = len(qids)
    stats = {c: {k: np.empty(a.B) for k in ('mean', 'p50', 'p95', 'total')} for c in CONFIGS}
    for s in range(0, a.B, 1000):
        b = min(1000, a.B - s)
        idx = rng.integers(0, nq, size=(b, nq))
        for c in CONFIGS:
            vals = mats[c][idx].reshape(b, -1)
            vals.sort(axis=1)
            n = vals.shape[1]
            stats[c]['mean'][s:s + b] = vals.mean(axis=1)
            stats[c]['p50'][s:s + b] = np.median(vals, axis=1)
            stats[c]['p95'][s:s + b] = vals[:, int(np.ceil(.95 * n)) - 1]
            stats[c]['total'][s:s + b] = vals.sum(axis=1) / len(reps)
    point = {c: latency_stats(mats[c].ravel()) for c in CONFIGS}
    for c in CONFIGS:
        pt = point[c]
        pt_total = float(mats[c].sum() / len(reps))
        for k, v in (('mean', pt['mean']), ('p50', pt['p50']), ('p95', pt['p95']), ('total', pt_total)):
            lo, hi = np.quantile(stats[c][k], [.025, .975])
            ci_rows.append(dict(quantity=f'{SHORT[c]} {k}', estimate=v, ci95_low=float(lo), ci95_high=float(hi), B=a.B,
                                method='cluster bootstrap over query_id, repetitions kept'))
    for x, y in (('Adaptive', 'Fixed E3'), ('Fixed E3', 'Fixed E2'), ('Adaptive', 'Fixed E2')):
        for k in ('mean', 'p50', 'p95', 'total'):
            px = point[x][k] if k != 'total' else float(mats[x].sum() / len(reps))
            py = point[y][k] if k != 'total' else float(mats[y].sum() / len(reps))
            diff = stats[x][k] - stats[y][k]
            rel = diff / stats[y][k]
            lo, hi = np.quantile(diff, [.025, .975])
            rlo, rhi = np.quantile(rel, [.025, .975])
            ci_rows.append(dict(quantity=f'{SHORT[x]} - {SHORT[y]} {k}', estimate=px - py, ci95_low=float(lo), ci95_high=float(hi),
                                relative=(px - py) / py if py else None, relative_ci95_low=float(rlo), relative_ci95_high=float(rhi),
                                B=a.B, method='cluster bootstrap over query_id, paired configurations'))
    write_csv(a.results / 'latency_ci.csv', ci_rows)

    # order effects and variance decomposition (helps read P95/P50)
    diag = []
    for c in CONFIGS:
        for pos in (1, 2, 3):
            v = [r['total_latency_ms'] for r in rows if r['configuration'] == c and r['position_in_order'] == pos]
            diag.append(dict(kind='position_mean_ms', configuration=c, key=pos, value=float(np.mean(v)), n=len(v)))
        m = mats[c]
        within = float(m.var(axis=1, ddof=1).mean())
        between = float(np.median(m, axis=1).var(ddof=1))
        diag.append(dict(kind='within_query_var_ms2', configuration=c, key='mean over queries', value=within, n=m.size))
        diag.append(dict(kind='between_query_var_ms2', configuration=c, key='var of per-query medians', value=between, n=len(m)))
        diag.append(dict(kind='between_share', configuration=c, key='between/(between+within)',
                         value=between / (between + within) if between + within else None, n=len(m)))
        words = np.array([by[(q, c, reps[0])].get('query_words') or 0 for q in qids], dtype=float)
        med = np.median(m, axis=1)
        if words.std() > 0:
            diag.append(dict(kind='corr_query_words_vs_median_ms', configuration=c, key='pearson',
                             value=float(np.corrcoef(words, med)[0, 1]), n=len(m)))
        for st in ('embedding_ms', 'reranking_ms', 'bm25_ms', 'dense_search_ms'):
            sv = np.array([[by[(q, c, rep)][st] or 0.0 for rep in reps] for q in qids])
            if sv.any():
                diag.append(dict(kind=f'{st}_p95_over_p50', configuration=c, key='pooled',
                                 value=float(np.sort(sv.ravel())[int(np.ceil(.95 * sv.size)) - 1] / np.median(sv)), n=sv.size))
    diag.append(dict(kind='abandoned_repetitions', configuration='all', key='ids', value=len(done.get('abandoned_repetitions', [])), n=len(allrows) - len(rows)))
    diag.append(dict(kind='rank_mismatch_vs_quality_pass', configuration='all', key='rows', value=mismatched, n=len(rows)))
    diag.append(dict(kind='adaptive_route_flips_across_reps', configuration='Adaptive', key='rows', value=route_flips, n=150 * len(reps)))
    write_csv(a.results / 'latency_diagnostics.csv', diag)

    v1v2 = []
    for c in CONFIGS:
        for k, old in zip(('p50', 'p95'), V1_LAT[c]):
            new = point[c][k]
            v1v2.append(dict(configuration=c, metric=f'{k.upper()} (ms)', v1=old, v2=new, abs_diff=new - old,
                             rel_diff=(new - old) / old, match=None,
                             note='different measurement: v2 pools 5 repetitions after warm-up on another CPU'))
    write_csv(a.results / 'v1_vs_v2_latency.csv', v1v2)
    write_json(a.results / 'latency_point.json', dict(point=point, reps=reps, rank_mismatch=mismatched, route_flips=route_flips,
                                                      rows=len(rows)))
    for c in CONFIGS:
        print(SHORT[c], {k: round(point[c][k], 1) for k in ('mean', 'p50', 'p95', 'p95_over_p50')})


if __name__ == '__main__':
    main()
