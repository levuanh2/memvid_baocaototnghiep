"""Quality summary, paired E3-E2 deltas, groups, routing errors and v1-v2 comparison.

Reads the private quality.jsonl and writes only aggregates and anonymised per-query rows.
Usage: python analyze_paired_results.py PRIVATE_DIR RESULTS_DIR
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from v2common import (CONFIGS, LABEL, METRICS, PRIMARY, SHORT, doc_alias, mean_metric, quality_table,
                      read_jsonl, require, write_csv, write_json)

HERE = Path(__file__).resolve().parent
V1 = {  # adaptive-e2e3-v1/adaptive_benchmark.json, full precision
    'Fixed E2': dict(recall_at_6=0.8867402245451026, precision_at_6=0.24932249322493225, mrr_at_6=0.8739837398373984,
                     ndcg_at_6=0.8401395283020504, hit_at_6=0.959349593495935, top1_relevant=99, p50_ms=98.769567,
                     p95_ms=342.091571, reranked=0),
    'Fixed E3': dict(recall_at_6=0.9018873403019745, precision_at_6=0.26422764227642276, mrr_at_6=0.9288617886178862,
                     ndcg_at_6=0.8891859701932646, hit_at_6=0.983739837398374, top1_relevant=109, p50_ms=5850.2964065,
                     p95_ms=20442.104182, reranked=150),
    'Adaptive': dict(recall_at_6=0.9018873403019745, precision_at_6=0.26422764227642276, mrr_at_6=0.9288617886178862,
                     ndcg_at_6=0.8866658127220527, hit_at_6=0.983739837398374, top1_relevant=109, p50_ms=5583.079369,
                     p95_ms=19691.766175, reranked=120),
}
PRIOR_GROUPS = dict(e2_total=30, e2_eligible=24, e2_other=6, e3_total=120, e3_eligible=99, e3_other=21,
                    e2_intents={'numerical': 22, 'factoid': 6, 'definition': 2},
                    e3_reasons={'uncertain_intent': 48, 'explanation': 16, 'comparison': 13, 'multi_intent': 11,
                                'summary': 9, 'ambiguous': 2},
                    delta_ndcg_e2_group=0.01292, delta_ndcg_e3_group=0.05781, net_top1_e2_group=0, net_top1_e3_group=10,
                    ambiguous_label_routes={'FAST': 3, 'QUALITY': 2})


def delta_stats(d):
    d = d[~np.isnan(d)]
    n = len(d)
    sd = float(d.std(ddof=1)) if n > 1 else 0.0
    half = 1.959963984540054 * sd / np.sqrt(n) if n > 1 else 0.0
    return dict(n=n, improved=int((d > 1e-12).sum()), worsened=int((d < -1e-12).sum()),
                unchanged=int((np.abs(d) <= 1e-12).sum()), mean_delta=float(d.mean()) if n else None,
                median_delta=float(np.median(d)) if n else None, sd_delta=sd,
                ci95_normal_low=float(d.mean() - half) if n else None, ci95_normal_high=float(d.mean() + half) if n else None,
                sum_delta=float(d.sum()))


def main(private_dir: Path, results: Path):
    rows = read_jsonl(private_dir / 'quality.jsonl')
    require(not any(r['synthetic'] for r in rows) or 'synthetic' in str(results), 'synthetic rows need a synthetic results dir')
    qids, t, meta = quality_table(rows)
    require(len(qids) == 150, f'expected 150 queries, found {len(qids)}')
    eligible = np.array([m['eligible'] for m in meta])
    require(int(eligible.sum()) == 123, f'expected 123 eligible, found {int(eligible.sum())}')
    route = np.array([m['route'] for m in meta])
    aliases = doc_alias(meta)

    # 1. summary on 123 eligible; outcomes, routes and rerank counts on 150
    summary = []
    for c in CONFIGS:
        rs = [m['rows'][c] for m in meta]
        rec = dict(configuration=c, n_total=150, n_eligible=int(eligible.sum()))
        for metric in METRICS:
            rec[metric] = mean_metric(t[c][metric], metric)
        rec.update(reranked_queries=sum(r['reranker_invoked'] for r in rs),
                   reranker_batches=sum(r['reranker_batch_count'] for r in rs),
                   reranker_pairs=sum(r['candidate_count'] for r in rs if r['reranker_invoked']),
                   fast=sum(r['selected_route'] == 'FAST' for r in rs), quality=sum(r['selected_route'] == 'QUALITY' for r in rs),
                   success=sum(r['success'] for r in rs), errors=sum(not r['success'] for r in rs),
                   outcomes=dict(Counter(r['query_status'] for r in rs)))
        summary.append(rec)
    write_csv(results / 'benchmark_summary.csv', summary)

    # 2. anonymised per-query quality (no text, no chunk or label ids)
    per_query = []
    for i, m in enumerate(meta):
        rec = dict(anon_id=m['anon_id'], eligible=m['eligible'], gold_status=m['gold_status'], detected_intent=m['intent'],
                   selected_route=m['route'], decision_reason=m['reason'],
                   gold_document='+'.join(aliases[d] for d in m['gold_docs']) or None, label_type=m['label_type'])
        for c in CONFIGS:
            for metric in METRICS:
                v = t[c][metric][i]
                rec[f'{SHORT[c]}_{metric}'] = None if np.isnan(v) else float(v)
        for metric in METRICS:
            v = t['Fixed E3'][metric][i] - t['Fixed E2'][metric][i]
            rec[f'delta_E3_E2_{metric}'] = None if np.isnan(v) else float(v)
        per_query.append(rec)
    write_csv(results / 'per_query_quality.csv', per_query)

    # 3. routing distribution
    dist = []
    for r_name in ('FAST', 'QUALITY'):
        sel = route == r_name
        dist.append(dict(group='route', value=r_name, total=int(sel.sum()), eligible=int((sel & eligible).sum()),
                         other=int((sel & ~eligible).sum())))
    for key in ('intent', 'reason', 'gold_status'):
        for (r_name, v), n in sorted(Counter((m['route'], m[key]) for m in meta).items()):
            ne = sum(1 for m in meta if m['route'] == r_name and m[key] == v and m['eligible'])
            dist.append(dict(group=f'{r_name}:{key}', value=v, total=n, eligible=ne, other=n - ne))
    write_csv(results / 'routing_distribution.csv', dist)

    # 4. groups: E3-E2 deltas
    groups = {'all_eligible_123': eligible, 'route_E2_FAST': eligible & (route == 'FAST'),
              'route_E3_QUALITY': eligible & (route == 'QUALITY')}
    for key, prefix in (('intent', 'intent'), ('reason', 'reason'), ('gold_status', 'status'), ('label_type', 'type')):
        for v in sorted({str(m[key]) for m in meta if m['eligible'] and m[key] is not None}):
            groups[f'{prefix}:{v}'] = eligible & np.array([str(m[key]) == v for m in meta])
    for d, a in aliases.items():
        groups[f'document:{a}'] = eligible & np.array([m['gold_docs'] == [d] for m in meta])
    multi = eligible & np.array([len(m['gold_docs']) > 1 for m in meta])
    if multi.any():
        groups['document:multi'] = multi
    group_rows = []
    for g, sel in groups.items():
        if not sel.any():
            continue
        for metric in METRICS:
            d = (t['Fixed E3'][metric] - t['Fixed E2'][metric])[sel]
            rec = dict(group=g, metric=LABEL[metric], **delta_stats(d))
            for c in CONFIGS:
                rec[f'{SHORT[c]}_value'] = mean_metric(t[c][metric][sel], metric)
            group_rows.append(rec)
    write_csv(results / 'group_comparison.csv', group_rows)

    # 5. routing error analysis (anonymised)
    errors = []
    for i, m in enumerate(meta):
        if not m['eligible']:
            continue
        e2, e3 = t['Fixed E2'][PRIMARY][i], t['Fixed E3'][PRIMARY][i]
        if abs(e3 - e2) <= 1e-12:
            continue
        chosen = 'E2' if m['route'] == 'FAST' else 'E3'
        better = 'E3' if e3 > e2 else 'E2'
        r2, r3 = m['rows']['Fixed E2'], m['rows']['Fixed E3']
        gold = set(r2['relevant_ids'])
        first = lambda top: next((k for k, x in enumerate(top, 1) if x in gold), None)
        errors.append(dict(anon_id=m['anon_id'], detected_intent=m['intent'], decision_reason=m['reason'],
                           selected_route=m['route'], better_branch=better, adaptive_chose_lower=chosen != better,
                           ndcg_E2=float(e2), ndcg_E3=float(e3), delta_ndcg=float(e3 - e2),
                           first_relevant_rank_E2=first(r2['top6_ids']), first_relevant_rank_E3=first(r3['top6_ids']),
                           relevant_in_pool=len(gold & set(r2['candidate_ids'])), relevant_total=len(gold),
                           relevant_in_top6_E2=len(gold & set(r2['top6_ids'])), relevant_in_top6_E3=len(gold & set(r3['top6_ids'])),
                           gold_document='+'.join(aliases[d] for d in m['gold_docs'])))
    errors.sort(key=lambda r: (not r['adaptive_chose_lower'], -abs(r['delta_ndcg'])))
    write_csv(results / 'routing_error_analysis.csv', errors)

    # 6. v1 vs v2 quality (latency is compared in analyze_latency.py)
    v1v2 = []
    for s in summary:
        for metric in METRICS:
            old, new = V1[s['configuration']][metric], s[metric]
            v1v2.append(dict(configuration=s['configuration'], metric=LABEL[metric], v1=old, v2=new, abs_diff=new - old,
                             rel_diff=(new - old) / old if old else None, match=abs(new - old) < 1e-9))
        old, new = V1[s['configuration']]['reranked'], s['reranked_queries']
        v1v2.append(dict(configuration=s['configuration'], metric='Reranked queries', v1=old, v2=new, abs_diff=new - old,
                         rel_diff=(new - old) / old if old else None, match=old == new))
    write_csv(results / 'v1_vs_v2_quality.csv', v1v2)

    # 7. re-check of earlier derived group values
    fast, qual = groups['route_E2_FAST'], groups['route_E3_QUALITY']
    net = lambda sel: int((t['Fixed E3']['top1_relevant'] - t['Fixed E2']['top1_relevant'])[sel].sum())
    amb = [m for m in meta if m['gold_status'] == 'ambiguous']
    recheck = dict(
        e2_total=int((route == 'FAST').sum()), e2_eligible=int(fast.sum()), e2_other=int(((route == 'FAST') & ~eligible).sum()),
        e3_total=int((route == 'QUALITY').sum()), e3_eligible=int(qual.sum()), e3_other=int(((route == 'QUALITY') & ~eligible).sum()),
        e2_intents=dict(Counter(m['intent'] for m in meta if m['route'] == 'FAST')),
        e3_reasons=dict(Counter(m['reason'] for m in meta if m['route'] == 'QUALITY' and m['eligible'])),
        delta_ndcg_e2_group=float((t['Fixed E3'][PRIMARY] - t['Fixed E2'][PRIMARY])[fast].mean()),
        delta_ndcg_e3_group=float((t['Fixed E3'][PRIMARY] - t['Fixed E2'][PRIMARY])[qual].mean()),
        net_top1_e2_group=net(fast), net_top1_e3_group=net(qual),
        ambiguous_label_routes=dict(Counter(m['route'] for m in amb)),
        ambiguous_label_reasons=[dict(anon_id=m['anon_id'], route=m['route'], reason=m['reason'], intent=m['intent']) for m in amb])
    checks = []
    for key, prior in PRIOR_GROUPS.items():
        new = recheck[key]
        ok = (abs(new - prior) < 5e-6 if isinstance(prior, float) else new == prior)
        checks.append(dict(item=key, prior=prior, v2=new, match=ok))
    write_csv(results / 'prior_group_recheck.csv', checks)
    write_json(results / 'benchmark_summary.json', dict(summary=summary, prior_group_recheck=recheck,
                                                        n_queries=150, n_eligible=int(eligible.sum()),
                                                        synthetic=any(r['synthetic'] for r in rows)))
    print(json.dumps(dict(summary=[{k: s[k] for k in ('configuration', 'ndcg_at_6', 'recall_at_6', 'top1_relevant', 'reranked_queries')} for s in summary],
                          recheck={c['item']: c['match'] for c in checks}), default=str))


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]))
