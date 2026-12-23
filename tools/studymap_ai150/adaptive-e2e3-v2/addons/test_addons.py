"""Tests for the addons on fabricated rows (never results). Needs an integ checkout like test_v2."""
import csv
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


@unittest.skipIf(test_v2.ROOT is None, 'no integ checkout for the policy')
class AddonsTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(test_v2.ROOT / 'BE'))
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_subgroups_sheet_and_human_labels(self):
        import make_intent_sheet
        import rule_subgroups
        inp = test_v2.synthetic(self.tmp)
        priv = test_v2.fake_run(self.tmp, inp)
        out = self.tmp / 'out'
        rule_subgroups.main([str(priv), str(out), '--B', '500', '--perm', '500'])
        rows = list(csv.DictReader((out / 'rule_subgroups.csv').open()))
        groups = {r['group'] for r in rows}
        self.assertTrue({'adaptive_E3', 'E3_uncertain_intent', 'E3_recognised_rule'} <= groups)
        n = {r['group']: int(r['n']) for r in rows if r['metric'] == 'nDCG@6'}
        self.assertEqual(n['E3_uncertain_intent'] + n['E3_recognised_rule'], n['adaptive_E3'])
        shares = sum(float(r['share_of_E3_group_gain']) for r in rows if r['metric'] == 'nDCG@6'
                     and r['group'] in ('E3_uncertain_intent', 'E3_recognised_rule') and r['share_of_E3_group_gain'])
        self.assertAlmostEqual(shares, 1.0, places=6)
        sheet_dir = self.tmp / 'sheet'
        make_intent_sheet.main([str(inp), str(sheet_dir)])
        with (sheet_dir / 'intent_labeling_sheet.csv').open(encoding='utf-8-sig') as f:
            sheet = list(csv.DictReader(f))
        self.assertEqual(len(sheet), 150)
        self.assertEqual(list(sheet[0]), ['label_id', 'question', 'intent', 'note'])  # nothing about routes or scores
        rng = random.Random(0)
        cats = [c for c, _ in make_intent_sheet.CATEGORIES]
        filled = self.tmp / 'filled.csv'
        with filled.open('w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, ['label_id', 'question', 'intent', 'note'])
            w.writeheader()
            for r in sheet:
                w.writerow(dict(r, intent=rng.choice(cats)))
        rule_subgroups.main([str(priv), str(out), '--B', '300', '--perm', '300', '--human-labels', str(filled),
                             '--mapping', str(sheet_dir / 'intent_label_mapping_only.json')])
        summary = json.loads((out / 'rule_subgroups_summary.json').read_text())
        self.assertEqual(summary['human_labels']['labelled'], 150)
        self.assertTrue((out / 'router_vs_human_intent.csv').exists())

    def test_inspect_fields(self):
        import inspect_input_fields as ins
        data = json.loads(test_v2.synthetic(self.tmp).read_text())
        self.assertEqual(ins.inspect(data)['verdict'], 'no independent intent label found')
        for i, v in enumerate(data['final'].values()):
            v['primary'] = f'doc{i % 5}'
            v['qtype'] = ['how', 'what', 'why'][i % 3]
        rep = ins.inspect(data)
        self.assertEqual(rep['candidate_intent_fields'], ['qtype'])
        self.assertEqual(rep['fields']['primary']['role'], 'document id, not an intent label')
        self.assertNotIn('value_counts', rep['fields']['query'])


if __name__ == '__main__':
    unittest.main()
