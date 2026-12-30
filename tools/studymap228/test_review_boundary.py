"""Synthetic only. In-memory COR-03 boundary, no QA, run status or runner import.

Runner reference 4d4ac5e54f3dd8f0fdf4f936c3b6165be12b5675, lines 226–229.
Never substitute inline gold IDs for missing representation qrels here.
"""
from copy import deepcopy
import json
import unittest
from unittest.mock import Mock

import assisted as a
from evaluation.metrics import RETRIEVAL_METRIC_VERSION, retrieval_metrics
import test_assisted


# Fixed before review. Neither selected sources nor the cohort come from gold.
COHORT = ('0', '1')
SCOPE = ('other', 'd')
INDEX = {11: 'd', 22: 'other', 33: 'outside'}
VERSION = 'unique-credit-original-ranks-v2'


def fixture(evidence_doc='d', *, coverage=True):
    f = test_assisted.Synthetic()
    f.build(a.DEV)
    docs = f.args['documents']
    for cid, doc_id in INDEX.items():
        doc = docs[doc_id] = deepcopy(docs['d'])
        for obj in (doc['record'], doc['units']['u'], doc['chunks'][0]):
            obj['doc_id'] = doc_id
        doc['chunks'][0]['chunk_id'] = str(cid)
    if not coverage:
        docs['d']['chunks'].clear()
    for key in COHORT:
        f.args['manifest'][key]['scope'] = list(SCOPE)
    for row in f.rows:
        if row['id'] not in COHORT:
            row['final'] = None
        else:
            row['final']['evidence'][0]['doc_id'] = evidence_doc
            row['gold_evidence_chunk_ids'] = [33]  # Decoy, never a fallback.
    f.receipt.update(batch=a.digest(f.batch), documents=a.digest(docs),
                     manifest=a.digest(f.args['manifest']))
    expected = dict(profile=a.PROFILE, operation='review', split=a.DEV, reviewer='person',
                    dataset_digest=a.sha('synthetic'), history='unknown', freeze=None,
                    manifest=f.receipt['manifest'], documents=f.receipt['documents'],
                    batch=f.receipt['batch'], receipt=deepcopy(f.receipt))
    # Fixture-only independent snapshot. This supplies no real custody credentials.
    f.args['verifier'] = lambda payload: json.loads(payload) == expected
    return f


def paired_fixture(f, retrieve):
    reviewed = a.review(f.batch, **f.args)
    if set(reviewed['accepted']) != set(COHORT):
        raise ValueError('unpaired cohort')
    gold = {}
    for key in COHORT:
        if tuple(reviewed['retrieval_scope'][key]) != SCOPE:
            raise ValueError('scope mismatch')
        ids = reviewed['accepted'][key].get('qrels')
        allowed = {str(cid) for cid, doc in INDEX.items() if doc in SCOPE}
        if not ids or not set(ids) <= allowed:
            raise ValueError('missing or invalid representation qrels')
        gold[key] = set(map(int, ids))

    # The sole callback argument contains immutable IDs and authorized sources.
    # This checks the data interface, not isolation from hostile Python code.
    try:
        rows = retrieve(tuple((key, SCOPE) for key in COHORT))
    except TimeoutError:
        raise TimeoutError('fixture retrieval timed out') from None
    except Exception:
        raise RuntimeError('fixture retrieval failed') from None
    if type(rows) is not list or len(rows) != len(COHORT):
        raise ValueError('missing or extra row')
    ranked = {}
    for row in rows:
        if type(row) is not dict or set(row) != {'id', 'ranked'}:
            raise ValueError('malformed or failed row')
        key, hits = row['id'], row['ranked']
        if key not in COHORT or key in ranked or type(hits) is not list:
            raise ValueError('unpaired row')
        if any(type(cid) is not int or INDEX.get(cid) not in SCOPE for cid in hits):
            raise ValueError('outside scope')
        ranked[key] = hits
    return {'fixture_only': True, 'metric_version': VERSION,
            'metrics': {k: retrieval_metrics(ranked[k], gold[k], 6, metric_version=VERSION)
                        for k in COHORT}}


def fake_rows():
    return [dict(id='1', ranked=[22] * 6 + [11]), dict(id='0', ranked=[22, 22, 11])]


class ReviewBoundary(unittest.TestCase):
    def test_same_request_when_gold_changes(self):
        self.assertEqual(RETRIEVAL_METRIC_VERSION, VERSION)
        retrieve = Mock(return_value=fake_rows())
        first = paired_fixture(fixture(), retrieve)
        self.assertTrue(first['fixture_only'])
        self.assertEqual(first['metrics']['0']['mrr'], 1 / 3)
        self.assertEqual(first['metrics']['1']['recall@6'], 0)
        second = paired_fixture(fixture('other'), retrieve)
        self.assertEqual(second['metrics']['0']['recall@6'], 1)
        self.assertEqual(second['metrics']['0']['ndcg@6'], 1)
        self.assertEqual(second['metrics']['1']['mrr'], 1)
        self.assertEqual(retrieve.call_count, 2)
        for args, kwargs in retrieve.call_args_list:
            self.assertEqual(args, ((('0', ('other', 'd')), ('1', ('other', 'd'))),))
            self.assertEqual(kwargs, {})

    def test_rebinding_or_scope_miss_stops_before_retrieval(self):
        changed = fixture()
        changed.rows[0]['final']['answer'] = 'changed'
        changed.receipt['batch'] = a.digest(changed.batch)
        for f in (changed, fixture('outside')):
            retrieve = Mock()
            with self.assertRaises(ValueError):
                paired_fixture(f, retrieve)
            retrieve.assert_not_called()

    def test_no_inline_fallback(self):
        f = fixture(coverage=False)
        review = a.review(f.batch, **f.args)
        self.assertEqual(review['excluded']['0'], 'unmapped_evidence')
        retrieve = Mock()
        with self.assertRaisesRegex(ValueError, 'unpaired cohort'):
            paired_fixture(f, retrieve)
        retrieve.assert_not_called()

    def test_pairing_and_scope(self):
        one, two = fake_rows()
        for rows in ([one], [one, one], [one, dict(two, id='3')],
                     [one, dict(two, error='timeout')], [one, dict(two, ranked=[33])],
                     [one, dict(two, ranked=[999])], None):
            with self.assertRaises(ValueError):
                paired_fixture(fixture(), Mock(return_value=rows))

    def test_adapter_failures(self):
        for error in (TimeoutError, RuntimeError):
            with self.assertRaises(error) as caught:
                paired_fixture(fixture(), Mock(side_effect=error('sensitive')))
            self.assertNotIn('sensitive', str(caught.exception))
