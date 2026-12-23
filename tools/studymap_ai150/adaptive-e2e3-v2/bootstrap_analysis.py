"""Paired bootstrap CIs and paired tests on the 123 eligible queries (resampling unit: query_id).

Primary metric: nDCG@6. Secondary: Recall@6, Precision@6, MRR@6, Hit@6, Top-1 (Holm within each comparison).
Tests: paired sign-flip permutation for continuous metrics; exact McNemar for Hit@6 and Top-1.
Route-group comparison: stratified bootstrap that resamples queries within the FAST and QUALITY groups,
keeping each query's E2/E3 pair together.

Usage: python bootstrap_analysis.py PRIVATE_DIR RESULTS_DIR [--B 10000] [--perm 100000] [--seed 20261222]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from v2common import (LABEL, METRICS, PRIMARY, bootstrap_mean, ci, holm, mcnemar_exact, quality_table, read_jsonl,
                      require, sign_flip_test, write_csv)

PAIRS = (('Fixed E3', 'Fixed E2'), ('Adaptive', 'Fixed E3'), ('Adaptive', 'Fixed E2'))
BINARY = {'hit_at_6', 'top1_relevant'}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('results', type=Path)
    p.add_argument('--B', type=int, default=10000)
    p.add_argument('--perm', type=int, default=100000)
    p.add_argument('--seed', type=int, default=20261222)
    a = p.parse_args(argv)
    qids, t, meta = quality_table(read_jsonl(a.private_dir / 'quality.jsonl'))
    eligible = np.array([m['eligible'] for m in meta])
    route = np.array([m['route'] for m in meta])
    require(eligible.sum() == 123)
    rows, tests = [], []
    for pi, (x, y) in enumerate(PAIRS):
        family = []
        for k, metric in enumerate(METRICS):
            d = (t[x][metric] - t[y][metric])[eligible]
            rng = np.random.default_rng([a.seed, pi, k])
            boot = bootstrap_mean(d, a.B, rng)
            lo, hi = ci(boot)
            sd = float(d.std(ddof=1))
            rec = dict(comparison=f'{x} - {y}', metric=LABEL[metric], role='primary' if metric == PRIMARY else 'secondary',
                       n=int(len(d)), mean_diff=float(d.mean()), ci95_low=lo, ci95_high=hi, B=a.B, seed=a.seed,
                       method='paired bootstrap over query_id (percentile)', effect_size_dz=float(d.mean() / sd) if sd else None)
            if metric == 'top1_relevant':
                rec['count_diff'] = int(d.sum())
            rows.append(rec)
            if metric in BINARY:
                xa, ya = t[x][metric][eligible], t[y][metric][eligible]
                b = int(((xa == 1) & (ya == 0)).sum())
                c = int(((xa == 0) & (ya == 1)).sum())
                pval, method, nperm = mcnemar_exact(b, c), 'exact McNemar (two-sided)', None
                extra = dict(discordant_x_only=b, discordant_y_only=c)
            else:
                pval, nperm = sign_flip_test(d, a.perm, np.random.default_rng([a.seed, pi, k, 9]))
                method, extra = 'paired sign-flip permutation (two-sided, (b+1)/(B+1))', {}
            family.append(dict(comparison=f'{x} - {y}', metric=LABEL[metric], role=rec['role'], n=int(len(d)),
                               mean_diff=float(d.mean()), p_value=pval, method=method, permutations=nperm,
                               nonzero_pairs=int((np.abs(d) > 1e-12).sum()), **extra))
        secondary = [f for f in family if f['role'] == 'secondary']
        for f, adj in zip(secondary, holm([f['p_value'] for f in secondary])):
            f['p_holm_secondary'] = adj
        for f in family:
            f.setdefault('p_holm_secondary', None)
        tests.extend(family)

    # E3-E2 within route groups and the difference between groups (stratified bootstrap)
    fast, qual = eligible & (route == 'FAST'), eligible & (route == 'QUALITY')
    for k, metric in enumerate(METRICS):
        d_all = t['Fixed E3'][metric] - t['Fixed E2'][metric]
        df, dq = d_all[fast], d_all[qual]
        rng = np.random.default_rng([a.seed, 7, k])
        bf, bq = bootstrap_mean(df, a.B, rng), bootstrap_mean(dq, a.B, rng)
        for name, d, b in (('E3 - E2 | Adaptive chose E2', df, bf), ('E3 - E2 | Adaptive chose E3', dq, bq)):
            lo, hi = ci(b)
            rows.append(dict(comparison=name, metric=LABEL[metric], role='primary' if metric == PRIMARY else 'secondary',
                             n=int(len(d)), mean_diff=float(d.mean()), ci95_low=lo, ci95_high=hi, B=a.B, seed=a.seed,
                             method='bootstrap over query_id within group',
                             count_diff=int(d.sum()) if metric == 'top1_relevant' else None))
        lo, hi = ci(bq - bf)
        rows.append(dict(comparison='(E3 - E2 | chose E3) - (E3 - E2 | chose E2)', metric=LABEL[metric],
                         role='primary' if metric == PRIMARY else 'secondary', n=f'{len(dq)}+{len(df)}',
                         mean_diff=float(dq.mean() - df.mean()), ci95_low=lo, ci95_high=hi, B=a.B, seed=a.seed,
                         method='stratified bootstrap (within-group resampling, E2/E3 pair kept per query)'))
        # permutation of group labels for the difference in mean gain
        rngp = np.random.default_rng([a.seed, 8, k])
        pooled = np.concatenate([dq, df])
        obs = abs(dq.mean() - df.mean())
        hits = 0
        for s in range(0, a.perm, 20000):
            n = min(20000, a.perm - s)
            perm = np.argsort(rngp.random((n, len(pooled))), axis=1)
            g = pooled[perm]
            hits += int((np.abs(g[:, :len(dq)].mean(axis=1) - g[:, len(dq):].mean(axis=1)) >= obs - 1e-12).sum())
        tests.append(dict(comparison='gain difference between route groups', metric=LABEL[metric],
                          role='primary' if metric == PRIMARY else 'secondary', n=f'{len(dq)}+{len(df)}',
                          mean_diff=float(dq.mean() - df.mean()), p_value=(hits + 1) / (a.perm + 1),
                          method='label permutation of per-query E3-E2 gain (two-sided, (b+1)/(B+1))',
                          permutations=a.perm, nonzero_pairs=int((np.abs(pooled) > 1e-12).sum()), p_holm_secondary=None))
    grp = [f for f in tests if f['comparison'] == 'gain difference between route groups' and f['role'] == 'secondary']
    for f, adj in zip(grp, holm([f['p_value'] for f in grp])):
        f['p_holm_secondary'] = adj
    # Document-cluster sensitivity: leave one Test document out (only 5 clusters, so no cluster CI).
    from v2common import doc_alias
    aliases = doc_alias(meta)
    sens = []
    for d, alias in list(aliases.items()) + [(None, 'none')]:
        keep = eligible & np.array([d is None or d not in m['gold_docs'] for m in meta])
        for x, y in PAIRS:
            dd = (t[x][PRIMARY] - t[y][PRIMARY])[keep]
            sens.append(dict(left_out_document=alias, comparison=f'{x} - {y}', metric=LABEL[PRIMARY], n=int(keep.sum()),
                             mean_diff=float(dd.mean())))
    write_csv(a.results / 'document_sensitivity.csv', sens)
    write_csv(a.results / 'bootstrap_ci.csv', rows)
    write_csv(a.results / 'statistical_tests.csv', tests)
    for r in rows:
        if r['metric'] == 'nDCG@6':
            print(r['comparison'], round(r['mean_diff'], 5), [round(r['ci95_low'], 5), round(r['ci95_high'], 5)])


if __name__ == '__main__':
    main()
