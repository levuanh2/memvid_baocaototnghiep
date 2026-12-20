import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import benchmark as b
from stages import rrf, stage
from report import validate
from neural import PINS


class Contracts(unittest.TestCase):
    def test_quote_and_overlap(self):
        docs={'a':' '.join(['x']*89+['😀','abc'])}
        corpus=b.chunks(docs)
        row=dict(status='answerable',decision='approve',done=True,skip=False,
                 spans=[dict(doc='a',start=178,end=184,text='😀 abc')])
        self.assertEqual(b.map_row(row,docs,corpus),('eligible',[1,2]))
        row['spans'][0]['text']='missing'
        self.assertEqual(b.map_row(row,docs,corpus),('unmapped',[]))
        row['spans']=[]
        self.assertEqual(b.map_row(row,docs,corpus),('missing_evidence',[]))
        row['status']='ambiguous'
        self.assertEqual(b.map_row(row,docs,corpus),('other_status',[]))

    def test_bm25_and_rrf(self):
        search=b.bm25(['blue','red','blue'])
        self.assertEqual(search('blue blue'),[1,3])
        self.assertEqual(search('green'),[])
        self.assertEqual(rrf([1,2],[2,1]),[1,2])
        self.assertEqual(rrf([1,2],[3,2])[0],2)

    def test_shared_pool_no_labels(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            locked={'k':6}
            b.store(path/'E2.json',dict(arm='E2',lock=b.digest(locked),
                    rows={'x':dict(pool=[1,2],ms=1,scores={'private':True})}))
            with patch('neural.reranker',return_value=lambda q,ids:list(reversed(ids))):
                call,prior=stage('E3',['a','b'],path,locked,{'x':'query'})
                self.assertEqual(prior,{'x':{'pool':[1,2],'ms':1}})
                self.assertEqual(call('query',prior['x']['pool']),[2,1])
            with self.assertRaises(ValueError):
                stage('E3',[],path,locked,{'y':'query'})

    def test_reject_missing_rows_and_unsupported(self):
        lock=dict(queries=1)
        with self.assertRaises(ValueError):
            validate(dict(arm='E0',lock=b.digest(lock),rows={}), 'E0',lock,{'x':('eligible',[1])})
        with self.assertRaises(ValueError):
            stage('E7',[],None,None,None)

    def test_pins(self):
        self.assertTrue(all(len(d)==64 for d in PINS.values()))
        self.assertEqual(len(PINS),14)
