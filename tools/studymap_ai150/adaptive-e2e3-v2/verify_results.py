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
import sys
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

from v2common import CONFIGS, METRICS, read_jsonl, write_json

PRIVATE_FIELDS = ('relevant_ids', 'candidate_ids', 'top6_ids', 'relevance_labels', 'query_id', 'bm25_ids', 'dense_ids',
                  'candidate_scores', 'rerank_scores', 'gold_docs', 'gold_status', 'label_type', 'label_state',
                  'query_words', 'gold_document')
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
        stage_keys = ('routing_ms', 'bm25_ms', 'embedding_ms', 'dense_search_ms', 'fusion_ms', 'reranking_ms', 'total_latency_ms')
        checks['latency_stage_times_finite_nonnegative'] = all(
            x[k] is None or (isinstance(x[k], (int, float)) and math.isfinite(x[k]) and x[k] >= 0) for x in lat for k in stage_keys)
        qrow = lambda x: by[(x['query_id'], x['configuration'])]
        checks['latency_rows_bound_to_quality_rows'] = all(
            x['input_sha256'] == run_lock['input_sha256'] and x['gold_status'] == qrow(x)['gold_status'] and
            x['eligible'] == qrow(x)['eligible'] and x['candidate_ids'] == qrow(x)['candidate_ids'] and
            x['relevant_ids'] == qrow(x)['relevant_ids'] and x['anon_id'] == qrow(x)['anon_id'] for x in lat)
        checks['latency_reps_match_request'] = len(keep) == int(done.get('reps_requested', -1))
        notes['abandoned_repetitions'] = done.get('abandoned_repetitions', [])
    checks['single_run_id'] = len(run_ids) == 1
    lock_digest = hashlib.sha256(json.dumps(run_lock, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:16]
    checks['run_id_derived_from_run_lock'] = run_ids == {lock_digest}
    sessions = [json.loads(l) for l in (a.private_dir / 'sessions.jsonl').read_text().splitlines() if l.strip()] \
        if (a.private_dir / 'sessions.jsonl').exists() else []
    logged = {e['session_id'] for e in sessions if e.get('event') == 'start' and e.get('run_id') == lock_digest}
    used = {r['session_id'] for r in q} | ({x['session_id'] for x in lat} if not a.quality_only else set())
    checks['row_sessions_in_session_log'] = bool(used) and used <= logged
    # releasable tables reconstructed from rows with this file's own code
    res_csv = lambda n: list(csv.DictReader((results / n).open(encoding='utf-8'))) if (results / n).exists() else []
    pq = {r['anon_id']: r for r in res_csv('per_query_quality.csv')}
    short = {'Fixed E2': 'E2', 'Fixed E3': 'E3', 'Adaptive': 'Adaptive'}
    per_ok = len(pq) == 150
    for x in qids:
        rr = pq.get(by[(x, 'Adaptive')]['anon_id'])
        if rr is None:
            per_ok = False
            break
        for cfg in CONFIGS:
            for k in METRICS:
                v, cell = by[(x, cfg)][k], rr[f'{short[cfg]}_{k}']
                per_ok &= (cell == '' if v is None else abs(float(cell) - v) < 1e-9)
        per_ok &= rr['selected_route'] == by[(x, 'Adaptive')]['selected_route']
    checks['per_query_quality_reconstructed'] = bool(per_ok)
    gc = {(r['group'], r['metric']): r for r in res_csv('group_comparison.csv')}
    grp_ok = True
    for g, route in (('route_E2_FAST', 'FAST'), ('route_E3_QUALITY', 'QUALITY')):
        d = [by[(x, 'Fixed E3')]['ndcg_at_6'] - by[(x, 'Fixed E2')]['ndcg_at_6'] for x in elig
             if by[(x, 'Adaptive')]['selected_route'] == route]
        r = gc.get((g, 'nDCG@6'))
        grp_ok &= r is not None and int(r['n']) == len(d) and abs(float(r['mean_delta']) - sum(d) / len(d)) < 1e-9
    checks['route_group_deltas_reconstructed'] = bool(grp_ok)
    bc = {(r['comparison'], r['metric']): r for r in res_csv('bootstrap_ci.csv')}
    b_ok = True
    for x_cfg, y_cfg in (('Fixed E3', 'Fixed E2'), ('Adaptive', 'Fixed E3'), ('Adaptive', 'Fixed E2')):
        d = [by[(x, x_cfg)]['ndcg_at_6'] - by[(x, y_cfg)]['ndcg_at_6'] for x in elig]
        r = bc.get((f'{x_cfg} - {y_cfg}', 'nDCG@6'))
        b_ok &= r is not None and abs(float(r['mean_diff']) - sum(d) / len(d)) < 1e-9 and \
            float(r['ci95_low']) <= float(r['mean_diff']) <= float(r['ci95_high'])
    checks['bootstrap_point_estimates_reconstructed'] = bool(b_ok)
    if not a.quality_only:
        ls = {(r['configuration'], r['group'], r['repetition']): r for r in res_csv('latency_summary.csv')}
        l_ok = True
        for cfg in CONFIGS:
            v = sorted(x['total_latency_ms'] for x in lat if x['configuration'] == cfg)
            r = ls.get((cfg, 'all', 'pooled'))
            n = len(v)
            med = (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2) if n else None
            l_ok &= r is not None and int(r['n']) == n and abs(float(r['mean']) - sum(v) / n) < 1e-6 and \
                abs(float(r['p50']) - med) < 1e-6 and abs(float(r['p95']) - v[math.ceil(.95 * n) - 1]) < 1e-6
        checks['latency_summary_reconstructed'] = bool(l_ok)
        pl = res_csv('per_query_latency.csv')
        priv = {(x['anon_id'], x['configuration'], int(x['repetition_id'])): x for x in lat}
        pub_keys = [(r['anon_id'], r['configuration'], int(float(r['repetition_id']))) for r in pl] if pl else []
        pl_ok = len(pub_keys) == len(set(pub_keys)) == len(priv) and set(pub_keys) == set(priv)
        num = lambda v: None if v == '' else float(v)
        for r, key in zip(pl, pub_keys):
            x = priv.get(key)
            if x is None:
                pl_ok = False
                break
            adaptive_route = by[(x['query_id'], 'Adaptive')]['selected_route']
            pl_ok &= r['selected_route'] == x['selected_route'] and r['execution_order'] == x['execution_order'] and \
                int(r['position_in_order']) == x['position_in_order'] and r['reranker_invoked'] == str(x['reranker_invoked']) and \
                r['adaptive_route'] == adaptive_route and int(float(r['sequence'])) == x['sequence'] and \
                int(float(r['reranker_batch_count'])) == x['reranker_batch_count'] and \
                int(float(r['candidate_count'])) == x['candidate_count'] and r['success'] == str(x['success'])
            for k in ('routing_ms', 'bm25_ms', 'embedding_ms', 'dense_search_ms', 'fusion_ms', 'reranking_ms',
                      'unattributed_ms', 'total_latency_ms'):
                a_, b_ = num(r[k]), x[k]
                pl_ok &= (a_ is None and b_ is None) or (a_ is not None and b_ is not None and abs(a_ - b_) < 1e-6)
        checks['per_query_latency_reconstructed'] = bool(pl_ok)
        # manifest and environment bound to this run
        mpath, epath = a.stage_dir / 'meta' / 'benchmark_manifest.json', a.stage_dir / 'meta' / 'environment.json'
        m_ok = mpath.exists() and epath.exists()
        if m_ok:
            man, env = json.loads(mpath.read_text()), json.loads(epath.read_text())
            m_ok = man.get('run') == run_lock and man.get('input_sha256') == run_lock['input_sha256'] and \
                sorted(man.get('latency_pass', {}).get('complete_repetitions', [])) == sorted(keep) and \
                {e['session_id'] for e in man.get('sessions', [])} == {e['session_id'] for e in sessions} and \
                man.get('synthetic') is False
            fp = run_lock.get('environment', {})
            m_ok &= bool(fp) and all(env.get(k) == v for k, v in fp.items())
        checks['manifest_and_environment_bound_to_run'] = bool(m_ok)

    # release inventory, typed schemas, formats, hashes, text scan
    from release import inventory
    problems, hashes = inventory(a.stage_dir, a.quality_only)
    checks['release_inventory_complete_and_valid'] = not problems
    notes['release_problems'] = problems
    texts = scan_texts(data)
    checks['text_scanner_loaded'] = len(texts) > 100
    leaks = []
    for rel in hashes:
        f = a.stage_dir / rel
        content = file_text(f)
        leaks += [f'{rel}:text' for t in texts if t in content][:3]
        if f.suffix in ('.json', '.xlsx', '.svg'):
            leaks += [f'{rel}:{fld}' for fld in PRIVATE_FIELDS if f'"{fld}"' in content or f'>{fld}<' in content]
    checks['staged_files_free_of_private_text_and_fields'] = not leaks
    notes['png_scope'] = 'PNG checked for format, size and text chunks; pixels are rendered only from fixed labels in make_outputs.py'
    ok = all(checks.values())
    report = dict(ok=ok, release_ready=ok and not a.quality_only, checks=checks, notes=notes, leaks=leaks[:20],
                  file_sha256=hashes if ok else {}, run_id=lock_digest,
                  scope='descriptive and exploratory: 5 documents, AI labels, Test set already seen in v1')
    write_json(a.private_dir / 'verification.json', report)
    print(json.dumps(report, indent=1))
    return report


if __name__ == '__main__':
    raise SystemExit(0 if main()['ok'] else 1)
