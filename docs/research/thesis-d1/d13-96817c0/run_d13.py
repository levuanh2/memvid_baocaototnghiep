from __future__ import annotations
import copy, hashlib, json, os, pathlib, platform, subprocess, sys, tempfile, types, unittest
from datetime import datetime, timezone
from unittest.mock import patch
EVIDENCE=pathlib.Path(__file__).resolve().parent
REPO=EVIDENCE.parent/'repo'
PIN="96817c0f0498d1498642b08c95440bf780068878"
FIX=EVIDENCE/'fixture_v1.json'
spec=json.loads(FIX.read_text())
assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip()==PIN
assert not subprocess.check_output(['git','status','--porcelain'],cwd=REPO,text=True).strip()
sys.path.insert(0,str(REPO/'BE'))
from app.application.quiz_generation import run_quiz_generation_job
from app.domains.quiz import generator
from app.domains.jobs import jobs_store, ledger
from app.domains.ai_validation import rules
import app.domains.quiz as quiz_pkg
import app.domains.ai_validation as validation_pkg
AXES=spec["axes"]
A,B=spec["source"]["A"],spec["source"]["B"]
SUPPORT={"composite":"Khóa chính có thể gồm nhiều cột.","nonnull":"Giá trị khóa chính không được NULL.","foreign":"Khóa ngoại tham chiếu một khóa được phép tham chiếu ở bảng đích."}
CHUNKS=[dict(chunk_id="chunk-A",section_id="A",heading="Khóa chính",text=A),dict(chunk_id="chunk-B",section_id="B",heading="Khóa ngoại",text=B)]
def classify(question):
    x=question.lower()
    if "khóa chính" in x and ("null" in x): return "nonnull"
    if "khóa chính" in x and ("nhiều cột" in x): return "composite"
    if "khóa ngoại" in x and ("bảng đích" in x): return "foreign"
    return None
def semantic_axes(q,section,locator,raw=False):
    question=q.get("question",q.get("question_text"))
    key=q.get("key",q.get("correct_answer"))
    claim=classify(question)
    # Literal synthetic fact oracle only, not generic semantic classifier. Separate axes.
    expected_key={"composite":{"Có","true"},"nonnull":{"false"},"foreign":{"Có","true"}}
    qual="PASS" if claim else "FAIL"
    key_result=("PASS" if key in expected_key[claim] else "FAIL") if claim else "UNVERIFIABLE"
    explanation="PASS" if q["explanation"].casefold() in {s.casefold() for s in SUPPORT.values()} else "FAIL"
    topic="UNVERIFIABLE" if not claim else "PASS" if claim!="foreign" and section=="A" else "FAIL"
    # Ambiguous calibration has a literal supporting passage for the explanation; not proof of answerability.
    expected_locator="B" if claim=="foreign" else "A"
    loc="PASS" if locator==expected_locator and SUPPORT[claim or "composite"].casefold() in {"A":A,"B":B}[expected_locator].casefold() else "FAIL"
    return dict(zip(AXES,[qual,key_result,explanation,topic,loc]))
def fake_module(name,**methods):
    m=types.ModuleType(name)
    for k,v in methods.items():setattr(m,k,v)
    return m
def run_control(row,dbdir):
    # Actual selected-source job with test-owned repository/ledger/log sinks, actual SQLite job state.
    # No app.db import, no external model, no network.
    os.environ['DATA_DIR']=str(dbdir)
    os.environ['JOBS_DB_PATH']=str(dbdir/'jobs.sqlite')
    calls=[]; contexts=[]; saved=[]; rejects=[]; repo_events=[]; status_events=[]
    claim=copy.deepcopy(row)
    raw={k:v for k,v in claim.items() if k not in ("id","expected_job","expect_axes")}
    raw.update(question_type="true_false",options=[],difficulty="easy")
    def ask(prompt,**kwargs):
        contexts.append(prompt)
        return json.dumps({"questions":[raw] if len(contexts)==1 else []},ensure_ascii=False)
    def scoped(doc,sections,limit):
        calls.append(dict(document_id=doc,section_ids=sections,limit=limit))
        return [copy.deepcopy(c) for c in CHUNKS if c["section_id"] in sections]
    def create(**kw): repo_events.append(("create",kw));return "quiz-"+row["id"]
    def persist(qid,items): saved.extend(copy.deepcopy(items));repo_events.append(("save",len(items)));return len(items)
    def finish(qid,status,**kw):repo_events.append(("finish",status,kw))
    fake_repo=fake_module("app.domains.quiz.repository",chunks_for_scope=scoped,create_quiz=create,document_title=lambda doc:"Synthetic keys",section_ids_of=lambda doc:["A","B"],save_questions=persist,finish=finish)
    fake_store=fake_module("app.domains.ai_validation.store",log_rejections=lambda items,**kw:rejects.extend(copy.deepcopy(items)))
    real_generate=generator.generate_questions
    job_id="d13-"+row["id"]
    jobs_store.create_job(job_id,"quiz_generation",user_id="synthetic-owner")
    cfg=dict(scope={"section_ids":["A"]},question_count=1,difficulty="easy",question_types=["true_false"])
    with patch.dict(sys.modules,{fake_repo.__name__:fake_repo,fake_store.__name__:fake_store}),patch.object(quiz_pkg,"repository",fake_repo,create=True),patch.object(validation_pkg,"store",fake_store,create=True),patch.object(ledger,"open_job",lambda *args,**kw:True),patch.object(ledger,"close_job",lambda *args,**kw:status_events.append(kw)),patch.object(generator,"generate_questions",lambda *args,**kw: real_generate(*args,**kw,ask=ask)):
        run_quiz_generation_job(job_id,"synthetic-doc",cfg,"synthetic-owner")
    state=jobs_store.get_job(job_id)
    assert state["status"]==row["expected_job"],state
    assert calls==[dict(document_id="synthetic-doc",section_ids=["A"],limit=200)]
    assert all(A in p and B not in p for p in contexts),contexts
    if state["status"]=="done":
        assert len(saved)==1
        q=saved[0]
        assert q["chunk_ids"]==["chunk-A"]
        actual=semantic_axes(q,q.get("section_id"),"A")
        assert repo_events[-1][1]=="ready"
    else:
        assert not saved
        assert any(r["rule_code"]==rules.RULE_NO_SOURCE for r in rejects),rejects
        actual=semantic_axes(raw,"A","B")
        assert repo_events[-1][1]=="failed"
    # Calibration/characterization expects a PASS in the assertion even if the product
    # allows a semantically wrong question; report axis failures separately below.
    assert list(actual.values())==row["expect_axes"],(row["id"],actual)
    return {"id":row["id"],"input":raw,"job":state,"prompt_count":len(contexts),"selected_source_prompt_only_A":True,"repo_events":repo_events,"saved_by_test_sink":saved,"rejections":rejects,"axes":actual,"actual_browser_link_open":"UNVERIFIABLE","note":"structural validator passed data to mock persistence, not DB publication" if saved else "rejected in validation; no write"}
def main():
    started=datetime.now(timezone.utc).isoformat()
    calibration=[]
    for c in spec["calibration"]:
        observed=semantic_axes(c,"B" if c["id"]=="CAL-TOPIC" else "A",c["locator"])
        assert list(observed.values())==c["expected"],(c["id"],observed)
        calibration.append({"id":c["id"],"expected":dict(zip(AXES,c["expected"])),"observed":observed,"agrees":True,"actual_browser_link_open":"UNVERIFIABLE"})
    with tempfile.TemporaryDirectory(prefix="d13-") as d:
        results=[]
        for row in spec["controlled_payloads"]:
            results.append(run_control(row,pathlib.Path(d)))
    manifest={"pin":PIN,"python":sys.version,"platform":platform.platform(),"started_utc":started,"finished_utc":datetime.now(timezone.utc).isoformat(),"fixture_sha256":hashlib.sha256(FIX.read_bytes()).hexdigest(),"real_implementation":["app/application/quiz_generation.py","app/domains/quiz/generator.py","app/domains/ai_validation/rules.py","app/domains/jobs/jobs_store.py","services/mindmap/jsonrepair.py"],"test_io":["fake quiz repository (scoped synthetic input, sink for questions), fake PostgreSQL validation logs/ledger","actual SQLite job status on disposable directory","fixture provider only, zero external request"],"status":"PARTIAL","calibration":calibration,"controls":results,"actual_model_quality":"NOT_RUN","actual_browser_link_open":"NOT_RUN","actual_PG_API_UI":"NOT_RUN","notes":["Calibration and fixtures not a model-generated sample.","Captured SQLite job result authentic, quiz persistence only test sink.","No deployment, API/provider, human labels or quality rate.","Structural validator can accept bad semantic content. C-SECTION selected section conflict is observed only in controlled fixture.","All checks verify predeclared characterization, not PASS for D13."]}
    (EVIDENCE/"receipt.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print("Calibration 6/6 reproduced (not model evaluations); component characterization 7/7; D13 PARTIAL.")
if __name__=="__main__":main()
