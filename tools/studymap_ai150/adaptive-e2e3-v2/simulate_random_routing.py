"""Random Routing Baseline with the Adaptive budget (30 E2 / 120 E3), from the real per-query E2/E3 scores.

No model call: each simulation picks routes, then reads the stored Fixed E2 or Fixed E3 score of every
query. Quality is scored on the 123 eligible queries only. Latency is not simulated.

Designs:
  uniform150   exactly 30 of 150 queries to E2, uniformly without replacement (main baseline)
  stratified   exactly 24 of 123 eligible and 6 of 27 other queries to E2 (sensitivity)

Usage: python simulate_random_routing.py PRIVATE_DIR RESULTS_DIR [--B 100000] [--seed 20261222]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from v2common import CONFIGS, LABEL, METRICS, mean_metric, quality_table, read_jsonl, require, write_csv, write_json


def simulate(m2, m3, eligible, n_e2, B, rng, stratified=False, chunk=20000):
    """Return B simulated metric values (mean over eligible, or count for Top-1 handled by caller)."""
    n = len(m2)
    gain = np.where(eligible, m3 - m2, 0.0)  # E3 minus E2 per query; 0 for non-eligible
    base = m3[eligible].sum()
    out = np.empty(B)
    idx_e = np.flatnonzero(eligible)
    idx_o = np.flatnonzero(~eligible)
    for s in range(0, B, chunk):
        b = min(chunk, B - s)
        if not stratified:
            keys = rng.random((b, n))
            chosen = np.argpartition(keys, n_e2, axis=1)[:, :n_e2]
            out[s:s + b] = base - gain[chosen].sum(axis=1)
        else:
            ke, ko = n_e2
            chosen = idx_e[np.argpartition(rng.random((b, len(idx_e))), ke, axis=1)[:, :ke]]
            # The 6 of 27 non-eligible picks carry no quality score, so only the 24 of 123 matter here.
            out[s:s + b] = base - gain[chosen].sum(axis=1)
    return out


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('results', type=Path)
    p.add_argument('--B', type=int, default=100000)
    p.add_argument('--seed', type=int, default=20261222)
    a = p.parse_args(argv)
    rows = read_jsonl(a.private_dir / 'quality.jsonl')
    qids, t, meta = quality_table(rows)
    eligible = np.array([m['eligible'] for m in meta])
    route = np.array([m['route'] for m in meta])
    n_fast = int((route == 'FAST').sum())
    n_fast_e = int(((route == 'FAST') & eligible).sum())
    n_fast_o = n_fast - n_fast_e
    require(len(qids) == 150 and eligible.sum() == 123)
    n_e = int(eligible.sum())
    out, dists = [], {}
    for design, n_e2, strat in (('uniform150', n_fast, False), ('stratified', (n_fast_e, n_fast_o), True)):
        for k, metric in enumerate(METRICS):
            rng = np.random.default_rng([a.seed, k, 0 if design == 'uniform150' else 1])
            m2 = np.nan_to_num(t['Fixed E2'][metric])
            m3 = np.nan_to_num(t['Fixed E3'][metric])
            sums = simulate(m2, m3, eligible, n_e2, a.B, rng, strat)
            vals = sums if metric == 'top1_relevant' else sums / n_e
            adaptive = mean_metric(t['Adaptive'][metric], metric)
            e2v, e3v = mean_metric(t['Fixed E2'][metric], metric), mean_metric(t['Fixed E3'][metric], metric)
            share = (n_fast / 150) if not strat else (n_fast_e / n_e)
            theory = share * e2v + (1 - share) * e3v
            ge = int((vals >= adaptive - 1e-12).sum())
            p_tail = (ge + 1) / (a.B + 1)
            se_mean = float(vals.std(ddof=1) / np.sqrt(a.B))
            out.append(dict(design=design, metric=LABEL[metric], B=a.B, seed=a.seed, n_eligible=n_e,
                            e2_budget=n_fast if not strat else f'{n_fast_e}+{n_fast_o}',
                            sim_mean=float(vals.mean()), sim_median=float(np.median(vals)), sim_sd=float(vals.std(ddof=1)),
                            sim_p2_5=float(np.quantile(vals, .025)), sim_p97_5=float(np.quantile(vals, .975)),
                            sim_mean_ci95_low=float(vals.mean() - 1.96 * se_mean), sim_mean_ci95_high=float(vals.mean() + 1.96 * se_mean),
                            theory_expectation=theory, theory_minus_sim=theory - float(vals.mean()),
                            fixed_e2=e2v, fixed_e3=e3v, adaptive=adaptive, adaptive_minus_sim_mean=adaptive - float(vals.mean()),
                            share_ge_adaptive=ge / a.B, p_tail_mc=p_tail, p_tail_mc_se=float(np.sqrt(p_tail * (1 - p_tail) / a.B)),
                            adaptive_percentile=float((vals < adaptive - 1e-12).mean())))
            if design == 'uniform150':
                hist, edges = np.histogram(vals, bins=60)
                dists[LABEL[metric]] = dict(counts=hist.tolist(), edges=edges.tolist(), adaptive=adaptive,
                                            e2=e2v, e3=e3v, mean=float(vals.mean()))
    write_csv(a.results / 'random_baseline_summary.csv', out)
    write_json(a.results / 'random_baseline_hist.json', dict(B=a.B, seed=a.seed, design='uniform150', hist=dists))
    for r in out:
        if r['metric'] == 'nDCG@6':
            print(r['design'], 'sim', round(r['sim_mean'], 5), 'adaptive', round(r['adaptive'], 5), 'p', r['p_tail_mc'])


if __name__ == '__main__':
    main()
