"""These tests do not execute PostgreSQL or count as acceptance."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
FILE=HERE/"acceptance.py"
spec=importlib.util.spec_from_file_location("acceptance", FILE)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class Offline(unittest.TestCase):
    def invoke(self,*args):
        return subprocess.run([sys.executable,"-I","-B",str(FILE),*args],
            capture_output=True,text=True,timeout=10,env={"PGSERVICE":"forbidden","PGHOST":"ignored.invalid"})

    def test_not_run(self):
        with tempfile.TemporaryDirectory() as folder:
            result=self.invoke("--pg-bin",folder)
            self.assertEqual(result.returncode,2)
            r=json.loads(result.stdout)
            self.assertEqual(r["status"],"NOT RUN")
            self.assertEqual(r["cleanup"],"not created")
            self.assertEqual(r["missing"],list(m.TOOLS))
            self.assertEqual(set(r["checks"].values()),{"NOT RUN"})
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_no_dsn_or_existing_cluster_options(self):
        for extra in ["--dsn","--host","--data-dir","--socket","--database"]:
            r=self.invoke("--pg-bin","/nonexistent",extra,"ignored")
            self.assertEqual(r.returncode,2)
            self.assertIn("unrecognized arguments",r.stderr)

    def test_no_relative_or_implicit_binary_directory(self):
        self.assertEqual(self.invoke().returncode,2)
        self.assertEqual(self.invoke("--pg-bin",".").returncode,2)

    def test_cleanup_on_exception(self):
        result=m.receipt()
        with tempfile.TemporaryDirectory() as tmp:
            sentinel=Path(tmp)/"unrelated"
            sentinel.write_text("untouched")
            with self.assertRaisesRegex(RuntimeError,"deliberate"):
                with m.Lab(Path("/nonexistent"),None,result).private() as lab:
                    self.assertEqual(lab.root.stat().st_mode & 0o777,0o700)
                    self.assertFalse(set(lab.env)&{"PGSERVICE","PGHOST","PGDATABASE","PGPASSWORD","PGPORT","PGUSER"})
                    (lab.root/"link").symlink_to(sentinel)
                    raise RuntimeError("deliberate")
            self.assertFalse(lab.root.exists())
            self.assertEqual(sentinel.read_text(),"untouched")
            self.assertEqual(result["cleanup"],"removed")

    def test_failure_exit_and_incomplete_checks(self):
        def deliberate(lab):
            raise RuntimeError("deliberate")
        for callback in (deliberate, lambda lab: None):
            result, code = m.run_lab(m.Lab(Path("/nonexistent"),None,m.receipt()),callback)
            self.assertEqual(code,1)
            self.assertEqual(result["status"],"FAIL")
            self.assertEqual(result["cleanup"],"removed")
            self.assertNotIn("PASS",result["checks"].values())

    def test_fails_without_assert_statements(self):
        with self.assertRaises(RuntimeError):m.require(False,"synthetic")

    def test_exact_source_positive_and_empty(self):
        for expected in (m.INITIAL, m.SECOND, m.THIRD, m.EMPTY, m.REPLACEMENT, m.FINAL):
            with self.subTest(expected=expected):
                head = ("line", 3, "READY", "bundle", len(expected[0]), len(expected[1]))
                self.assertEqual(m.checked_head(head + expected, expected), head)

    def test_equal_counts_do_not_prove_source_identity(self):
        head = ("line", 3, "READY", "bundle", 2, 2)
        expected = ([1, 2], [[10, 1, "third"], [11, 2, "replacement"]])
        self.assertEqual(m.checked_head(head + expected, expected), head)
        cases = {
            "document ID": ([1, 3], expected[1]),
            "chunk ID": ([1, 2], [[10, 1, "third"], [12, 2, "replacement"]]),
            "parent IDs swapped": ([1, 2], [[10, 2, "third"], [11, 1, "replacement"]]),
            "text": ([1, 2], [[10, 1, "third"], [11, 2, "replacement two"]]),
            "text swapped": ([1, 2], [[10, 1, "replacement"], [11, 2, "third"]]),
        }
        for label, actual in cases.items():
            with self.subTest(label=label):
                self.assertEqual(tuple(map(len, actual)), head[4:])
                with self.assertRaisesRegex(RuntimeError, "IDs"):
                    m.checked_head(head + actual, expected)

    def test_rollback_and_restore_reject_wrong_fixture(self):
        head = ("line", 3, "READY", "bundle", 1, 1)
        for actual, expected in ((m.SECOND, m.INITIAL), (m.SECOND, m.THIRD),
                                 (m.THIRD, m.FINAL), (m.REPLACEMENT, m.FINAL)):
            with self.subTest(actual=actual, expected=expected):
                with self.assertRaises(RuntimeError):
                    m.checked_head(head + actual, expected)
        with self.assertRaisesRegex(RuntimeError, "count"):
            m.checked_head(head + m.EMPTY, m.EMPTY)
        with self.assertRaisesRegex(RuntimeError, "missing"):
            m.checked_head(None, m.EMPTY)

    def test_mock_checks_independent(self):
        state=("line",3,"READY","bundle",1,1)
        test=lambda p,line,own,e:m.permits(state,p,line,owned=own,epoch=e,captured="1")
        self.assertTrue(test(state,"line",True,"1"))
        for p,line,own,e in [(state,None,True,"1"),(state,"line",False,"1"),
                            (state,"line",True,None),(state,"line",True,"2"),
                            (("old",)+state[1:],"line",True,"1")]:
            self.assertFalse(test(p,line,own,e))

if __name__=="__main__":unittest.main(verbosity=2)
