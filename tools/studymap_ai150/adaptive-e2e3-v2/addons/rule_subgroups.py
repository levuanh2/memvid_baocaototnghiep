"""Where does the E3 gain of the QUALITY group come from? (addon; does not touch the approved runner)

Splits the eligible queries that Adaptive routed to QUALITY (E3) by the router's decision reason:
`uncertain_intent` (no rule fired) versus every recognised rule. This is a descriptive split by
*router reason*; it is not a split by the true intent of the question. Per group and metric it reports
E2 and E3 means, the paired E3-E2 gain, counts improved/worse/unchanged, the share of the total E3-group
gain, Top-1 counts and proportions with their denominators, and a bootstrap interval over query_id. The
difference between the two subgroups gets a stratified bootstrap interval and a label-permutation p, and
a leave-one-document-out table shows how much each of the five Test documents moves the gains. All of it
is exploratory: AI-generated relevance labels, five documents, post-hoc groups, and query-level
resampling that treats queries as exchangeable although they cluster by document.

The script refuses to run unless the quality pass is complete and bound to the exact input: 450 unique
rows, 150 distinct queries equal to the input's Test roster, three configurations each, 123 eligible
queries matching the input's status, finite metrics, one run_id derived from run_lock.json, the input's
SHA-256 on every row, the three arms of each query agreeing on eligibility, status, labels and policy
fields, metrics in their domains, and a quality-only verification receipt (verify_quality.py) for these
exact quality.jsonl bytes. It never changes a route: if the
counts are not 99/48/51 it reports the discrepancy.

Optional --human-labels repeats the split by a filled blind intent sheet (make_intent_sheet.py). The sheet
must carry the controlled taxonomy, unique known label ids, and a mapping file bound to the same input and
roster; the annotation status (who, how many, blind or not) must be stated. Intent labels say what a
question asks; they are not relevance or answer-quality labels.

Usage: python addons/rule_subgroups.py PRIVATE_DIR OUT_DIR --input INPUT_JSON [--B 10000] [--perm 100000]
       [--seed 20261222] [--human-labels FILLED.csv --mapping intent_label_mapping.json
        --annotator-kind human|ai --annotators N --blind yes|no]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from v2common import CONFIGS, LABEL, bootstrap_mean, ci, doc_alias, quality_table, read_jsonl, write_csv, write_json  # noqa: E402
from make_intent_sheet import CATEGORIES, ISSUE, pairs_sha256, roster_sha256  # noqa: E402

TAXONOMY = tuple(c for c, _ in CATEGORIES)
INTENT_TO_SHEET = {'definition': 'dinh_nghia', 'factoid': 'du_kien', 'numerical': 'so_lieu', 'formula': 'cong_thuc'}
REASON_TO_SHEET = {'comparison': 'so_sanh', 'explanation': 'giai_thich', 'summary': 'tom_tat', 'multi_intent': 'nhieu_y',
                   'ambiguous': 'mo_ho', 'uncertain_intent': 'khong_nhan_dien'}
COMPLEX = {'comparison', 'explanation', 'summary', 'multi_intent', 'ambiguous', 'multi_document', 'multi_entity', 'follow_up'}
FOCUS = ('ndcg_at_6', 'mrr_at_6', 'recall_at_6', 'top1_relevant', 'hit_at_6', 'precision_at_6')
BINARY = {'top1_relevant', 'hit_at_6'}
VERIFIED = Path('addons') / 'quality_verified.json'
EXPECTED = dict(rows=450, queries=150, eligible=123, adaptive_E3=99, uncertain_intent=48, recognised_rule=51)

SUBGROUP_COLS = ['group', 'metric', 'n', 'E2_mean', 'E3_mean', 'mean_gain', 'ci95_low', 'ci95_high', 'sum_gain',
                 'share_of_E3_group_gain', 'improved', 'worsened', 'unchanged', 'E2_count', 'E3_count', 'net_top1',
                 'E2_rate', 'E3_rate']
TEST_COLS = ['comparison', 'metric', 'n', 'diff_in_mean_gain', 'ci95_low', 'ci95_high', 'method', 'B', 'permutations',
             'p_value', 'interpretation']
DOC_COLS = ['left_out_document', 'group', 'metric', 'n', 'mean_gain']
DOC_COUNT_COLS = ['document', 'group', 'n']
CONF_COLS = ['router_label', 'human_intent', 'n']
CAVEAT = ('Router-reason groups describe what the rules did, not the true intent of the question. Exploratory and '
          'descriptive only: AI-generated relevance labels (not human-validated), 5 Test documents, post-hoc groups, '
          'query-level resampling that assumes exchangeable queries although they cluster by document. Intervals and '
          'p-values are descriptive, not confirmatory; see the leave-one-document-out table.')


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def lock_digest(lock) -> str:
    return sha256(json.dumps(lock, sort_keys=True, separators=(',', ':')).encode())[:16]


def fail(problems):
    raise SystemExit('REFUSED: quality pass not complete or not bound to this input:\n  ' + '\n  '.join(problems))


def check_quality(private_dir: Path, input_path: Path):
    """Integrity gate. Returns (rows, input data, receipt) or exits listing every problem found."""
    raw = input_path.read_bytes()
    data = json.loads(raw)
    final = data['final']
    roster = sorted(k for k, v in final.items() if v.get('split') == 'test')
    lock = json.loads((private_dir / 'run_lock.json').read_text(encoding='utf-8'))
    qpath = private_dir / 'quality.jsonl'
    qbytes = qpath.read_bytes()
    rows = read_jsonl(qpath)
    p = []
    in_sha = sha256(raw)
    if lock.get('input_sha256') != in_sha:
        p.append('run_lock input_sha256 differs from --input')
    if lock.get('synthetic'):
        p.append('run_lock says synthetic')
    if any(r.get('phase') != 'quality' for r in rows):
        p.append('non-quality rows in quality.jsonl')
    keys = Counter((r.get('query_id'), r.get('configuration')) for r in rows)
    dup = [k for k, n in keys.items() if n > 1]
    if dup:
        p.append(f'{len(dup)} duplicate (query, configuration) keys')
    if len(rows) != EXPECTED['rows']:
        p.append(f'{len(rows)} rows, expected {EXPECTED["rows"]}')
    qids = sorted({r.get('query_id') for r in rows})
    if len(qids) != EXPECTED['queries']:
        p.append(f'{len(qids)} distinct queries, expected {EXPECTED["queries"]}')
    if qids != roster:
        p.append('query ids differ from the input Test roster')
    missing = [(q, c) for q in qids for c in CONFIGS if (q, c) not in keys]
    if missing:
        p.append(f'{len(missing)} missing (query, configuration) cells')
    if set(c for _, c in keys) - set(CONFIGS):
        p.append('unknown configuration')
    want_run = lock_digest(lock)
    if {r.get('run_id') for r in rows} != {want_run}:
        p.append('run_id not the one derived from run_lock.json')
    if not all(r.get('input_sha256') == in_sha for r in rows):
        p.append('input_sha256 missing or different on some rows')
    if not all(r.get('success') is True for r in rows):
        p.append('unsuccessful rows')
    if any(r.get('synthetic') for r in rows):
        p.append('synthetic rows')
    by = {(r.get('query_id'), r.get('configuration')): r for r in rows}
    want_elig = {k for k in roster if final[k].get('status') in ('answerable', 'partially_answerable')}
    arm_mismatch = route_mismatch = 0
    for qid in qids:
        arms = [by.get((qid, c)) for c in CONFIGS]
        if any(x is None for x in arms):
            continue
        status = final.get(qid, {}).get('status')
        if any(x.get('eligible') is not (qid in want_elig) or x.get('gold_status') != status for x in arms) or \
                len({json.dumps([x.get('label_state'), x.get('relevant_ids')], sort_keys=True) for x in arms}) != 1:
            arm_mismatch += 1
        pol = {(x.get('policy_route'), x.get('policy_reason'), x.get('policy_intent')) for x in arms}
        e2, e3, ad = arms
        if len(pol) != 1 or e2.get('selected_route') != 'FAST' or e3.get('selected_route') != 'QUALITY' or \
                ad.get('selected_route') != ad.get('policy_route') or ad.get('decision_reason') != ad.get('policy_reason') or \
                ad.get('detected_intent') != ad.get('policy_intent') or ad.get('selected_route') not in ('FAST', 'QUALITY'):
            route_mismatch += 1
    if arm_mismatch:
        p.append(f'{arm_mismatch} queries whose three arms disagree on eligibility, status or labels, or differ from the input')
    if route_mismatch:
        p.append(f'{route_mismatch} queries with inconsistent fixed or adaptive routes or decision reasons')
    elig = {r['query_id'] for r in rows if r.get('eligible')}
    if len(elig) != EXPECTED['eligible']:
        p.append(f'{len(elig)} eligible queries, expected {EXPECTED["eligible"]}')
    if elig != want_elig:
        p.append('eligible set differs from the input status')
    bad_domain = 0
    for r in rows:
        vals = {m: r.get(m) for m in FOCUS}
        if r.get('eligible') is True:
            for m, v in vals.items():
                if not (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 1) or \
                        (m in BINARY and v not in (0, 1)):
                    bad_domain += 1
                    break
        elif any(v is not None for v in vals.values()):
            bad_domain += 1
    if bad_domain:
        p.append(f'{bad_domain} rows with metrics outside their domain (finite, [0,1], Top-1/Hit binary, null when ineligible)')
    rec_path = private_dir / VERIFIED
    rec = json.loads(rec_path.read_text(encoding='utf-8')) if rec_path.exists() else {}
    q_sha = sha256(qbytes)
    if not (rec.get('ok') is True and rec.get('run_id') == want_run and rec.get('quality_jsonl_sha256') == q_sha
            and rec.get('input_sha256') == in_sha and rec.get('run_lock_sha256') == sha256((private_dir / 'run_lock.json').read_bytes())):
        p.append('no quality-only verification receipt for these exact bytes (run addons/verify_quality.py; rows changed since?)')
    if p:
        fail(p)
    receipt = dict(input_sha256=in_sha, roster_sha256=roster_sha256(data), quality_jsonl_sha256=q_sha,
                   run_id=want_run, rows=len(rows), queries=len(qids), eligible=len(elig),
                   verification=dict(ok=True, scope='quality-only', verification_sha256=rec.get('verification_sha256')))
    return rows, data, receipt


def router_label(m):
    """The router's decision in the sheet's vocabulary, for comparison only (never as ground truth)."""
    if m['reason'] == 'single_source_lookup':
        return INTENT_TO_SHEET.get(m['intent'], 'khac')
    return REASON_TO_SHEET.get(m['reason'], 'router_' + str(m['reason']))


def describe(name, sel, t, total_gain, B, rng):
    out = []
    for metric in FOCUS:
        rec = dict(group=name, metric=LABEL[metric], n=int(sel.sum()))
        if not sel.any():
            out.append(rec)
            continue
        e2, e3 = t['Fixed E2'][metric][sel], t['Fixed E3'][metric][sel]
        d = e3 - e2
        lo, hi = ci(bootstrap_mean(d, B, rng))
        rec.update(E2_mean=float(e2.mean()), E3_mean=float(e3.mean()), mean_gain=float(d.mean()), ci95_low=lo, ci95_high=hi,
                   sum_gain=float(d.sum()), share_of_E3_group_gain=float(d.sum() / total_gain[metric]) if total_gain[metric] else None,
                   improved=int((d > 1e-12).sum()), worsened=int((d < -1e-12).sum()), unchanged=int((np.abs(d) <= 1e-12).sum()))
        if metric == 'top1_relevant':
            rec.update(E2_count=int(e2.sum()), E3_count=int(e3.sum()), net_top1=int(d.sum()),
                       E2_rate=float(e2.mean()), E3_rate=float(e3.mean()))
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
                        method='stratified bootstrap over query_id; label permutation for p (assumes exchangeable queries)',
                        B=B, permutations=P, p_value=(hits + 1) / (P + 1), interpretation='exploratory, descriptive'))
    return out


def doc_sensitivity(groups, meta, t):
    aliases = doc_alias(meta)
    sens, counts = [], []
    for name in ('adaptive_E3', 'E3_uncertain_intent', 'E3_recognised_rule'):
        sel = groups[name]
        for d, alias in list(aliases.items()) + [(None, 'none')]:
            keep = sel & np.array([d is None or d not in m['gold_docs'] for m in meta])
            for metric in ('ndcg_at_6', 'top1_relevant'):
                dd = (t['Fixed E3'][metric] - t['Fixed E2'][metric])[keep]
                sens.append(dict(left_out_document=alias, group=name, metric=LABEL[metric], n=int(keep.sum()),
                                 mean_gain=float(dd.mean()) if len(dd) else None))
        for d, alias in aliases.items():
            counts.append(dict(document=alias, group=name, n=int((sel & np.array([d in m['gold_docs'] for m in meta])).sum())))
    return sens, counts


def cohen_kappa(a, b):
    """Cohen's kappa; None (undefined) when there are no pairs or expected agreement is 1."""
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[c] * cb[c] for c in set(a) | set(b)) / n ** 2
    return None if pe >= 1 - 1e-12 else (po - pe) / (1 - pe)


def read_human_labels(sheet: Path, mapping_path: Path, data, receipt):
    m = json.loads(mapping_path.read_text(encoding='utf-8'))
    p = []
    if m.get('input_sha256') != receipt['input_sha256']:
        p.append('mapping input_sha256 differs from --input')
    if m.get('roster_sha256') != receipt['roster_sha256']:
        p.append('mapping roster_sha256 differs from the Test roster')
    mapping = m.get('mapping') or {}
    issue_path = mapping_path.parent / ISSUE
    issue = json.loads(issue_path.read_text(encoding='utf-8')) if issue_path.exists() else {}
    if issue.get('mapping_sha256') != sha256(mapping_path.read_bytes()) or issue.get('input_sha256') != receipt['input_sha256']:
        p.append('mapping is not the one recorded when the sheet was issued')
    if m.get('pairs_sha256') != pairs_sha256(mapping, data):
        p.append('label id to question pairing differs from the issued mapping')
    roster = sorted(k for k, v in data['final'].items() if v.get('split') == 'test')
    if sorted(mapping.values()) != roster or len(set(mapping.values())) != len(mapping):
        p.append('mapping does not cover the Test roster exactly once')
    with sheet.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    ids = Counter(r.get('label_id', '').strip() for r in rows)
    if [k for k, n in ids.items() if n > 1]:
        p.append('duplicate label ids in the filled sheet')
    unknown = [k for k in ids if k not in mapping]
    if unknown:
        p.append(f'{len(unknown)} unknown label ids')
    swapped = sum(1 for r in rows if r.get('label_id', '').strip() in mapping and
                  r.get('question') != data['final'].get(mapping[r['label_id'].strip()], {}).get('query'))
    if swapped:
        p.append(f'{swapped} sheet rows whose question is not the one issued for that label id')
    bad = sorted({r.get('intent', '').strip() for r in rows} - set(TAXONOMY) - {''})
    if bad:
        p.append(f'{len(bad)} intent values outside the taxonomy')
    if p:
        raise SystemExit('REFUSED human labels:\n  ' + '\n  '.join(p))
    labels = {mapping[r['label_id'].strip()]: r['intent'].strip() for r in rows if r.get('intent', '').strip()}
    return labels, dict(sheet_rows=len(rows), labelled=len(labels), missing=len(roster) - len(labels),
                        mapping_sha256=sha256(mapping_path.read_bytes()), sheet_sha256=sha256(sheet.read_bytes()))


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('out_dir', type=Path)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--B', type=int, default=10000)
    p.add_argument('--perm', type=int, default=100000)
    p.add_argument('--seed', type=int, default=20261222)
    p.add_argument('--human-labels', type=Path)
    p.add_argument('--mapping', type=Path)
    p.add_argument('--annotator-kind', choices=('human', 'ai'))
    p.add_argument('--annotators', type=int)
    p.add_argument('--blind', choices=('yes', 'no'))
    a = p.parse_args(argv)
    if a.human_labels and not (a.mapping and a.annotator_kind and a.annotators and a.annotators >= 1 and a.blind):
        p.error('--human-labels needs --mapping, --annotator-kind, --annotators (>=1) and --blind')
    rows, data, receipt = check_quality(a.private_dir, a.input)
    qids, t, meta = quality_table(rows)
    eligible = np.array([m['eligible'] for m in meta])
    route = np.array([m['route'] for m in meta])
    reason = np.array([m['reason'] for m in meta])
    e3 = eligible & (route == 'QUALITY')
    e2 = eligible & (route == 'FAST')
    unc = e3 & (reason == 'uncertain_intent')
    rec = e3 & (reason != 'uncertain_intent')
    groups = {'all_eligible': eligible, 'adaptive_E2': e2, 'adaptive_E3': e3,
              'E3_uncertain_intent': unc, 'E3_recognised_rule': rec,
              'E3_complex_rules': e3 & np.isin(reason, sorted(COMPLEX))}
    for r in sorted(set(reason[e3])):
        groups[f'E3_reason:{r}'] = e3 & (reason == r)
    for r in sorted(set(reason[e2])):
        groups[f'E2_reason:{r}'] = e2 & (reason == r)
    total_gain = {m: float((t['Fixed E3'][m] - t['Fixed E2'][m])[e3].sum()) for m in FOCUS}
    out_rows = []
    for i, (name, sel) in enumerate(groups.items()):
        out_rows += describe(name, sel, t, total_gain, a.B, np.random.default_rng([a.seed, 30, i]))
    tests = compare('E3_uncertain_intent', unc, 'E3_recognised_rule', rec, t, a.B, a.perm, a.seed)
    tests += compare('adaptive_E3', e3, 'adaptive_E2', e2, t, a.B, a.perm, a.seed)
    sens, dcounts = doc_sensitivity(groups, meta, t)
    write_csv(a.out_dir / 'rule_subgroups.csv', out_rows, SUBGROUP_COLS)
    write_csv(a.out_dir / 'rule_subgroup_tests.csv', tests, TEST_COLS)
    write_csv(a.out_dir / 'rule_subgroup_doc_sensitivity.csv', sens, DOC_COLS)
    write_csv(a.out_dir / 'rule_subgroup_doc_counts.csv', dcounts, DOC_COUNT_COLS)
    counts = dict(adaptive_E3=int(e3.sum()), uncertain_intent=int(unc.sum()), recognised_rule=int(rec.sum()))
    discrepancy = {k: dict(observed=v, expected_from_v1=EXPECTED[k]) for k, v in counts.items() if v != EXPECTED[k]}
    summary = dict(receipt=receipt, counts=dict(counts, reasons_E3=dict(sorted(Counter(reason[e3]).items()))),
                   expected_from_v1={k: EXPECTED[k] for k in counts}, counts_match_v1=not discrepancy,
                   discrepancy=discrepancy, routing_changed=False, split_kind='router decision reason (descriptive)',
                   caveat=CAVEAT, human_labels=None)

    if a.human_labels:
        labels, cover = read_human_labels(a.human_labels, a.mapping, data, receipt)
        idx = {m['query_id']: i for i, m in enumerate(meta)}
        labelled = np.zeros(len(meta), dtype=bool)
        hum = np.array([''] * len(meta), dtype=object)
        for q, v in labels.items():
            labelled[idx[q]] = True
            hum[idx[q]] = v
        hrows = []
        for i, v in enumerate(sorted(set(hum[labelled]))):
            for j, (prefix, base) in enumerate((('all', eligible), ('adaptive_E3', e3))):
                hrows += describe(f'label:{v}|{prefix}', base & labelled & (hum == v), t, total_gain, a.B,
                                  np.random.default_rng([a.seed, 40, i, j]))
        write_csv(a.out_dir / 'human_intent_subgroups.csv', hrows, SUBGROUP_COLS)
        li = np.flatnonzero(labelled)
        router = [router_label(meta[i]) for i in li]
        annot = [str(hum[i]) for i in li]
        conf = Counter(zip(router, annot))
        write_csv(a.out_dir / 'router_vs_human_intent.csv',
                  [dict(router_label=r, human_intent=h, n=n) for (r, h), n in sorted(conf.items())], CONF_COLS)
        recog = [(r, h) for r, h in zip(router, annot) if r != 'khong_nhan_dien']
        unc_h = Counter(h for r, h in zip(router, annot) if r == 'khong_nhan_dien')
        summary['human_labels'] = dict(
            coverage=dict(cover, labelled_eligible=int((labelled & eligible).sum()),
                          labelled_uncertain_intent=int((labelled & unc).sum()), uncertain_intent_total=int(unc.sum())),
            annotation=dict(annotator_kind=a.annotator_kind, annotators=a.annotators, blind=a.blind == 'yes'),
            taxonomy=list(TAXONOMY),
            agreement_on_recognised=sum(r == h for r, h in recog) / len(recog) if recog else None,
            cohen_kappa_on_recognised=cohen_kappa(*zip(*recog)) if recog else None,
            uncertain_intent_by_label=dict(sorted(unc_h.items())),
            note=('intent labels describe what a question asks; they are not relevance or answer-quality labels. '
                  'The router label is compared, never used as truth.'
                  + ('' if a.annotator_kind == 'human' else ' These labels were made by an AI, not a person.')))
    write_json(a.out_dir / 'rule_subgroups_summary.json', summary)
    for r in out_rows:
        if r['metric'] == 'nDCG@6' and r['group'] in ('adaptive_E3', 'E3_uncertain_intent', 'E3_recognised_rule'):
            print(r['group'], r['n'], round(r.get('mean_gain', float('nan')), 5), round(r.get('share_of_E3_group_gain') or 0, 3))
    print(json.dumps(summary['counts']), 'match v1:', summary['counts_match_v1'])
    if discrepancy:
        print('DISCREPANCY vs v1 (routing not changed):', json.dumps(discrepancy))
    return summary


if __name__ == '__main__':
    main()
