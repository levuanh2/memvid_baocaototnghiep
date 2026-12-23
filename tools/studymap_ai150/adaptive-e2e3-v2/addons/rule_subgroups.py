"""Where does the E3 gain of the QUALITY group come from? (addon; does not touch the approved runner)

Splits the eligible queries that Adaptive routed to E3 by the rule that fired: `uncertain_intent`
(no rule recognised the question) versus every recognised rule (comparison, explanation, summary,
multi_intent, ambiguous/negated, multi_document, multi_entity, follow_up), and reports, per metric,
E2 and E3 means, the paired E3-E2 gain, counts improved/worse/unchanged, the share of the total E3-group
gain, a bootstrap CI over query_id within each subgroup, and a stratified bootstrap CI plus a
label-permutation p for the difference between the two subgroups. Optionally repeats the split by
independent human intent labels (--human-labels, from make_intent_sheet.py) and reports agreement
between the router's detected intent and the human label.

Reads only the private quality.jsonl; writes anonymised aggregates.
Usage: python addons/rule_subgroups.py PRIVATE_DIR OUT_DIR [--B 10000] [--perm 100000] [--seed 20261222]
       [--human-labels FILLED_SHEET.csv --mapping intent_label_mapping.json]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from v2common import LABEL, METRICS, bootstrap_mean, ci, quality_table, read_jsonl, write_csv, write_json  # noqa: E402

INTENT_TO_SHEET = {'definition': 'dinh_nghia', 'factoid': 'du_kien', 'numerical': 'so_lieu', 'formula': 'cong_thuc'}
REASON_TO_SHEET = {'comparison': 'so_sanh', 'explanation': 'giai_thich', 'summary': 'tom_tat', 'multi_intent': 'nhieu_y',
                   'ambiguous': 'mo_ho', 'uncertain_intent': 'khong_nhan_dien'}


def router_label(m):
    """The router's decision in the sheet's vocabulary, for comparison only (never as ground truth)."""
    if m['reason'] == 'single_source_lookup':
        return INTENT_TO_SHEET.get(m['intent'], 'khac')
    return REASON_TO_SHEET.get(m['reason'], 'router_' + str(m['reason']))


COMPLEX = {'comparison', 'explanation', 'summary', 'multi_intent', 'ambiguous', 'multi_document', 'multi_entity', 'follow_up'}
FOCUS = ('ndcg_at_6', 'mrr_at_6', 'recall_at_6', 'top1_relevant', 'hit_at_6', 'precision_at_6')


def describe(name, sel, t, total_gain, B, rng):
    out = []
    for metric in FOCUS:
        d = (t['Fixed E3'][metric] - t['Fixed E2'][metric])[sel]
        e2, e3 = t['Fixed E2'][metric][sel], t['Fixed E3'][metric][sel]
        rec = dict(group=name, metric=LABEL[metric], n=int(sel.sum()))
        if not sel.any():
            out.append(rec)
            continue
        lo, hi = ci(bootstrap_mean(d, B, rng))
        rec.update(E2_mean=float(e2.mean()), E3_mean=float(e3.mean()), mean_gain=float(d.mean()), ci95_low=lo, ci95_high=hi,
                   sum_gain=float(d.sum()), share_of_E3_group_gain=float(d.sum() / total_gain[metric]) if total_gain[metric] else None,
                   improved=int((d > 1e-12).sum()), worsened=int((d < -1e-12).sum()), unchanged=int((np.abs(d) <= 1e-12).sum()))
        if metric == 'top1_relevant':
            rec.update(E2_count=int(e2.sum()), E3_count=int(e3.sum()), net_top1=int(d.sum()))
        out.append(rec)
    return out


def compare(a_name, a, b_name, b, t, B, P, seed):
    out = []
    for k, metric in enumerate(FOCUS):
        d = t['Fixed E3'][metric] - t['Fixed E2'][metric]
        da, db = d[a], d[b]
        if not len(da) or not len(db):
            continue
        rng = np.random.default_rng([seed, 31, k])
        lo, hi = ci(bootstrap_mean(da, B, rng) - bootstrap_mean(db, B, rng))
        pooled, obs, hits = np.concatenate([da, db]), abs(da.mean() - db.mean()), 0
        rp = np.random.default_rng([seed, 32, k])
        for s in range(0, P, 20000):
            n = min(20000, P - s)
            g = pooled[np.argsort(rp.random((n, len(pooled))), axis=1)]
            hits += int((np.abs(g[:, :len(da)].mean(axis=1) - g[:, len(da):].mean(axis=1)) >= obs - 1e-12).sum())
        out.append(dict(comparison=f'{a_name} - {b_name}', metric=LABEL[metric], n=f'{len(da)}+{len(db)}',
                        diff_in_mean_gain=float(da.mean() - db.mean()), ci95_low=lo, ci95_high=hi,
                        method='stratified bootstrap over query_id; label permutation for p', B=B,
                        permutations=P, p_value=(hits + 1) / (P + 1)))
    return out


def cohen_kappa(a, b):
    cats = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[c] * cb[c] for c in cats) / n ** 2
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('out_dir', type=Path)
    p.add_argument('--B', type=int, default=10000)
    p.add_argument('--perm', type=int, default=100000)
    p.add_argument('--seed', type=int, default=20261222)
    p.add_argument('--human-labels', type=Path)
    p.add_argument('--mapping', type=Path)
    a = p.parse_args(argv)
    qids, t, meta = quality_table(read_jsonl(a.private_dir / 'quality.jsonl'))
    eligible = np.array([m['eligible'] for m in meta])
    route = np.array([m['route'] for m in meta])
    reason = np.array([m['reason'] for m in meta])
    e3 = eligible & (route == 'QUALITY')
    unc = e3 & (reason == 'uncertain_intent')
    rec = e3 & (reason != 'uncertain_intent')
    groups = {'all_eligible': eligible, 'adaptive_E2': eligible & (route == 'FAST'), 'adaptive_E3': e3,
              'E3_uncertain_intent': unc, 'E3_recognised_rule': rec,
              'E3_complex_rules': e3 & np.isin(reason, sorted(COMPLEX))}
    for r in sorted(set(reason[e3])):
        groups[f'E3_reason:{r}'] = e3 & (reason == r)
    for r in sorted(set(reason[eligible & (route == 'FAST')])):
        groups[f'E2_reason:{r}'] = eligible & (route == 'FAST') & (reason == r)
    total_gain = {m: float((t['Fixed E3'][m] - t['Fixed E2'][m])[e3].sum()) for m in FOCUS}
    rows = []
    for i, (name, sel) in enumerate(groups.items()):
        rows += describe(name, sel, t, total_gain, a.B, np.random.default_rng([a.seed, 30, i]))
    tests = compare('E3_uncertain_intent', unc, 'E3_recognised_rule', rec, t, a.B, a.perm, a.seed)
    tests += compare('adaptive_E3', e3, 'adaptive_E2', eligible & (route == 'FAST'), t, a.B, a.perm, a.seed)
    write_csv(a.out_dir / 'rule_subgroups.csv', rows)
    write_csv(a.out_dir / 'rule_subgroup_tests.csv', tests)
    summary = dict(counts=dict(adaptive_E3=int(e3.sum()), uncertain_intent=int(unc.sum()), recognised_rule=int(rec.sum()),
                               reasons_E3=dict(Counter(reason[e3]))),
                   expected_from_v1=dict(adaptive_E3=99, uncertain_intent=48, recognised_rule=51),
                   counts_match_v1=bool(e3.sum() == 99 and unc.sum() == 48 and rec.sum() == 51),
                   caveat='router reasons are not intent ground truth; exploratory, AI labels, 5 documents')

    if a.human_labels:
        mapping = json.loads(a.mapping.read_text(encoding='utf-8'))
        with a.human_labels.open(encoding='utf-8-sig', newline='') as f:
            filled = {r['label_id']: r['intent'].strip() for r in csv.DictReader(f) if r.get('intent', '').strip()}
        human = {mapping[k]: v for k, v in filled.items() if k in mapping}
        idx = {m['query_id']: i for i, m in enumerate(meta)}
        labelled = np.zeros(len(meta), dtype=bool)
        hum = np.array([''] * len(meta), dtype=object)
        for q, v in human.items():
            if q in idx:
                labelled[idx[q]] = True
                hum[idx[q]] = v
        hrows = []
        for i, v in enumerate(sorted(set(hum[labelled]))):
            for prefix, base in (('all', eligible), ('adaptive_E3', e3)):
                hrows += describe(f'human:{v}|{prefix}', base & labelled & (hum == v), t, total_gain, a.B,
                                  np.random.default_rng([a.seed, 40, i, len(prefix)]))
        write_csv(a.out_dir / 'human_intent_subgroups.csv', hrows)
        li = np.flatnonzero(labelled)
        router = [router_label(meta[i]) for i in li]
        humans = [str(hum[i]) for i in li]
        conf = Counter(zip(router, humans))
        write_csv(a.out_dir / 'router_vs_human_intent.csv',
                  [dict(router_label=r, human_intent=h, n=n) for (r, h), n in sorted(conf.items())])
        recog = [(r, h) for r, h in zip(router, humans) if r != 'khong_nhan_dien']
        unc_h = Counter(h for r, h in zip(router, humans) if r == 'khong_nhan_dien')
        summary['human_labels'] = dict(
            labelled=int(labelled.sum()), labelled_eligible=int((labelled & eligible).sum()),
            agreement_on_recognised=sum(r == h for r, h in recog) / len(recog) if recog else None,
            cohen_kappa_on_recognised=cohen_kappa(*zip(*recog)) if recog else None,
            uncertain_intent_by_human_label=dict(unc_h),
            note='single human annotator unless stated; the router label is compared, never used as truth')
    write_json(a.out_dir / 'rule_subgroups_summary.json', summary)
    for r in rows:
        if r['metric'] == 'nDCG@6' and r['group'] in ('adaptive_E3', 'E3_uncertain_intent', 'E3_recognised_rule'):
            print(r['group'], r['n'], round(r.get('mean_gain', float('nan')), 5), round(r.get('share_of_E3_group_gain') or 0, 3))
    print(json.dumps(summary['counts']), 'match v1:', summary['counts_match_v1'])


if __name__ == '__main__':
    main()
