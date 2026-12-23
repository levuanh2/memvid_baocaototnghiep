"""Consistency and release checks for v2. Fails closed: any missing piece makes `ok` false.

Independent parts (own code, not the runner's): metric recomputation from top-6 and relevant ids,
summary means, the route of every row recomputed from the pinned question-only policy on the input
text, the closed-form finite-population mean and variance of the random baseline, the full latency grid.
Reproducibility part (same code as the analysis): the random-routing draw re-run from its seed.
Release part: every staged file (results, figures, metadata) is checked against the release schema
and scanned for query text, document text and private fields.

Usage: python verify_results.py PRIVATE_DIR STAGE_DIR --input INPUT_JSON --policy-root INTEG_CHECKOUT [--quality-only]
STAGE_DIR holds results/, figures/ and meta/ as written by run_all.sh before publication.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

from v2common import CONFIGS, METRICS, RELEASE_SCHEMA, read_jsonl, write_json

PRIVATE_FIELDS = ('relevant_ids', 'candidate_ids', 'top6_ids', 'relevance_labels', 'query_id', 'bm25_ids', 'dense_ids',
                  'candidate_scores', 'rerank_scores', 'gold_docs', 'gold_status', 'label_type', 'label_state',
                  'query_words', 'gold_document')
META_FILES = {'benchmark_manifest.json', 'environment.json'}
LABELS = {'recall_at_6': 'Recall@6', 'precision_at_6': 'Precision@6', 'mrr_at_6': 'MRR@6', 'ndcg_at_6': 'nDCG@6',
          'hit_at_6': 'Hit@6', 'top1_relevant': 'Top-1'}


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


def finite_population(gains, n_draw):
    """Exact mean and variance of the sum of a uniform n-subset drawn without replacement."""
    g = np.asarray(gains, dtype=float)
    N = len(g)
    mu = g.mean()
    s2 = ((g - mu) ** 2).mean()
    return n_draw * mu, n_draw * (N - n_draw) / (N - 1) * s2


def scan_texts(data):
    texts = [v['query'] for v in data['final'].values() if len(v.get('query', '')) >= 12]
    for d in data['documents']:
        words = d['text'].split()
        texts += [' '.join(words[i:i + 8]) for i in range(0, len(words), 40) if len(words[i:i + 8]) == 8]
    return [t for t in texts if t.strip()]


def file_text(path: Path):
    if path.suffix == '.xlsx':
        with zipfile.ZipFile(path) as z:
            return '\n'.join(z.read(n).decode('utf-8', 'replace') for n in z.namelist() if n.endswith('.xml'))
    if path.suffix == '.png':
        return path.read_bytes().decode('latin-1')  # catches text chunks; rendered pixels hold no copied text
    return path.read_text(encoding='utf-8')


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('stage_dir', type=Path)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--policy-root', type=Path, required=True)
    p.add_argument('--quality-only', action='store_true', help='interim check before the latency pass; never for release')
    a = p.parse_args(argv)
    checks, notes = {}, {}
    results = a.stage_dir / 'results'
    data = json.loads(a.input.read_text(encoding='utf-8'))
    final = data['final']
    run_lock = json.loads((a.private_dir / 'run_lock.json').read_text())
    checks['input_sha256_matches_run'] = hashlib.sha256(a.input.read_bytes()).hexdigest() == run_lock['input_sha256']

    q = read_jsonl(a.private_dir / 'quality.jsonl')
    run_ids = {r['run_id'] for r in q}
    checks['quality_rows_450'] = len(q) == 450
    checks['quality_no_duplicate_keys'] = bool(q) and max(Counter(r['key'] for r in q).values()) == 1
    qids = {r['query_id'] for r in q}
    checks['queries_150_all_test'] = len(qids) == 150 and all(final[x]['split'] == 'test' for x in qids)
    elig = {r['query_id'] for r in q if r['eligible']}
    checks['eligible_123'] = len(elig) == 123
    checks['eligible_only_answerable_or_partial'] = all(final[x]['status'] in ('answerable', 'partially_answerable') for x in elig)
    checks['status_matches_input_every_row'] = all(r['gold_status'] == final[r['query_id']]['status'] for r in q)
    checks['input_sha_on_every_row'] = all(r['input_sha256'] == run_lock['input_sha256'] for r in q)
    checks['all_quality_rows_success'] = all(r['success'] for r in q)

    def finite(r):
        return all(isinstance(r[k], (int, float)) and math.isfinite(r[k])
                   for k in ('total_latency_ms', 'bm25_ms', 'embedding_ms', 'dense_search_ms', 'fusion_ms'))
    checks['quality_values_finite'] = all(finite(r) for r in q)
    bad = 0
    for r in q:
        if r['eligible']:
            m = own_metrics(r['top6_ids'], r['relevant_ids'])
            bad += any(abs(m[k] - r[k]) > 1e-12 for k in METRICS)
        else:
            bad += any(r[k] is not None for k in METRICS) or bool(r['relevant_ids'])
    checks['metrics_recomputed_independently'] = bad == 0
    by = {(r['query_id'], r['configuration']): r for r in q}
    have_grid = all((x, c) in by for x in qids for c in CONFIGS)
    checks['quality_exact_grid'] = have_grid and len(by) == len(q)
    if not have_grid:
        report = dict(ok=False, checks=checks, notes=dict(error='quality grid incomplete'))
        write_json(a.private_dir / 'verification.json', report)
        return report
    checks['same_candidate_pool_all_configs'] = all(
        by[(x, 'Fixed E2')]['candidate_ids'] == by[(x, 'Fixed E3')]['candidate_ids'] == by[(x, 'Adaptive')]['candidate_ids'] for x in qids)
    checks['adaptive_equals_chosen_branch'] = all(
        by[(x, 'Adaptive')]['top6_ids'] == by[(x, 'Fixed E2' if by[(x, 'Adaptive')]['selected_route'] == 'FAST' else 'Fixed E3')]['top6_ids']
        for x in qids)
    # route recomputed from the pinned policy and the question text only
    sys.path[:0] = [str(a.policy_root / 'BE')]
    from app.domains.retrieval.adaptive_profile import POLICY_VERSION, choose_profile
    recomputed = {x: choose_profile(final[x]['query'], source_count=None) for x in qids}
    checks['policy_version_v1'] = POLICY_VERSION == 'adaptive-e2e3-v1'
    checks['route_recomputed_from_question_text'] = all(
        by[(x, 'Adaptive')]['selected_route'] == recomputed[x].profile and by[(x, 'Adaptive')]['decision_reason'] == recomputed[x].reason
        for x in qids)
    checks['reranker_really_ran'] = sum(r['reranker_invoked'] for r in q) > 0 and \
        all((r['reranking_ms'] or 0) > 1.0 for r in q if r['reranker_invoked'])
    checks['embedding_really_ran'] = all((r['embedding_ms'] or 0) > 0.5 for r in q)
    checks['not_synthetic'] = not any(r['synthetic'] for r in q) and not run_lock['synthetic']
    qd = json.loads((a.private_dir / 'quality_done.json').read_text())
    checks['v1_equivalence_objects_built_once'] = qd.get('equivalence_builds') == {'bm25': 1, 'dense': 1, 'rerank': 1}

    summary = {r['configuration']: r for r in csv.DictReader((results / 'benchmark_summary.csv').open(encoding='utf-8'))}
    mism = 0
    for cfg in CONFIGS:
        for k in METRICS:
            vals = [by[(x, cfg)][k] for x in sorted(elig)]
            v = sum(vals) if k == 'top1_relevant' else sum(vals) / len(vals)
            mism += abs(v - float(summary[cfg][k])) > 1e-9
    checks['summary_recomputed_from_rows'] = mism == 0

    # random baseline: closed form (independent) and seed re-run (reproducibility only)
    sim = {(r['design'], r['metric']): r for r in csv.DictReader((results / 'random_baseline_summary.csv').open(encoding='utf-8'))}
    order = sorted(qids, key=lambda x: by[(x, 'Adaptive')]['anon_id'])
    eligible = np.array([x in elig for x in order])
    n_fast = sum(by[(x, 'Adaptive')]['selected_route'] == 'FAST' for x in qids)
    n_fast_e = sum(by[(x, 'Adaptive')]['selected_route'] == 'FAST' for x in elig)
    closed = {}
    for metric, lab in LABELS.items():
        m2 = np.array([by[(x, 'Fixed E2')][metric] or 0.0 for x in order])
        m3 = np.array([by[(x, 'Fixed E3')][metric] or 0.0 for x in order])
        scale = 1 if metric == 'top1_relevant' else 1 / eligible.sum()
        base = m3[eligible].sum()
        for design, gains, n_draw in (('uniform150', np.where(eligible, m3 - m2, 0.0), n_fast),
                                      ('stratified', (m3 - m2)[eligible], n_fast_e)):
            r = sim[(design, lab)]
            mean_sum, var_sum = finite_population(gains, n_draw)
            exp_mean, exp_sd = (base - mean_sum) * scale, math.sqrt(var_sum) * scale
            tol = 5 * exp_sd / math.sqrt(int(r['B'])) + 1e-12
            ok = abs(float(r['sim_mean']) - exp_mean) <= tol and abs(float(r['theory_expectation']) - exp_mean) <= 1e-9
            ok &= (exp_sd == 0 and float(r['sim_sd']) == 0) or (exp_sd > 0 and abs(float(r['sim_sd']) / exp_sd - 1) < 0.02)
            closed[f'{design}:{lab}'] = bool(ok)
    checks['random_baseline_matches_closed_form'] = all(closed.values())
    notes['closed_form'] = closed
    from simulate_random_routing import simulate
    r = sim[('uniform150', 'nDCG@6')]
    m2 = np.array([by[(x, 'Fixed E2')]['ndcg_at_6'] or 0.0 for x in order])
    m3 = np.array([by[(x, 'Fixed E3')]['ndcg_at_6'] or 0.0 for x in order])
    vals = simulate(m2, m3, eligible, n_fast, int(r['B']),
                    np.random.default_rng([int(r['seed']), METRICS.index('ndcg_at_6'), 0])) / eligible.sum()
    checks['random_simulation_reproducible_from_seed'] = abs(float(vals.mean()) - float(r['sim_mean'])) < 1e-9

    # latency grid
    if a.quality_only:
        notes['latency'] = 'skipped by --quality-only; not a release check'
    else:
        done = json.loads((a.private_dir / 'latency_done.json').read_text())
        keep = set(done['complete_repetitions'])
        lat_all = [x for x in read_jsonl(a.private_dir / 'latency.jsonl') if x['phase'] == 'latency']
        lat = [x for x in lat_all if x['repetition_id'] in keep]
        run_ids |= {x['run_id'] for x in lat_all}
        checks['latency_complete_reps_at_least_5'] = len(keep) >= 5
        checks['latency_rows_at_least_2250'] = len(lat) >= 2250
        checks['latency_exact_grid'] = Counter((x['query_id'], x['configuration'], x['repetition_id']) for x in lat) == \
            Counter({(qq, c, rep): 1 for qq in qids for c in CONFIGS for rep in keep})
        checks['latency_one_session_per_rep'] = all(len({x['session_id'] for x in lat if x['repetition_id'] == rep}) == 1 for rep in keep)
        checks['latency_all_success'] = all(x['success'] for x in lat)
        checks['latency_values_finite'] = all(finite(x) for x in lat)
        orders = Counter(x['execution_order'] for x in lat if x['position_in_order'] == 1)
        checks['execution_orders_balanced'] = len(orders) == 6 and max(orders.values()) - min(orders.values()) <= len(keep)
        checks['latency_rank_equals_quality'] = all(x['top6_ids'] == by[(x['query_id'], x['configuration'])]['top6_ids'] for x in lat)
        checks['latency_route_equals_quality'] = all(x['selected_route'] == by[(x['query_id'], x['configuration'])]['selected_route'] for x in lat)
        checks['stage_times_not_double_counted'] = all(x['unattributed_ms'] >= -1e-6 for x in lat)
        notes['abandoned_repetitions'] = done.get('abandoned_repetitions', [])
    checks['single_run_id'] = len(run_ids) == 1

    # release: allowlist, schema and text scan over every staged file
    texts = scan_texts(data)
    checks['text_scanner_loaded'] = len(texts) > 100
    leaks, unknown, extra_cols = [], [], []
    staged = [f for f in sorted(a.stage_dir.rglob('*')) if f.is_file()]
    for f in staged:
        rel = f.relative_to(a.stage_dir)
        top = rel.parts[0]
        if top == 'results':
            if f.name not in RELEASE_SCHEMA:
                unknown.append(str(rel))
            elif f.suffix == '.csv':
                with f.open(encoding='utf-8') as fh:
                    head = next(csv.reader(fh), [])
                extra_cols += [f'{rel}:{c}' for c in head if c not in RELEASE_SCHEMA[f.name]]
        elif top == 'figures':
            if f.suffix not in ('.svg', '.png') or not re.fullmatch(r'fig\d_[a-z0-9_]+', f.stem):
                unknown.append(str(rel))
        elif top == 'meta':
            if f.name not in META_FILES:
                unknown.append(str(rel))
        else:
            unknown.append(str(rel))
        content = file_text(f)
        leaks += [f'{rel}:text' for t in texts if t in content][:3]
        if f.suffix in ('.json', '.xlsx', '.md', '.svg'):
            leaks += [f'{rel}:{fld}' for fld in PRIVATE_FIELDS if f'"{fld}"' in content or f'>{fld}<' in content]
    checks['staged_files_in_release_allowlist'] = not unknown
    checks['staged_columns_in_release_schema'] = not extra_cols
    checks['staged_files_free_of_private_text_and_fields'] = not leaks
    if not a.quality_only:
        checks['figures_present_8'] = len([f for f in staged if f.parent.name == 'figures' and f.suffix == '.svg']) >= 8
    ok = all(checks.values())
    report = dict(ok=ok, release_ready=ok and not a.quality_only, checks=checks, notes=notes,
                  unknown_files=unknown[:20], extra_columns=extra_cols[:20], leaks=leaks[:20],
                  scope='descriptive and exploratory: 5 documents, AI labels, Test set already seen in v1')
    write_json(a.private_dir / 'verification.json', report)
    print(json.dumps(report, indent=1))
    return report


if __name__ == '__main__':
    raise SystemExit(0 if main()['ok'] else 1)
