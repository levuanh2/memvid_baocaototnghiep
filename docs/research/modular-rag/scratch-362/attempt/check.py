import ast, hashlib, os, subprocess, sys, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
sys.path.insert(0,str(Path(__file__).resolve().parent))
from contract import Authority,Coordinator,Refused,replace

target="e4932a1d9d9d8c19d3ab51389f7a96476a694f02"
local="8fb3043fe0344661b7a251c86e7644dc7ac5431a"
ref=sys.argv[2] if len(sys.argv)==3 else target
if ref not in (local,target): raise ValueError("unexpected revision")
src=subprocess.check_output(["git","--no-lazy-fetch","-C",sys.argv[1],"show",
                             ref+":BE/app/graphs/ingest_graph.py"],
                            env=dict(os.environ,GIT_ALLOW_PROTOCOL="",GIT_NO_LAZY_FETCH="1"))
digest=hashlib.sha256(src).hexdigest()
if digest!="f5c1fc8f2709b8115482531a4bbf657d8c7039a686626c080fa178e2678b6e2e":
    raise ValueError("graph changed, re-review required")
print(ref,digest,flush=True)
nodes=[n for n in ast.walk(ast.parse(src)) if isinstance(n,ast.FunctionDef)
       and n.name in ("_persist_sections_and_chunks","_route_err_or_continue","error_handler_node")]
if len(nodes)!=3: raise ValueError("graph functions")
code=compile(ast.Module(nodes,type_ignores=[]),"ingest_graph.py","exec")

class Stage:
    def __init__(self,fail=None):
        self.fail=fail
        self.calls=[]
        self.rows=()
        self.count=None
        self.events=[]
    def write(self,name):
        self.calls.append(name)
        if self.fail==name: raise RuntimeError("fixture failure")
    def replace_sections(self,doc,items):
        self.write("sections")
        self.parent=doc
        return {"key":"section"}
    def replace_chunks(self,doc,items):
        self.write("chunks")
        self.rows=tuple((doc,i["section_id"],i["chunk_index"],i["text"]) for i in items)
        return 0 if self.fail=="short" else len(items)
    def set_counts(self,doc,**kw):
        self.write("counts")
        self.count=(doc,kw["chunk_count"])
    def complete(self,doc):
        return self.parent==doc and self.rows==((doc,"section",0,"synthetic"),) and self.count==(doc,1)
    def graph(self):
        deps={"app.clients.llm_factory":NS(embedding_identity=lambda:{}),
              "app.domains.documents":NS(repository=self),
              "app.domains.documents.sections":NS(build_sections=lambda h:([{}],["key"]))}
        env=dict(__builtins__=dict(vars(__import__("builtins")),__import__=lambda name,*a:deps[name]),
                 print=lambda *a:None,log_node_event=lambda *a:None,
                 _set_job=lambda job,**kw:self.events.append(("job",job,kw["status"])),
                 update_source_status=lambda doc,**kw:self.events.append(("doc",doc,kw["status"])))
        exec(code,env)
        return NS(persist=env["_persist_sections_and_chunks"],route=env["_route_err_or_continue"],
                  error=env["error_handler_node"],timer=NS(ms=lambda:0))

class Contract(unittest.TestCase):
    def setUp(self):
        self.c=Coordinator()
        self.a=Authority("owner","corpus/scope",3,"L",10)
        self.k=self.c.create("owner",self.a)
        self.r=self.c.record
        self.b=self.r.live
    def deny(self,key,between=lambda:None):
        s=Stage()
        with self.assertRaises(Refused): self.c.worker(key,s.graph(),s,between)
        self.assertEqual((s.calls,s.events),([],[]))
    def test_issuance(self):
        for principal in (None,"","different"):
            c=Coordinator()
            with self.assertRaises(Refused): c.create(principal,self.a)
            self.assertIsNone(c.record)
        self.assertEqual(self.b.auth,replace(self.a,revision=11))
        self.assertEqual(len({self.k,self.b.doc,self.b.incarnation}),3)
    def test_unknown(self):
        for key in (None,"","unknown",self.b.doc,self.b.incarnation): self.deny(key)
    def test_identity(self):
        for name in ("job","doc","incarnation"):
            for value in (None,"other"):
                with self.subTest(name=name,value=value):
                    self.c.record=replace(self.r,live=replace(self.b,**{name:value}))
                    self.deny(self.k)
    def test_independent_authorities(self):
        for field,value in dict(owner="other",scope="other",lineage="restore",revision=12,
                                epoch=4,allowed=False).items():
            for v in (value,None,False):
                with self.subTest(field=field,v=v):
                    a=replace(self.b.auth,**{field:v})
                    self.c.record=replace(self.r,live=replace(self.b,auth=a))
                    self.deny(self.k)
    def test_cancel_or_revoke_between_checks(self):
        for changed in (replace(self.r,status="cancelled"),replace(self.r,phase="UNKNOWN"),
                        replace(self.r,live=replace(self.b,auth=replace(self.b.auth,allowed=False))),None):
            self.c.record=self.r
            self.deny(self.k,lambda:setattr(self.c,"record",changed))
            self.assertIs(self.c.record,changed)
    def test_reissue(self):
        self.deny(self.k,lambda:self.c.reissue(self.k))
        self.deny(self.k)
        self.assertNotEqual(self.k,self.c.record.key)
        s=Stage()
        self.c.worker(self.c.record.key,s.graph(),s)
        self.assertEqual(self.c.record.status,"persisted")
    def test_persistence_errors(self):
        for failure in ("sections","chunks","counts","short"):
            with self.subTest(failure=failure):
                self.c.record=self.r
                s=Stage(failure)
                out=self.c.worker(self.k,s.graph(),s)
                self.assertEqual(out["error"],"document persistence failed")
                self.assertEqual(out["current_node"],"ErrorHandler")
                self.assertEqual(s.events,[("job",self.b.job,"error"),("doc",self.b.doc,"error")])
                self.assertEqual(self.c.record,replace(self.r,status="error"))
                self.deny(self.k)
    def test_duplicate_delivery(self):
        barrier=Barrier(2,timeout=5)
        def run(s):
            try: self.c.worker(self.k,s.graph(),s,barrier.wait)
            except Refused: return "refused"
            return "persisted"
        stages=[Stage(),Stage()]
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(run,stages),["persisted","refused"])
        self.assertCountEqual([s.calls for s in stages],[[],["sections","chunks","counts"]])
        self.assertEqual(self.c.record.rows,((self.b.doc,"section",0,"synthetic"),))
        self.assertEqual(self.c.record.live.auth.revision,12)
        self.assertEqual(self.c.record.phase,"BLOCKED")
    def test_legacy_router_control(self):
        s=Stage("chunks")
        g=s.graph()
        state=dict(source_id="d",job_id="j",error=None)
        state["structured_query"]=g.persist(state,["synthetic"],["H"],[1],g.timer)
        self.assertIs(state["structured_query"],False)
        self.assertEqual(g.route(state),"Continue")
unittest.main(argv=[sys.argv[0]],verbosity=2)
