from secrets import token_hex as fresh
"""Synthetic API receipts. Requires the repository's dedicated PostgreSQL test DB."""
from sqlalchemy import update

from tests.test_gap_and_review import (
    _fake_guide, _need_db, _protect, _seed_quiz, _take_quiz, be, owner,
)
from tests.test_documents_api import _seed_structure, _upload


def test_d16_wrong_and_partial_are_the_only_review_sources(be, client, monkeypatch, owner):
    from app.db.models import QuizAnswer
    from app.domains.gap_analysis import service
    from tests._owner_db import owner_session_scope

    _protect(be, monkeypatch, owner)
    quiz, qids, chunks = _seed_quiz(client, owner)
    attempt = _take_quiz(client, quiz, qids, ["sai", "sai", "dung"])
    # Seed one partial verdict; this case exercises review generation, not grading.
    with owner_session_scope() as session:
        session.execute(update(QuizAnswer).where(QuizAnswer.attempt_id == attempt,
                        QuizAnswer.question_id == qids[1]).values(verdict="partial", score=0.5))
    service.analyze_attempt(attempt)
    import json
    from app.domains.review import service as review
    gen=review.generate
    captured=[]
    guide={"items":[dict(topic="quy tac ham hop",reason="On lai ham hop",review_tasks=["Doc lai ham hop"])]}
    monkeypatch.setattr(review,"generate",lambda attempt_id,**kw:gen(attempt_id,ask=lambda p,**k:captured.append(p) or json.dumps(guide)))
    response = client.post("/api/review-plans/generate", json={"attempt_id": attempt})
    assert response.status_code == 201
    item, = response.get_json()["items"]

    assert "quy tac ham hop" in captured[0] and "dao ham" not in captured[0]
    assert item["topic"]=="quy tac ham hop" and item["reason"]=="On lai ham hop"
    assert client.get(f"/api/review-plans/{attempt}").get_json()["items"]==[item]
    assert item["mastery_score"] == 0.25
    assert set(item["chunk_ids"]) == {chunks[0]["chunk_id"], chunks[1]["chunk_id"]}


def test_d18_delete_warmed_document(tmp_path,be, client, monkeypatch, owner):
    from app.domains.documents import repository

    _protect(be, monkeypatch, owner)
    doc = _upload(client, name="fixture-lantern.md").get_json()["document_id"]
    _seed_structure(doc)
    url = f"/api/documents/{doc}"
    assert client.get(url + "/chunks").get_json()["total"] == 3
    monkeypatch.setattr(repository, "_CACHE_TTL", 300)
    rows = repository.all_rows()
    assert doc in rows and rows is repository.all_rows()
    from tests.test_mr_r3_cache_epoch import _key,_VAL,_chunk,llm_cache
    from app.domains.vectorstore import store
    from langchain_core.embeddings import Embeddings
    import numpy as np
    class Emb(Embeddings):
        def embed_documents(self,texts):return [[1.,0.,0.] for t in texts]
        def embed_query(self,text):return [1.,0.,0.]
    monkeypatch.setenv("USE_LC_VECTOR_STORE","1")
    monkeypatch.setattr(store,"INDEX_DIR",tmp_path)
    monkeypatch.setattr(store,"INDEX_PATH",str(tmp_path/"index.faiss"))
    monkeypatch.setattr(store,"META_PATH",str(tmp_path/"index.json"))
    monkeypatch.setattr(store,"get_embeddings",lambda:Emb())
    monkeypatch.setattr(store,"_skip_faiss_in_ci",lambda:False)
    monkeypatch.setattr(llm_cache,"encode_query_cached",lambda q:np.ones(8,dtype=np.float32))
    stem=rows[doc]["source_stem"]
    store.append_chunks_to_lc_index(["text of doc"],custom_metadata=[dict(source_id=stem,video=stem)])
    assert any("text of doc" in x for x in store.similarity_search_lc("what",k=1))
    key=_key(be,"what",owner,[stem])
    be._set_cached_query(key,_VAL)
    args=("what",[stem],4,None,None)
    llm_cache.retrieval_put(*args,[_chunk("text of doc",stem)],owner)
    assert be._get_cached_query(key) and llm_cache.retrieval_get(*args,owner)
    assert stem in be.owned_stems(owner)

    assert client.delete(url).status_code == 200
    assert doc not in repository.all_rows()
    denied=client.post("/query",json=dict(q="what",sources=[stem],use_memory_tree=False))

    assert denied.status_code==403 and "text of doc" not in denied.get_data(as_text=True)
    assert not be._get_cached_query(key) and not be._get_cached_query(_key(be,"what",owner,[stem]))
    assert not llm_cache.retrieval_get(*args,owner)
    with be.app.test_request_context():
        assert be._resolve_owned_query_sources([stem],owner)[1][1]==403
        assert stem not in be._resolve_owned_query_sources([],owner)[0]
    assert client.get(url).status_code == 404
    assert client.get(url + "/chunks").status_code == 404


    hits=store.similarity_search_lc("what",k=1)
    print("post-delete unfiltered index count",len(hits))



def test_d20_retake_preserves_original_result(be, client, monkeypatch, owner):
    _protect(be, monkeypatch, owner)
    quiz, qids, _ = _seed_quiz(client, owner)
    first = _take_quiz(client, quiz, qids, ["sai", "sai", "dung"])
    first_url = f"/api/quizzes/results/{first}"
    before = client.get(first_url).get_json()
    second = _take_quiz(client, quiz, qids, ["dung", "dung", "dung"])
    assert first != second
    history = client.get(f"/api/quizzes/{quiz}/attempts").get_json()["attempts"]
    assert {a["attempt_id"]: a["score"] for a in history} == {first: 1, second: 3}
    after = client.get(first_url).get_json()
    assert after["questions"] == before["questions"]
    assert before["score"] == after["score"] == 1


def test_d12_quiz_by_selected_topic(be, client, monkeypatch, owner):
    from tests.test_quiz_generation import _fake_llm, _generate, _question, _run_inline, _seed_document

    _protect(be, monkeypatch, owner)
    doc, sections = _seed_document(client, name="fixture-calculus.md")
    target = sections[-1]
    prompts = []
    _run_inline(monkeypatch)
    question = _question("Nguyên hàm của 2x?", options=["x^2 + C", "2", "0"],
                         correct_answer="x^2 + C", concept_tags=["tich phan"],
                         explanation="Nguyên hàm trong mục tích phân.")
    _fake_llm(monkeypatch, {"questions": [question]}, capture=prompts)
    start = _generate(client, doc, scope={"section_ids": [target]}, question_count=1)
    assert start.status_code == 202
    job = client.get(f"/api/quizzes/jobs/{start.get_json()['job_id']}").get_json()
    assert job["status"] == "done"
    quiz = client.get(f"/api/quizzes/{job['result']['quiz_id']}").get_json()
    saved, = quiz["questions"]
    assert quiz["document_id"]==doc and saved["chunk_ids"]
    assert set(saved["chunk_ids"]) <= {c["chunk_id"] for c in client.get(f"/api/documents/{doc}/chunks").get_json()["chunks"] if c["section_id"]==target}
    assert saved["section_id"] == target and saved["concept_tags"] == ["tich phan"]
    assert "Tich phan cua 2x" in prompts[0] and "Dao ham cua" not in prompts[0]

def test_d04(monkeypatch):
    from tests import _qg_build as qb
    qb.base_env(monkeypatch,RAG_EVIDENCE_GATE="1")
    for i,(term,reply) in enumerate([("x²","Theo tài liệu, đạo hàm x² là 2x."),("sin(x)","Theo tài liệu, đạo hàm sin(x) là cos(x).")]):
        calls=[]
        g,_=qb.build(retriever_chunks=[qb.StubChunk("Đa thức x² có đạo hàm 2x.","poly",5)],summarize=lambda *a,**k:calls.append(True) or reply)
        state=qb.user_state(f"Đạo hàm của {term} là gì?","learner","poly",session_id=fresh())
        out=qb.run(g,state,thread_id=fresh())

        assert calls and out["retrieved_chunks"] and "poly" in str(out["retrieved_sources"])
        ans=out["payload"]["answer"]
        if i: assert "cos(x)" not in ans and ("không" in ans.lower() or "thiếu" in ans.lower())
        else: assert "2x" in ans

def test_d20_schedule(be,client,monkeypatch,owner):
    from tests import test_practice_and_progress as t
    from app.db.models import ReviewPlanItem,ConceptMastery,QuizAnswer,QuizAttempt
    from tests._owner_db import owner_session_scope
    t._protect(be,monkeypatch,owner)
    t._run_inline(monkeypatch)
    _,root,item,_=t._seed_and_fail_a_quiz(client,owner,monkeypatch)
    def practice(answer):
        t._fake_quiz_llm(monkeypatch,[t._practice_question("Luyen 1?")])
        job=client.post("/api/practice/generate",json=dict(review_item_id=item,question_count=1)).get_json()
        pid=client.get(f"/api/quizzes/jobs/{job['job_id']}").get_json()["result"]["quiz_id"]
        url=f"/api/practice/{pid}"
        body=client.get(url).get_json()
        assert body["source_review_item_id"]==item
        result=client.post(url+"/submit",json={"answers":{body["questions"][0]["question_id"]:answer}}).get_json()
        assert result["status"]=="graded"
        return result["attempt_id"],client.get(url+"/comparison").get_json()
    old,_=practice("sai")
    def snap():
        with owner_session_scope() as s:
            r=s.get(ReviewPlanItem,item)
            assert r.archived_at is None
            dates=(r.due_at,r.last_reviewed_at,r.spacing_step)
            rows=[sorted(str(tuple(x)) for x in s.execute(m.__table__.select())) for m in (QuizAttempt,QuizAnswer,ConceptMastery)]
        hist=client.get("/api/progress/attempts").get_json()["attempts"]
        result=client.get("/api/quizzes/results/"+old)
        assert result.status_code==200

        return dates,rows,hist,result.get_json()
    before=snap()
    response=client.post(f"/api/review/items/{item}/reviewed",headers={"Idempotency-Key":fresh()})
    assert response.status_code==200
    after=snap()
    assert before[0][0]!=after[0][0] and after[0][1] and after[0][2]>before[0][2]
    assert before[1:]==after[1:]
    new,comparison=practice("dung")
    final=snap()
    assert new!=old and final[3]==before[3]
    assert {a["attempt_id"] for a in final[2] if a.get("source_review_item_id")==item}=={old,new}
    assert comparison["source_attempt_id"]==root and comparison["concepts"][0]["delta"]==1

def test_d05(tmp_path,monkeypatch):
    from tests.test_summary_graph import _build
    from app.domains.summary import store
    import json,pathlib
    monkeypatch.setenv("SUMMARIES_DB_PATH",str(tmp_path/"summary.db"))
    class Pipe:
        def sections(self,mm):
            return [dict(id=f"s{i}",title=t,order=i,chunk_refs=["0"]) for i,t in enumerate(["A","B"])],"headings"
        def summarize(self,mm,sections,**kw):
            return [dict(s,summary="Kết quả mục A" if not i else "",key_points=[]) for i,s in enumerate(sections)],["section:B"]
        def synthesize(self,*a,**k):
            return dict(title="Fixture",overview="Tổng quan",entities=[]),False
    updates=[]
    graph=_build(tmp_path,pipeline=Pipe(),persist=store.save_record,jobs_updates=updates)
    out=graph.invoke(dict(job_id="partial",source_names=["a_docx"],progress=0,current_node="",error=None),config={"configurable":{"thread_id":fresh()}})
    rec=store.get_record(out["result"]["id"])

    assert updates[-1]["status"]=="done" and rec["generator"]["degraded"] and "section:B" in rec["generator"]["missing"]
    assert [s["summary"] for s in rec["sections"]]==["Kết quả mục A",""]
    public={k:rec[k] for k in ("title","sections","overview","sources","schema_version")}
    public["generator"]={"degraded":rec["generator"]["degraded"],"missing":rec["generator"]["missing"]}
    public["id"]="fixture"
    (pathlib.Path(__file__).resolve().parents[1]/"infra"/"partial.json").write_text(json.dumps(public,ensure_ascii=False))

def test_d04_route(be,client,monkeypatch,owner):
    from tests import _qg_build as qb
    from tests.test_mr_r3_evidence_gate import _wait_done
    qb.base_env(monkeypatch,RAG_EVIDENCE_GATE="1")
    _protect(be,monkeypatch,owner)
    doc=_upload(client,name="poly.md",body="Đa thức x² có đạo hàm 2x.".encode()).get_json()["document_id"]
    from app.domains.documents import repository
    stem=repository.all_rows()[doc]["source_stem"]
    monkeypatch.setattr(be,"_reserve_usage_context",lambda *a,**k:None)
    for i,(term,reply) in enumerate([("x²","Theo tài liệu, đạo hàm x² là 2x."),("sin(x)","Theo tài liệu, đạo hàm sin(x) là cos(x).")]):
        graph,_=qb.build(retriever_chunks=[qb.StubChunk("Đa thức x² có đạo hàm 2x.",stem,5)],summarize=lambda *a,**k:reply)
        monkeypatch.setattr(be,"QUERY_GRAPH",graph)
        r=client.post("/query",json=dict(q=f"Đạo hàm của {term} là gì?",sources=[stem],use_memory_tree=False,session_id=fresh()))
        assert r.status_code==202
        data=_wait_done(client,r.get_json()["job_id"])
        payload=data["result"]["payload"]

        if i:assert "cos(x)" not in payload.get("answer","") and "không" in payload.get("answer","").lower()
        else:assert "2x" in payload["answer"] and payload["sources"]==[stem]
