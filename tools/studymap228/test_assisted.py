import unittest
import json
from copy import deepcopy

import assisted as a


def synthetic_only(payload):
    return json.loads(payload)['dataset_digest'] == a.sha('synthetic')


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.build(a.DEV)

    def build(self, split):
        t = 'x😀 y'
        loc = dict(page=1)
        unit = dict(doc_id='d', text=t, text_sha256=a.sha(t), locator=loc)
        record = dict(doc_id='d', canonical_text=t, canonical_text_sha256=a.sha(t),
                      units=[dict(locator=loc, char_start=0, char_end=len(t))])
        chunk = dict(doc_id='d', chunk_id='c', text=t, canonical_char_start=0,
                     canonical_char_end=len(t))
        docs = dict(d=dict(split=split, record=record, units={'u': unit}, chunks=[chunk]))
        origin = dict(kind='ai', answer='synthetic')
        manifest = {str(i): dict(split=a.DEV if i < 78 else a.TEST,
                                 source_id='d' if i < 78 else 'e',
                                 scope=['d'] if i < 78 else ['e'],
                                 scope_complete=True, origin_digest=a.digest(origin))
                    for i in range(228)}
        doc_id = 'd' if split == a.DEV else 'e'
        if split == a.TEST:
            docs = dict(e=docs['d'])
            unit['doc_id'] = record['doc_id'] = chunk['doc_id'] = 'e'
        item = dict(doc_id=doc_id, unit_id='u', start_utf16=1, end_utf16=3, quote='😀')
        final = dict(done=True, skip=False, reviewer_id='person', decision='edit',
                     reason='synthetic', answer='reviewed', review_mode='human_review_of_ai',
                     reviewed_at='2025-01-04T00:00:00Z', evidence=[item])
        self.rows = [dict(id=k, split=split, source_id=doc_id, origin=origin,
                          final=deepcopy(final)) for k, v in manifest.items() if v['split'] == split]
        self.batch = dict(profile=a.PROFILE, split=split, blind=False, rows=self.rows,
                          dataset_digest=a.sha('synthetic'))
        self.receipt = dict(split=split, reviewer_id='person',
                            dataset_digest=a.sha('synthetic'), manifest=a.digest(manifest),
                            documents=a.digest(docs), scope_origin='independent_task',
                            scope_locked_at='2025-01-01T00:00:00Z',
                            locked_at='2025-01-05T00:00:00Z', config_digest=a.digest({'k': 6}))
        self.args = dict(manifest=manifest, documents=docs, receipt=self.receipt,
                         reviewer='person', verifier=synthetic_only)
        self.gate = dict(verifier=synthetic_only, dataset_digest=a.sha('synthetic'))
        dev = dict(split=a.DEV, manifest=a.digest(manifest), dataset_digest=a.sha('synthetic'),
                   locked_at='2025-01-02T00:00:00Z', batch=a.sha('fixture-dev'))
        self.freeze = dict(development_count=78, dev_receipt=dev, dataset_digest=a.sha('synthetic'), manifest=a.digest(manifest),
                           dev_locked='2025-01-02T00:00:00Z', frozen_at='2025-01-03T00:00:00Z',
                           config={'k': 6}, config_digest=self.receipt['config_digest'])

    def run_review(self):
        self.receipt['batch'] = a.digest(self.batch)
        return a.review(self.batch, **self.args)

    def test_exclusions(self):
        self.rows[1]['final'] = None
        self.rows[2]['final']['skip'] = True
        self.rows[3]['final']['decision'] = 'reject'
        self.rows[4]['final']['evidence'] = []
        self.rows[5]['final']['done'] = False
        self.args['manifest']['6']['scope_complete'] = False
        self.receipt['manifest'] = a.digest(self.args['manifest'])
        result = self.run_review()
        self.assertEqual(len(result['accepted']), 72)
        self.assertEqual(result['excluded'], {'1': 'unfinished', '2': 'skipped', '3': 'reject',
                         '4': 'missing_evidence', '5': 'unfinished', '6': 'incomplete_scope'})
        row = result['accepted']['0']
        self.assertEqual(row['qrels'], ['c'])
        self.assertEqual(row['answer'], 'reviewed')
        self.assertEqual(row['spans'][0]['locator']['char_end'], 2)
        self.assertFalse(result['blind'])
        self.assertEqual(result['pre_freeze_exposure'], 'unknown')

    def test_complete_waterfall(self):
        self.build(a.TEST)
        self.args['freeze'] = self.freeze
        self.rows[0]['final']['decision'] = 'reject'
        self.rows[1]['final'] = None
        self.rows[2]['final']['skip'] = True
        self.rows[3]['final']['evidence'] = []
        result = self.run_review()
        expected = sorted(str(i) for i in range(78, 228))
        self.assertEqual(result['cohort']['ids'], expected)
        self.assertEqual(list(result['waterfall']), expected)
        self.assertEqual(result['counts'], dict(accepted=146, rejected=1, unresolved=3))
        self.assertEqual(result['denominator'], 150)
        self.assertEqual(result['waterfall']['78'], dict(state='rejected', reason='reject'))
        self.assertEqual(result['waterfall']['80'], dict(state='unresolved', reason='skipped'))
        self.assertEqual(set(result['retrieval_scope']), set(result['accepted']))
        self.assertEqual(result['cohort']['manifest'], a.digest(self.args['manifest']))
        self.rows.reverse()
        reordered = self.run_review()
        self.assertEqual(result['cohort_digest'], reordered['cohort_digest'])
        self.assertEqual(result['waterfall'], reordered['waterfall'])

    def test_same_size_swap(self):
        self.rows[0]['id'] = '78'
        with self.assertRaises(ValueError):
            self.run_review()
        with self.assertRaises(ValueError):
            a._waterfall({'0', '1'}, a.DEV, self.receipt, {'0': {}}, {'78': 'reject'})

    def test_invalid(self):
        row = self.rows[0]
        final = row['final']
        item = final['evidence'][0]
        for target, key, bad in [
                (row, 'id', '1'), (row, 'split', a.TEST), (row, 'source_id', 'e'),
                (row, 'origin', dict(kind='human')), (final, 'reviewer_id', 'ai'),
                (final, 'review_mode', 'independent'), (final, 'done', 1),
                (final, 'reason', ''), (final, 'decision', 'other'),
                (item, 'end_utf16', 2), (item, 'quote', 'x'), (item, 'doc_id', 'e'),
                (self.batch, 'dataset_digest', 'changed'), (self.receipt, 'split', a.TEST),
                (self.receipt, 'documents', 'changed'), (self.batch, 'blind', True)]:
            with self.subTest(key=key):
                old, target[key] = target[key], bad
                with self.assertRaises(ValueError):
                    self.run_review()
                target[key] = old

    def test_receipt_binding(self):
        self.run_review()
        self.rows[0]['final']['answer'] = 'changed'
        with self.assertRaises(ValueError):
            a.review(self.batch, **self.args)

    def test_loader(self):
        loaded = []
        for ids in (['78'], ['0', '78'], ['unknown']):
            with self.assertRaises(ValueError):
                a.load_candidates(ids, self.args['manifest'], loaded.append, **self.gate)
        self.assertEqual(loaded, [])
        a.load_candidates(['0'], self.args['manifest'], loaded.append, **self.gate)
        self.assertEqual(loaded, ['0'])

    def test_self_attestation(self):
        self.build(a.TEST)
        loaded = []
        self.args['freeze'] = self.freeze
        self.freeze['verified'] = True
        with self.assertRaises(ValueError):
            a.load_candidates(['78'], self.args['manifest'], loaded.append,
                              freeze=self.freeze, **self.gate)
        self.receipt['verified'] = True
        with self.assertRaises(ValueError):
            self.run_review()
        self.assertEqual(loaded, [])

    def test_external_verifier(self):
        self.build(a.TEST)
        self.args['freeze'] = self.freeze
        requests = []
        self.args['verifier'] = lambda msg: requests.append(msg) is None
        self.run_review()
        pinned = requests[0]
        self.args['verifier'] = lambda msg: msg == pinned
        self.freeze['dev_receipt']['batch'] = a.sha('other')
        with self.assertRaises(ValueError):
            self.run_review()
        for verifier in (None, True, lambda msg: 1, lambda msg: False):
            self.args['verifier'] = verifier
            with self.assertRaises(ValueError):
                self.run_review()
            with self.assertRaises(ValueError):
                a.load_candidates(['78'], self.args['manifest'], self.fail, freeze=self.freeze,
                                  verifier=verifier, dataset_digest=a.sha('synthetic'))

    def test_restore(self):
        with self.assertRaises(ValueError):
            a.admit(['0', '78'], self.args['manifest'], 'unknown', **self.gate)
        self.build(a.TEST)
        with self.assertRaises(ValueError):
            self.run_review()
        self.args.update(freeze=self.freeze, history='exposed')
        result = self.run_review()
        self.assertEqual(len(result['accepted']), 150)
        self.assertEqual(result['pre_freeze_exposure'], 'exposed')
        self.freeze['frozen_at'] = '2025-01-04T12:00:00Z'
        with self.assertRaises(ValueError):
            self.run_review()
