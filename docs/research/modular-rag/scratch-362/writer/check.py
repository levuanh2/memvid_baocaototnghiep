import importlib.util, socket, sys, unittest
from pathlib import Path
from unittest.mock import patch
def deny(*args):
    raise AssertionError("network disabled")
socket.socket.connect = deny
root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent/'rev362/BE'))
from app import db
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID
@compiles(UUID, "sqlite")
def uuid_type(*args, **kwargs):
    return "TEXT"
@compiles(JSONB, "sqlite")
def json_type(*args, **kwargs):
    return 'JSON'
spec = importlib.util.spec_from_file_location('slice_repository',root/'BE/app/domains/documents/repository.py')
repo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repo)
doc='00000000-0000-0000-0000-000000000001'
old='00000000-0000-0000-0000-000000000002'
C=repo.DocumentChunk
class Writer(unittest.TestCase):
    def setUp(self):
        self.e=create_engine('sqlite://')
        self.addCleanup(self.e.dispose)
        self.enterContext(patch.object(db,'get_session_factory',return_value=sessionmaker(self.e)))
        with self.e.begin() as c:
            run=c.exec_driver_sql
            run('create table documents(id text primary key,status text)')
            run('insert into documents values (?,?)',(doc.replace('-',''),'processing'))
            run('create table source_head(singleton integer primary key check(singleton=1),lineage text not null,revision bigint not null,phase text not null,active_generation text)')
            run("insert into source_head values(1,'L',7,'READY','G')")
            C.__table__.create(c)
            c.execute(C.__table__.insert().values(id=old,document_id=doc,chunk_index=0,text='A'))
        self.before=self.read()
        self.assertEqual(self.before, ([(1,'L',7,'READY','G')],[(old,doc,0,'A')]))
    def read(self):
        with self.e.connect() as c:
            return c.exec_driver_sql('select * from source_head').all(),c.execute(select(C.id,C.document_id,C.chunk_index,C.text).order_by(C.chunk_index)).all()
    def write(self,rows=None,l='L',r=7):
        return repo.replace_chunks(doc,[{'text':'B'}] if rows is None else rows,expected_lineage=l,expected_revision=r)
    def test_commit_and_replay(self):
        self.assertEqual(self.write(),1)
        head,rows=self.read()
        self.assertEqual(head,[(1,'L',8,'BLOCKED',None)])
        self.assertEqual(len(rows),1)
        self.assertNotEqual(rows[0][0],old)
        self.assertEqual(rows[0][1:],(doc,0,'B'))
        with self.assertRaises(ValueError): self.write()
        self.assertEqual(self.read(),(head,rows))
    def test_empty_is_blocked(self):
        self.assertEqual(self.write([{'text':' '}]),0)
        self.assertEqual(self.read(), ([(1,'L',8,'BLOCKED',None)],[]))
    def test_commit_failure(self):
        with self.assertRaises(IntegrityError):
            self.write([{'text':'B','chunk_index':1},{'text':'C','chunk_index':1}])
        self.assertEqual(self.read(),self.before)
    def test_after_delete_failure(self):
        with self.assertRaises(ValueError): self.write([{'text':'B','chunk_index':'bad'}])
        self.assertEqual(self.read(),self.before)
    def test_token(self):
        for l,r in [('M',7),('L',6),('L',8),(None,7),('L',True),('L',None),('L',2**63-1)]:
            with self.assertRaises(ValueError): self.write(l=l,r=r)
            self.assertEqual(self.read(),self.before)
    def test_fences(self):
        for sql in ["update documents set status='deleted'","delete from documents","update source_head set phase='QUARANTINE'","delete from source_head"]:
            with self.e.begin() as c: c.exec_driver_sql(sql)
            before=self.read()
            with self.assertRaises(ValueError) as err: self.write()
            self.assertIn('source' if 'source_head' in sql else 'document',str(err.exception))
            self.assertEqual(self.read(),before)
if __name__=='__main__': unittest.main(verbosity=2)
