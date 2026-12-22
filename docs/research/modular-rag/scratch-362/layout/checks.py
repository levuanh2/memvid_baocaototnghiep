"""Run from private scratch. All data generated in this process."""
import sys,os,tempfile,unittest,threading
from pathlib import Path
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).parent))
from compare import stage,layout as f,gc,HERE
from contextlib import closing

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work=tempfile.TemporaryDirectory(dir=HERE)
        os.environ.update(DATA_DIR=cls.work.name,INDEX_DIR=cls.work.name+'/index',
                          SKIP_MODEL_LOAD='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
                          MEMVID_DISABLE_LC_DEFAULTS='1')
        path=Path(cls.work.name)/'blob'
        _,cls.a=stage(path,64,1)
        gc.publish(path,cls.a)
        _,cls.b=stage(path,64,2)
        _,cls.c=stage(path,64,3)

    @classmethod
    def tearDownClass(cls):cls.work.cleanup()

    def setUp(self):
        work=tempfile.TemporaryDirectory(dir=self.work.name)
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)/"test"
        f.init(self.root,self.a.parent)
        f.publish(self.root,self.a)

    def read(self):
        with f.pin(self.root) as h:return f.load(h)

    def test_pinned_old_handle(self):
        with f.pin(self.root) as h:
            f.publish(self.root,self.b)
            self.assertEqual(f.load(h),self.a.bundle)
            self.assertEqual(self.read(),self.b.bundle)

    def test_block_before_commit(self):
        def stop():
            self.assertEqual(self.read(),self.a.bundle)
            raise InterruptedError()
        with self.assertRaises(InterruptedError):f.publish(self.root,self.b,stop)
        self.assertEqual(self.read(),self.a.bundle)

    def test_race(self):
        barrier=threading.Barrier(2,timeout=5)
        def run(stage):
            try:return f.publish(self.root,stage,barrier.wait)
            except gc.Conflict:return None
        with ThreadPoolExecutor(2) as ex:results=list(ex.map(run,(self.b,self.c)))
        self.assertEqual(results.count(None),1)
        self.assertIn(self.read().generation,results)

    def test_mixed_candidate(self):
        mixed=replace(self.b,bundle=replace(self.b.bundle,metadata=self.a.bundle.metadata))
        with self.assertRaises(gc.PublicationError):f.publish(self.root,mixed)
        self.assertEqual(self.read(),self.a.bundle)

    def test_missing(self):
        (self.root/self.a.bundle.generation/'index.json').rename(self.root/'withheld')
        with self.assertRaises(gc.PublicationError):self.read()

    def test_same_size_corruption(self):
        p=self.root/self.a.bundle.generation/'index.json'
        p.chmod(0o600)
        p.write_bytes(b' '*len(self.a.bundle.metadata))
        p.chmod(0o400)
        with f.pin(self.root) as h:
            with self.assertRaises(gc.PublicationError):f.verify(h)
            with self.assertRaises(gc.PublicationError):f.load(h)

    def test_stale(self):
        f.publish(self.root,self.b)
        with self.assertRaises(gc.Conflict):f.publish(self.root,self.c)
        self.assertEqual(self.read(),self.b.bundle)

    def test_unknown(self):
        with closing(f.connect(self.root)) as db:db.execute("UPDATE current SET descriptor=NULL")
        with self.assertRaises((gc.PublicationError,TypeError)):self.read()

if __name__=='__main__':unittest.main(verbosity=2)

