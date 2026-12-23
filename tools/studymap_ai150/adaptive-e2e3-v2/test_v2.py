"""Unit tests for the v2 tooling on fabricated rows. These numbers are test fixtures, never results.

The pipeline tests need a checkout of integ/modular-rag for the policy (POLICY_ROOT, or /home/claude/integ);
they are skipped when none is found.
"""
import hashlib
import itertools
import json
import math
import os
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
sys.path[:0] = [str(HERE), str(TOOL)]

import v2common as c  # noqa: E402
import adaptive_run_v2 as runner  # noqa: E402

CONFIGS = c.CONFIGS
PERMS = list(itertools.permutations(CONFIGS))


def policy_root():
    for cand in (os.environ.get('POLICY_ROOT'), '/home/claude/integ'):
        if cand and (Path(cand) / 'BE/app/domains/retrieval/adaptive_profile.py').exists():
            return Path(cand)
    return None


ROOT = policy_root()


def load_policy():
    if str(ROOT / 'BE') not in sys.path:
        sys.path.insert(0, str(ROOT / 'BE'))
    from app.domains.retrieval.adaptive_profile import choose_profile
    return choose_profile


def synthetic(tmp, seed_shuffle=None):
    import make_synthetic_input
    path = tmp / f'syn{seed_shuffle or 0}.json'
    make_synthetic_input.main(path)
    if seed_shuffle is not None:  # same questions, labels moved around
        data = json.loads(path.read_text())
        test = [k for k, v in data['final'].items() if v['split'] == 'test']
        labels = [(data['final'][k]['status'], data['final'][k]['spans']) for k in test]
        random.Random(seed_shuffle).shuffle(labels)
        for k, (st, sp) in zip(test, labels):
            data['final'][k]['status'], data['final'][k]['spans'] = st, sp
        path.write_text(json.dumps(data, ensure_ascii=False))
    return path


def fake_run(tmp, input_path, reps=5, partial_rep_from_other_session=False):
    """Rows shaped like the runner's, with routes from the real policy and labels from benchmark.prepare."""
    import benchmark
    from evaluation.metrics import retrieval_metrics
    choose = load_policy()
    raw = input_path.read_bytes()
    benchmark.INPUT = hashlib.sha256(raw).hexdigest()
    lock, queries, labels, corpus = benchmark.prepare(input_path)
    data = json.loads(raw)
    rng = random.Random(1)
    priv = tmp / 'private'
    priv.mkdir()
    run_lock = dict(input_sha256=lock['input_sha256'], synthetic=False, seed=1, warmup=0, sources={},
                    environment=dict(python='3.12-test', threads=dict(onnxruntime_intra_op=6, torch=6, faiss_omp=1)))
    run_id = runner.digest(run_lock)[:16]
    rows = {'quality': [], 'latency': []}
    for i, k in enumerate(queries):
        state, gold = labels[k]
        eligible = state == 'eligible'
        d = choose(queries[k], source_count=None)
        pool = rng.sample(range(1, 40), 20)
        if gold and gold[0] not in pool:
            pool[rng.randint(0, 9)] = gold[0]
        top2 = pool[:6]
        top3 = sorted(pool, key=lambda x: (x not in gold, pool.index(x)))[:6] if rng.random() < .7 else top2
        for phase, rep_list in (('quality', [0]), ('latency', list(range(1, reps + 1)))):
            for rep in rep_list:
                perm = PERMS[(i + rep) % 6]
                for cfg in CONFIGS:
                    route = 'FAST' if cfg == 'Fixed E2' or (cfg == 'Adaptive' and d.profile == 'FAST') else 'QUALITY'
                    top = top2 if route == 'FAST' else top3
                    s = dict.fromkeys(c.METRICS)
                    if eligible:
                        m = retrieval_metrics(top, set(gold), 6)
                        s = dict(recall_at_6=m['recall@6'], precision_at_6=m['precision@6'], mrr_at_6=m['mrr'],
                                 ndcg_at_6=m['ndcg@6'], hit_at_6=int(m['mrr'] > 0), top1_relevant=int(m['mrr'] == 1))
                    rerank = route == 'QUALITY'
                    st = dict(routing_ms=.05 if cfg == 'Adaptive' else None, bm25_ms=1.0 + rng.random(),
                              embedding_ms=60 + 30 * rng.random(), dense_search_ms=.1, fusion_ms=.02,
                              reranking_ms=(4000 + 3000 * rng.random()) if rerank else None, unattributed_ms=.01)
                    rows[phase].append(dict(
                        run_id=run_id, session_id='s1', synthetic=False, phase=phase, repetition_id=rep, query_id=k,
                        anon_id=f'q{i + 1:03d}', configuration=cfg, key=f'{phase}|{rep}|{k}|{cfg}',
                        execution_order='>'.join(perm), position_in_order=perm.index(cfg) + 1, sequence=i,
                        eligible=eligible, label_state=state, query_words=len(queries[k].split()),
                        gold_status=data['final'][k]['status'], label_type=None, input_sha256=lock['input_sha256'],
                        relevant_ids=gold, relevance_labels={}, gold_docs=['synthetic-doc-1'] if gold else [],
                        policy_intent=d.intent, policy_route=d.profile, policy_reason=d.reason,
                        detected_intent=d.intent if cfg == 'Adaptive' else None,
                        decision_reason=d.reason if cfg == 'Adaptive' else 'fixed_configuration',
                        selected_route=route, success=True, error_type=None, query_status='ok', candidate_ids=pool,
                        candidate_scores=[0.0] * 20, top6_ids=top, candidate_count=20, reranker_invoked=rerank,
                        reranker_batch_count=4 if rerank else 0, total_latency_ms=sum(v for v in st.values() if v),
                        **st, **s))
    if partial_rep_from_other_session:
        rows['latency'] += [dict(r, repetition_id=99, key=r['key'].replace('|1|', '|99|'), session_id='old')
                            for r in rows['latency'][:30]]
    for phase in rows:
        with (priv / f'{phase}.jsonl').open('w') as f:
            for r in rows[phase]:
                f.write(json.dumps(r) + '\n')
    (priv / 'run_lock.json').write_text(json.dumps(run_lock))
    (priv / 'input_lock.json').write_text(json.dumps(lock))
    (priv / 'environment.json').write_text(json.dumps(dict(run_lock['environment'], packages={})))
    with (priv / 'sessions.jsonl').open('w') as f:
        for sid in ('s1', 'old'):
            f.write(json.dumps(dict(session_id=sid, run_id=run_id, event='start', phase='all')) + '\n')
    (priv / 'quality_done.json').write_text(json.dumps(dict(equivalence_builds={'bm25': 1, 'dense': 1, 'rerank': 1})))
    (priv / 'latency_done.json').write_text(json.dumps(dict(
        complete_repetitions=list(range(1, reps + 1)), reps_requested=reps,
        abandoned_repetitions=[99] if partial_rep_from_other_session else [])))
    return priv


class StatsTest(unittest.TestCase):
    def test_mcnemar(self):
        self.assertAlmostEqual(c.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(c.mcnemar_exact(10, 0), 2 * 0.5 ** 10)
        self.assertAlmostEqual(c.mcnemar_exact(3, 3), 1.0)

    def test_holm(self):
        self.assertEqual([round(x, 6) for x in c.holm([0.01, 0.04, 0.03])], [0.03, 0.06, 0.06])

    def test_nearest_rank(self):
        self.assertEqual(c.nearest_rank(np.arange(1, 151, dtype=float), .95), 143.0)

    def test_sign_flip_zero(self):
        self.assertEqual(c.sign_flip_test(np.zeros(10), 1000, np.random.default_rng(0))[0], 1.0)

    def test_finite_population_matches_simulation(self):
        import simulate_random_routing as s
        from verify_results import finite_population
        rng = np.random.default_rng(3)
        m2, m3 = rng.random(150), rng.random(150)
        elig = np.arange(150) < 123
        sums = s.simulate(m2, m3, elig, 30, 40000, np.random.default_rng(4))
        mu, var = finite_population(np.where(elig, m3 - m2, 0.0), 30)
        self.assertLess(abs(sums.mean() - (m3[elig].sum() - mu)), 5 * math.sqrt(var / 40000))
        self.assertLess(abs(sums.std(ddof=1) / math.sqrt(var) - 1), 0.02)


class RunnerHelpersTest(unittest.TestCase):
    def test_once_builds_each_object_once(self):
        calls = []
        once = runner.Once()
        for _ in range(150):
            once.get('dense', lambda: calls.append(1) or 'index')
        self.assertEqual(len(calls), 1)
        self.assertEqual(once.builds['dense'], 1)

    def test_latency_plan_abandons_partial_rep_from_old_session(self):
        rows = {}
        for rep, sess, n in ((1, 'a', 6), (2, 'a', 3)):
            for i in range(n):
                rows[f'{rep}|{i}'] = dict(repetition_id=rep, session_id=sess)
        todo, complete, abandoned = runner.latency_plan(rows, 5, 2, 'b')
        self.assertEqual(complete, [1])
        self.assertEqual(abandoned, [2])
        self.assertEqual(todo, [3, 4, 5, 6])

    def test_latency_plan_rejects_partial_rep_in_current_session(self):
        with self.assertRaises(ValueError):
            runner.latency_plan({'x': dict(repetition_id=1, session_id='b')}, 5, 2, 'b')


def standin_figures(fig_dir):
    """Valid but fabricated figure files (no matplotlib here): 1200x900 PNG and an SVG with a label."""
    import struct
    import zlib
    import release
    fig_dir.mkdir(parents=True, exist_ok=True)
    w, h = 1200, 900
    raw = b''.join(b'\x00' + b'\xff' * w for _ in range(h))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0)) + \
        chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')
    for name in release.FIGURES:
        (fig_dir / f'{name}.png').write_bytes(png)
        (fig_dir / f'{name}.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>test</text></svg>')


@unittest.skipIf(ROOT is None, 'no integ checkout for the policy')
class PipelineTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / 'BE'))
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_routes_do_not_depend_on_labels(self):
        import benchmark
        choose = load_policy()
        routes = []
        for shuffle in (None, 11, 12):
            p = synthetic(self.tmp, shuffle)
            benchmark.INPUT = hashlib.sha256(p.read_bytes()).hexdigest()
            _, queries, _, _ = benchmark.prepare(p)
            routes.append({k: (d.profile, d.reason) for k, d in runner.policy_decisions(queries, choose).items()})
        self.assertEqual(routes[0], routes[1])
        self.assertEqual(routes[0], routes[2])

    def run_all(self, priv, stage, inp, quality_only=False):
        import analyze_paired_results, simulate_random_routing, bootstrap_analysis, analyze_latency, verify_results
        res = stage / 'results'
        analyze_paired_results.main(priv, res)
        simulate_random_routing.main([str(priv), str(res), '--B', '20000'])
        bootstrap_analysis.main([str(priv), str(res), '--B', '2000', '--perm', '2000'])
        if not quality_only:
            analyze_latency.main([str(priv), str(res), '--B', '500'])
        args = [str(priv), str(stage), '--input', str(inp), '--policy-root', str(ROOT)]
        return verify_results.main(args + (['--quality-only'] if quality_only else []))

    def test_quality_only_is_not_release_ready(self):
        inp = synthetic(self.tmp)
        priv = fake_run(self.tmp, inp)
        rep = self.run_all(priv, self.tmp / 'stage', inp, quality_only=True)
        self.assertTrue(rep['ok'], rep)
        self.assertFalse(rep['release_ready'])

    def full_stage(self, **kw):
        import export_manifest
        import make_outputs
        inp = synthetic(self.tmp)
        priv = fake_run(self.tmp, inp, **kw)
        stage = self.tmp / 'stage'
        self.run_all(priv, stage, inp, quality_only=True)
        import analyze_latency
        analyze_latency.main([str(priv), str(stage / 'results'), '--B', '500'])
        a, b = make_outputs.rd(stage / 'results' / 'v1_vs_v2_quality.csv'), make_outputs.rd(stage / 'results' / 'v1_vs_v2_latency.csv')
        c.write_csv(stage / 'results' / 'v1_vs_v2.csv', a + b)
        make_outputs.workbook(stage / 'results', stage / 'results' / 'BANG_SO_LIEU_BAI_BAO.xlsx')
        standin_figures(stage / 'figures')
        export_manifest.main(priv, stage / 'results', stage / 'meta')
        return inp, priv, stage

    def verify(self, inp, priv, stage):
        import verify_results
        return verify_results.main([str(priv), str(stage), '--input', str(inp), '--policy-root', str(ROOT)])

    def test_complete_fabricated_release_passes_and_publishes_exact_files(self):
        import release
        inp, priv, stage = self.full_stage(partial_rep_from_other_session=True)
        rep = self.verify(inp, priv, stage)
        self.assertTrue(rep['release_ready'], {k: v for k, v in rep['checks'].items() if not v} or rep['notes'])
        dest = self.tmp / 'dest'
        (dest / 'results').mkdir(parents=True)
        release.publish(priv / 'verification.json', stage, dest)
        self.assertEqual(len(list((dest / 'figures').iterdir())), 16)
        before = sorted(p.name for p in dest.rglob('*'))
        release.publish(priv / 'verification.json', stage, dest)  # same release again: no-op
        self.assertEqual(sorted(p.name for p in dest.rglob('*')), before)
        # a stale file stops the publish before anything is written
        fresh = self.tmp / 'dest2'
        (fresh / 'results').mkdir(parents=True)
        (fresh / 'results' / 'old.csv').write_text('x')
        with self.assertRaises(SystemExit):
            release.publish(priv / 'verification.json', stage, fresh)
        self.assertEqual(sorted(p.name for p in fresh.rglob('*')), ['old.csv', 'results'])

    def test_interrupted_publish_has_no_receipt_and_retry_completes(self):
        import os as _os
        import release
        from unittest import mock
        inp, priv, stage = self.full_stage()
        self.assertTrue(self.verify(inp, priv, stage)['release_ready'])
        dest = self.tmp / 'dest'
        real = _os.replace
        calls = {'n': 0}

        def flaky(a, b):
            calls['n'] += 1
            if calls['n'] == 2:
                raise OSError('injected')
            return real(a, b)
        with mock.patch.object(_os, 'replace', flaky):
            with self.assertRaises(OSError):
                release.publish(priv / 'verification.json', stage, dest)
        self.assertFalse((dest / 'results' / 'verification.json').exists())
        self.assertTrue(release.check_published(dest))  # not a publication
        release.publish(priv / 'verification.json', stage, dest)  # retry
        self.assertEqual(release.check_published(dest), [])
        self.assertFalse(list(dest.rglob('*.publishing')))

    def edit_latency_csv(self, stage, fn):
        import csv as _csv
        p = stage / 'results' / 'per_query_latency.csv'
        rows = list(_csv.DictReader(p.open()))
        fields = list(rows[0])
        rows = fn(rows)
        with p.open('w', newline='') as f:
            w = _csv.DictWriter(f, fields)
            w.writeheader()
            w.writerows(rows)

    def test_per_query_latency_identity_and_fields_checked(self):
        cases = {
            'changed_id': lambda rows: [dict(rows[0], anon_id='q999')] + rows[1:],
            'duplicate_key': lambda rows: [rows[1]] + rows[1:],
            'changed_sequence': lambda rows: [dict(rows[0], sequence='9999')] + rows[1:],
            'changed_adaptive_route': lambda rows: [dict(rows[0], adaptive_route='FAST' if rows[0]['adaptive_route'] == 'QUALITY' else 'QUALITY')] + rows[1:],
            'balanced_timing': lambda rows: [dict(rows[0], total_latency_ms=str(float(rows[0]['total_latency_ms']) + 5)),
                                             dict(rows[1], total_latency_ms=str(float(rows[1]['total_latency_ms']) - 5))] + rows[2:],
        }
        for name, fn in cases.items():
            with self.subTest(name):
                inp, priv, stage = self.full_stage()
                self.edit_latency_csv(stage, fn)
                rep = self.verify(inp, priv, stage)
                self.assertFalse(rep['checks']['per_query_latency_reconstructed'], name)
                shutil.rmtree(self.tmp)
                self.tmp.mkdir()

    def test_missing_required_column_is_refused(self):
        import release
        p = self.tmp / 'latency_ci.csv'
        p.write_text('quantity,estimate\nE2 mean,1.0\n')
        self.assertTrue(any(x.startswith('missing column') for x in release.check_csv(p)))
        p.write_text(','.join(c.RELEASE_SCHEMA['latency_ci.csv']) + '\n' + ','.join(['E2 mean', 'abc'] + ['1'] * 7) + '\n')
        self.assertTrue(any('not a number' in x for x in release.check_csv(p)))

    def test_placeholder_svgs_only_fail(self):
        inp, priv, stage = self.full_stage()
        for p in list((stage / 'figures').glob('*.png')) + [stage / 'results' / 'BANG_SO_LIEU_BAI_BAO.xlsx', stage / 'meta' / 'environment.json']:
            p.unlink()
        rep = self.verify(inp, priv, stage)
        self.assertFalse(rep['release_ready'])
        self.assertFalse(rep['checks']['release_inventory_complete_and_valid'])

    def test_missing_table_fails(self):
        inp, priv, stage = self.full_stage()
        (stage / 'results' / 'per_query_latency.csv').unlink()
        rep = self.verify(inp, priv, stage)
        self.assertFalse(rep['ok'])
        self.assertFalse(rep['checks']['per_query_latency_reconstructed'])

    def test_latency_row_with_foreign_input_sha_fails(self):
        inp, priv, stage = self.full_stage()
        lines = (priv / 'latency.jsonl').read_text().splitlines()
        row = json.loads(lines[5])
        row['input_sha256'] = '0' * 64
        lines[5] = json.dumps(row)
        (priv / 'latency.jsonl').write_text('\n'.join(lines) + '\n')
        rep = self.verify(inp, priv, stage)
        self.assertFalse(rep['checks']['latency_rows_bound_to_quality_rows'])

    def test_unknown_file_and_tampered_table_fail(self):
        inp, priv, stage = self.full_stage()
        (stage / 'results' / 'notes.txt').write_text('x')
        p = stage / 'results' / 'latency_summary.csv'
        p.write_text(p.read_text().replace(',all,pooled,', ',all,pooled,9', 1))
        rep = self.verify(inp, priv, stage)
        self.assertFalse(rep['checks']['release_inventory_complete_and_valid'])
        self.assertFalse(rep['checks']['latency_summary_reconstructed'])

if __name__ == '__main__':
    unittest.main()
