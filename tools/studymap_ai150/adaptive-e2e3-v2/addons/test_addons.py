"""Tests for the addons on fabricated rows (never results). Needs an integ checkout like test_v2."""
import csv
import hashlib
import json
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import test_v2  # noqa: E402


def rewrite(path, rows):
    with path.open('w') as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')


def csv_rows(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def read(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


@unittest.skipIf(test_v2.ROOT is None, 'no integ checkout for the policy')
class AddonsTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(test_v2.ROOT / 'BE'))
        self.tmp = Path(tempfile.mkdtemp())
        self.inp = test_v2.synthetic(self.tmp)
        self.priv = test_v2.fake_run(self.tmp, self.inp)
        # Fabricated metadata so both router-reason subgroups are nonempty, and five documents.
        q = read(self.priv / 'quality.jsonl')
        quality = sorted({r['query_id'] for r in q if r['configuration'] == 'Adaptive' and r['eligible']
                          and r['selected_route'] == 'QUALITY'})
        self.uncertain = set(quality[::2])
        for r in q:
            r['gold_docs'] = [f'doc{int(hashlib.md5(r["query_id"].encode()).hexdigest(), 16) % 5}'] if r['eligible'] else []
            if r['configuration'] == 'Adaptive' and r['query_id'] in self.uncertain:
                r['decision_reason'] = 'uncertain_intent'
        rewrite(self.priv / 'quality.jsonl', q)
        import rule_subgroups
        lock = json.loads((self.priv / 'run_lock.json').read_text())
        (self.priv / 'verification.json').write_text(json.dumps(dict(ok=True, release_ready=False,
                                                                     run_id=rule_subgroups.lock_digest(lock))))
        self.out = self.tmp / 'out'

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_sub(self, *extra, out=None):
        import rule_subgroups
        return rule_subgroups.main([str(self.priv), str(out or self.out), '--input', str(self.inp),
                                    '--B', '300', '--perm', '300', *extra])

    def test_split_matches_independent_oracle(self):
        summary = self.run_sub()
        q = read(self.priv / 'quality.jsonl')
        by = {(r['query_id'], r['configuration']): r for r in q}
        groups = {'E3_uncertain_intent': [], 'E3_recognised_rule': []}
        for (qid, cfg), r in by.items():
            if cfg == 'Adaptive' and r['eligible'] and r['selected_route'] == 'QUALITY':
                name = 'E3_uncertain_intent' if r['decision_reason'] == 'uncertain_intent' else 'E3_recognised_rule'
                groups[name].append(qid)
        self.assertTrue(groups['E3_uncertain_intent'] and groups['E3_recognised_rule'])
        rows = {(r['group'], r['metric']): r for r in csv_rows(self.out / 'rule_subgroups.csv')}
        for metric, label in (('ndcg_at_6', 'nDCG@6'), ('top1_relevant', 'Top-1')):
            total = sum(by[(x, 'Fixed E3')][metric] - by[(x, 'Fixed E2')][metric] for g in groups.values() for x in g)
            means = {}
            for name, ids in groups.items():
                gains = [by[(x, 'Fixed E3')][metric] - by[(x, 'Fixed E2')][metric] for x in ids]
                r = rows[(name, label)]
                self.assertEqual(int(r['n']), len(ids))
                self.assertAlmostEqual(float(r['mean_gain']), sum(gains) / len(gains), places=9)
                self.assertEqual(int(r['improved']), sum(g > 1e-12 for g in gains))
                self.assertEqual(int(r['worsened']), sum(g < -1e-12 for g in gains))
                self.assertEqual(int(r['unchanged']), sum(abs(g) <= 1e-12 for g in gains))
                if total:
                    self.assertAlmostEqual(float(r['share_of_E3_group_gain']), sum(gains) / total, places=9)
                if metric == 'top1_relevant':
                    self.assertEqual(int(r['E3_count']), sum(by[(x, 'Fixed E3')][metric] for x in ids))
                    self.assertAlmostEqual(float(r['E2_rate']), sum(by[(x, 'Fixed E2')][metric] for x in ids) / len(ids))
                means[name] = sum(gains) / len(gains)
            test = next(t for t in csv_rows(self.out / 'rule_subgroup_tests.csv')
                        if t['comparison'] == 'E3_uncertain_intent - E3_recognised_rule' and t['metric'] == label)
            self.assertAlmostEqual(float(test['diff_in_mean_gain']),
                                   means['E3_uncertain_intent'] - means['E3_recognised_rule'], places=9)
        self.assertEqual(summary['counts']['uncertain_intent'], len(groups['E3_uncertain_intent']))
        self.assertIs(summary['routing_changed'], False)
        self.assertEqual(summary['receipt']['rows'], 450)
        if not summary['counts_match_v1']:
            self.assertTrue(summary['discrepancy'])
        sens = csv_rows(self.out / 'rule_subgroup_doc_sensitivity.csv')
        self.assertEqual({r['left_out_document'] for r in sens}, {'D1', 'D2', 'D3', 'D4', 'D5', 'none'})

    def test_refuses_incomplete_or_unbound_quality(self):
        q = read(self.priv / 'quality.jsonl')
        cases = {
            'duplicate_and_missing': [r for r in q if r['query_id'] != q[0]['query_id']] + [q[5], q[5]],
            'wrong_run_id': [dict(r, run_id='0' * 16) if i == 7 else r for i, r in enumerate(q)],
            'foreign_input_sha': [dict(r, input_sha256='f' * 64) if i == 3 else r for i, r in enumerate(q)],
            'nan_metric': [dict(r, ndcg_at_6=float('nan')) if r['eligible'] and i < 9 else r for i, r in enumerate(q)],
        }
        for name, rows in cases.items():
            with self.subTest(name):
                rewrite(self.priv / 'quality.jsonl', rows)
                with self.assertRaises(SystemExit):
                    self.run_sub()
        rewrite(self.priv / 'quality.jsonl', q)
        (self.priv / 'verification.json').unlink()
        with self.assertRaises(SystemExit):
            self.run_sub()

    def test_human_labels_bound_and_controlled(self):
        import make_intent_sheet
        import rule_subgroups
        sheet_dir = self.tmp / 'sheet'
        make_intent_sheet.main([str(self.inp), str(sheet_dir)])
        mapping = sheet_dir / 'intent_label_mapping.json'
        with (sheet_dir / 'intent_labeling_sheet.csv').open(encoding='utf-8-sig') as f:
            sheet = list(csv.DictReader(f))
        self.assertEqual(len(sheet), 150)
        self.assertEqual(list(sheet[0]), ['label_id', 'question', 'intent', 'note'])  # nothing about routes or scores
        cats = [c for c, _ in make_intent_sheet.CATEGORIES]
        rng = random.Random(0)

        def fill(rows, name):
            path = self.tmp / name
            with path.open('w', newline='', encoding='utf-8') as f:
                w = csv.DictWriter(f, ['label_id', 'question', 'intent', 'note'])
                w.writeheader()
                w.writerows(rows)
            return path
        meta = ['--annotator-kind', 'human', '--annotators', '1', '--blind', 'yes']
        part = fill([dict(r, intent=rng.choice(cats) if i < 100 else '') for i, r in enumerate(sheet)], 'part.csv')
        s = self.run_sub('--human-labels', str(part), '--mapping', str(mapping), *meta)['human_labels']
        self.assertEqual((s['coverage']['labelled'], s['coverage']['missing']), (100, 50))
        self.assertEqual(s['annotation'], dict(annotator_kind='human', annotators=1, blind=True))
        bad = {
            'duplicate': fill([dict(r, intent=cats[0]) for r in sheet] + [dict(sheet[0], intent=cats[1])], 'dup.csv'),
            'unknown_id': fill([dict(r, intent=cats[0]) for r in sheet] + [dict(sheet[0], label_id='L999')], 'unk.csv'),
            'off_taxonomy': fill([dict(r, intent='why') for r in sheet], 'tax.csv'),
        }
        for name, path in bad.items():
            with self.subTest(name), self.assertRaises(SystemExit):
                self.run_sub('--human-labels', str(path), '--mapping', str(mapping), *meta)
        m = json.loads(mapping.read_text())
        other = self.tmp / 'other_mapping.json'
        other.write_text(json.dumps(dict(m, input_sha256='0' * 64)))
        with self.assertRaises(SystemExit):
            self.run_sub('--human-labels', str(part), '--mapping', str(other), *meta)
        with self.assertRaises(SystemExit):  # annotation status is required
            self.run_sub('--human-labels', str(part), '--mapping', str(mapping))
        self.assertIsNone(rule_subgroups.cohen_kappa(['a', 'a'], ['a', 'a']))
        self.assertIsNone(rule_subgroups.cohen_kappa([], []))
        self.assertAlmostEqual(rule_subgroups.cohen_kappa(['a', 'b'], ['a', 'b']), 1.0)

    def test_inspect_never_claims_independent_labels(self):
        import inspect_input_fields as ins
        data = json.loads(self.inp.read_text())
        rep = ins.inspect(data)
        self.assertEqual(rep['verdict'], 'no candidate intent field found')
        for i, v in enumerate(data['final'].values()):
            v['primary'] = f'doc{i % 5}'
            v['some_flag'] = i % 2
            v['reviewer_id'] = 'ChatGPT'
        rep = ins.inspect(data)
        self.assertEqual(rep['candidate_intent_fields'], ['some_flag'])
        self.assertIs(rep['independent_intent_label_verified'], False)
        self.assertNotIn('present', rep['verdict'])
        self.assertEqual(rep['fields']['primary']['role'], 'document id, not an intent label')
        self.assertEqual(rep['fields']['reviewer_id']['role'], 'annotation provenance, not an intent label')
        self.assertNotIn('value_counts', rep['fields']['query'])

    def test_release_check_exact_set_and_receipt(self):
        import check_release
        import inspect_input_fields as ins
        self.run_sub()
        r = ins.inspect(json.loads(self.inp.read_text()))
        (self.out / 'input_fields_summary.json').write_text(json.dumps(dict(
            input_sha256=hashlib.sha256(self.inp.read_bytes()).hexdigest(), test_rows=r['test_rows'],
            field_names=sorted(r['fields']), candidate_intent_fields=r['candidate_intent_fields'], verdict=r['verdict'],
            independent_intent_label_verified=False, primary_role=None)))
        args = [str(self.inp), str(self.out), '--mode', 'no-human', '--private', str(self.priv)]
        self.assertTrue(check_release.main(args))
        self.assertTrue((self.out / 'addons_receipt.json').exists())
        self.assertTrue(check_release.main(args))  # unchanged files pass against the receipt
        empty = self.tmp / 'empty'
        empty.mkdir()
        self.assertFalse(check_release.main([str(self.inp), str(empty), '--mode', 'no-human']))
        stale = self.out / 'router_vs_human_intent.csv'
        stale.write_text('router_label,human_intent,n\nx,y,1\n')
        self.assertFalse(check_release.main(args))
        stale.unlink()
        with (self.out / 'rule_subgroups.csv').open('a') as f:
            f.write('\n')
        self.assertFalse(check_release.main(args))


if __name__ == '__main__':
    unittest.main()
