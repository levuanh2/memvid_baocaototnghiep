import unittest
from unittest.mock import patch
from extended import bind, crag, nodes_for


class PolicyTests(unittest.TestCase):
    def test_grading(self):
        p=bind()
        self.assertEqual(p.grade_documents('alpha beta',['alpha']),'correct')
        self.assertEqual(p.grade_documents('alpha beta',['gamma']),'wrong')
        self.assertEqual(p.grade_documents('aa bb cc dd ee',['aa']),'ambiguous')

    def test_memory_routing(self):
        p=bind()
        self.assertEqual(p.memory_route_decision('main_points',1,'tóm tắt')[0],'memory')
        self.assertEqual(p.memory_route_decision('fact',1,'abc')[0],'hybrid')
        self.assertEqual(p.memory_route_decision('overview',1,'nội dung về xyz')[0],'hybrid')

    def test_grouping(self):
        with patch('extended.local_completion',return_value='fixture summary'):
            catalog,nodes=nodes_for({'test':'a b','second':'c'},None)
        self.assertEqual(len(nodes),4)
        self.assertEqual(set(catalog),{'1','2'})
        self.assertEqual(nodes[0]['chunk_refs'],[1])
        self.assertEqual(nodes[2]['chunk_refs'],[2])

    def test_no_rewrite_when_correct(self):
        prior={'0':dict(rank=[1],ms=2)}
        with patch('extended.verified_llama',side_effect=AssertionError):
            r=crag({'0':'alpha'},prior,['alpha beta'],None)
        self.assertEqual(r['0']['grade'],'correct')
        self.assertEqual(r['0']['rewrites'],0)
        self.assertNotIn('text',r['0'])
