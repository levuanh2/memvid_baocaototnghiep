"""S7 scoped retrieval metrics, actual disposable PostgreSQL, never model scores."""
from dataclasses import replace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from app.domains.documents.public_publication import PublicPublication
from evaluation import sec04_scoped_evaluation as ev
from evaluation.metrics import RETRIEVAL_METRIC_VERSION
from tests.test_sec04_s6b_publication import db


def fixture(engine, docs):
    one, two, private = docs
    ids = [str(uuid4()) for _ in range(4)]
    foreign_owner, foreign_doc = str(uuid4()), str(uuid4())
    with engine.begin() as conn:
        owner = str(conn.execute(sa.text("SELECT user_id FROM public.documents WHERE id=:id"),
                                 {"id": private}).scalar_one())
        conn.execute(sa.text("INSERT INTO public.users(id,full_name,email,password_hash) VALUES(:id,'fixture',:email,'x')"),
                     {"id": foreign_owner, "email": foreign_owner + "@example.invalid"})
        conn.execute(sa.text("INSERT INTO public.documents(id,user_id,title,file_type,file_path,status) "
                             "VALUES(:id,:owner,'foreign-fixture.txt','txt','fixture','completed')"),
                     {"id": foreign_doc, "owner": foreign_owner})
        for doc, cid, msg in zip((one, two, private, foreign_doc), ids,
                                  ("sharedtoken first", "sharedtoken second",
                                   "sharedtoken privateonly privatecanary", "sharedtoken foreignonly")):
            conn.execute(sa.text("INSERT INTO public.document_chunks(id,document_id,chunk_index,text) "
                                 "VALUES(:id,:doc,1,:msg)"), {"id": cid, "doc": doc, "msg": msg})
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    service.publish(two)
    return owner, foreign_owner, foreign_doc, tuple(UUID(x).int for x in ids), service


def case(qid, docs, gold=(), question="sharedtoken", k=6):
    return ev.EvaluationCase(qid, question, tuple(sorted(docs)), tuple(gold), top_k=k)


def test_explicit_typed_plans_and_default_off():
    doc = str(uuid4())
    valid = case("fixture", (doc,))
    for ids in ((), ("legacy-stem",), (doc, doc), [doc]):
        with pytest.raises(ev.EvaluationScopeRefused):
            ev.PublicEvaluationPlan(ids, (valid,))
    with pytest.raises(ev.EvaluationScopeRefused):
        ev.PublicEvaluationPlan((doc,), (replace(valid, document_ids=(str(uuid4()),)),))
    with pytest.raises(ev.EvaluationScopeRefused):
        ev.PublicEvaluationPlan((doc,), (valid, valid))
    with pytest.raises(ev.EvaluationScopeRefused):
        replace(valid, relevant_chunk_ids=(True,))
    with pytest.raises(ev.EvaluationScopeRefused):
        ev.PrivateEvaluationPlan("unknown", (doc,), (valid,))
    service, engine = Mock(), Mock()
    public = ev.PublicEvaluationPlan((doc,), (valid,))
    private = ev.PrivateEvaluationPlan(doc, (doc,), (valid,))
    for runner, plan in ((ev.PublicEvaluationRunner(service), public),
                         (ev.PrivateEvaluationRunner(engine, owner_id=doc), private),
                         (ev.PublicEvaluationRunner(service, enabled=True), private),
                         (ev.PrivateEvaluationRunner(engine, owner_id=doc, enabled=True), public)):
        with pytest.raises(ev.EvaluationScopeRefused):
            runner.run(plan)
    assert not service.mock_calls and not engine.mock_calls


def test_same_query_public_private_and_foreign_are_independent(db):
    engine, (one, two, private) = db
    owner, foreign_owner, foreign_doc, ids, svc = fixture(engine, (one,two,private))
    public = ev.PublicEvaluationRunner(svc, enabled=True)
    own = ev.PrivateEvaluationRunner(engine, owner_id=owner, enabled=True)
    foreign = ev.PrivateEvaluationRunner(engine, owner_id=foreign_owner, enabled=True)
    selected = tuple(sorted((one, two)))
    plan = ev.PublicEvaluationPlan(selected, (
        case("q1", (one,), (ids[0],), k=1),
        case("q2", selected, ids[:2], k=2),
        case("q3", selected, (), question="privateonly"),
    ))
    from app.transport.public_generation import PublicGenerationQualifier, PublicGenerationRequest
    generator = Mock(return_value="public fixture answer")
    qualifier = PublicGenerationQualifier(
        svc, generator, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    cache_request = PublicGenerationRequest("sharedtoken", (one,), 1)
    warmed = qualifier(cache_request)
    assert warmed is not None
    cached_before = dict(qualifier._cache._entries)
    first = public.run(plan)
    assert type(first) is ev.PublicEvaluationResult
    assert first.scope.generation == 2
    assert first.metric_version == RETRIEVAL_METRIC_VERSION
    assert first.rows[0].ranked_chunk_ids == (ids[0],)
    assert dict(first.rows[0].metrics)["recall@1"] == 1
    assert set(first.rows[1].ranked_chunk_ids) == set(ids[:2])
    assert dict(first.rows[1].metrics)["precision@2"] == 1
    assert first.rows[2].ranked_chunk_ids == () and first.rows[2].metrics is None
    private_plan = ev.PrivateEvaluationPlan(owner, (private,), (case("q1", (private,), (ids[2],), k=1),))
    private_result = own.run(private_plan)
    assert type(private_result) is ev.PrivateEvaluationResult
    assert private_result.owner_id == owner and private_result.document_ids == (private,)
    assert private_result.rows[0].ranked_chunk_ids == (ids[2],)
    assert dict(private_result.rows[0].metrics)["recall@1"] == 1
    foreign_result = foreign.run(ev.PrivateEvaluationPlan(foreign_owner, (foreign_doc,),
                                 (case("q1", (foreign_doc,), (ids[3],), k=1),)))
    assert foreign_result.rows[0].ranked_chunk_ids == (ids[3],)
    assert public.run(plan) == first  # same query ID/text after private runs, no result reuse
    assert qualifier._cache._entries == cached_before
    assert qualifier(cache_request) == warmed
    generator.assert_called_once()
    assert str(ids[2]) not in repr(first) and str(ids[3]) not in repr(first)
    assert "privatecanary" not in repr(private_result) and "foreignonly" not in repr(foreign_result)
    assert owner not in repr(private_plan) and owner not in repr(private_result)
    assert str(ids[2]) not in repr(private_result)
    # Types cannot be replayed or promoted through the opposite entry point.
    for runner, obj in ((public, private_plan), (public, private_result),
                        (own, plan), (own, first), (foreign, private_plan)):
        with pytest.raises(ev.EvaluationScopeRefused, match="^EVALUATION_SCOPE_REFUSED$"):
            runner.run(obj)


def test_public_refuses_private_scope_and_invalid_gold_before_any_scoring(db, monkeypatch):
    engine, (one, two, private) = db
    owner, foreign_owner, foreign_doc, ids, svc = fixture(engine, (one,two,private))
    public = ev.PublicEvaluationRunner(svc, enabled=True)
    score = Mock(wraps=ev.retrieval_metrics)
    monkeypatch.setattr(ev, "retrieval_metrics", score)
    good = case("good", (one,), (ids[0],))
    for extra in (private, foreign_doc, str(uuid4())):
        bad_scope = ev.PublicEvaluationPlan(tuple(sorted((one,extra))),
                                           (good, case("bad", (extra,), ())))
        with pytest.raises(ev.EvaluationScopeRefused):
            public.run(bad_scope)
    for bad_gold in (ids[1], ids[2], ids[3], UUID(str(uuid4())).int):
        bad = case("bad", (one,), (bad_gold,))
        with pytest.raises(ev.EvaluationScopeRefused):
            public.run(ev.PublicEvaluationPlan((one,), (good,bad)))
    score.assert_not_called()
    assert public.run(ev.PublicEvaluationPlan((one,), (good,))).rows[0].ranked_chunk_ids == (ids[0],)
    score.assert_called_once()


def test_private_reader_refuses_foreign_public_or_unknown_before_scoring(db, monkeypatch):
    engine, (one, two, private) = db
    owner, foreign_owner, foreign_doc, ids, svc = fixture(engine, (one,two,private))
    own = ev.PrivateEvaluationRunner(engine, owner_id=owner, enabled=True)
    score = Mock(wraps=ev.retrieval_metrics)
    monkeypatch.setattr(ev, "retrieval_metrics", score)
    good = case("good", (private,), (ids[2],))
    for doc in (one, two, foreign_doc, str(uuid4())):
        with pytest.raises(ev.EvaluationScopeRefused):
            own.run(ev.PrivateEvaluationPlan(owner, tuple(sorted((private,doc))),
                                            (good,case("bad",(doc,),()))))
    with pytest.raises(ev.EvaluationScopeRefused):
        own.run(ev.PrivateEvaluationPlan(foreign_owner, (foreign_doc,), (case("bad",(foreign_doc,),()),)))
    for bad_gold in (ids[0],ids[1],ids[3]):
        with pytest.raises(ev.EvaluationScopeRefused):
            own.run(ev.PrivateEvaluationPlan(owner, (private,), (good,case("bad",(private,),(bad_gold,)))))
    score.assert_not_called()
    assert own.run(ev.PrivateEvaluationPlan(owner, (private,), (good,))).rows[0].ranked_chunk_ids == (ids[2],)
    score.assert_called_once()


def test_public_projection_drift_discards_entire_run(db, monkeypatch):
    engine, (one, two, private) = db
    _, _, _, ids, svc = fixture(engine, (one,two,private))
    runner = ev.PublicEvaluationRunner(svc, enabled=True)
    selected = tuple(sorted((one,two)))
    both = ev.PublicEvaluationPlan(selected, (case("both", selected, ids[:2]),))
    actual = ev.retrieval_metrics
    observed = []
    def withdraw(*args, **kwargs):
        result = actual(*args, **kwargs)
        svc.begin_withdrawal(two)
        after = svc.finish_withdrawal(two)
        assert after is not None
        observed.append(after.generation)
        return result
    monkeypatch.setattr(ev, "retrieval_metrics", withdraw)
    with pytest.raises(ev.EvaluationScopeRefused):
        runner.run(both)
    assert observed == [4]  # metric computed inside, no stale public result emitted
    monkeypatch.setattr(ev, "retrieval_metrics", actual)
    with pytest.raises(ev.EvaluationScopeRefused):
        runner.run(both)
    current = runner.run(ev.PublicEvaluationPlan((one,), (case("fresh",(one,),(ids[0],)),)))
    assert current.scope.generation == 4 and current.rows[0].ranked_chunk_ids == (ids[0],)


def test_private_snapshot_drift_refuses_whole_result(db, monkeypatch):
    engine, (one, two, private) = db
    owner, _, _, ids, svc = fixture(engine, (one,two,private))
    actual = ev.retrieval_metrics
    observed = []
    def changed(*a, **kw):
        result = actual(*a, **kw)
        with engine.begin() as conn:
            update = conn.execute(sa.text("UPDATE public.document_chunks SET text='changed fixture' WHERE id=:id"),
                                  {"id": str(UUID(int=ids[2]))})
            assert update.rowcount == 1
        observed.append(True)
        return result
    monkeypatch.setattr(ev, "retrieval_metrics", changed)
    own = ev.PrivateEvaluationRunner(engine, owner_id=owner, enabled=True)
    plan = ev.PrivateEvaluationPlan(owner, (private,), (case("q",(private,),(ids[2],)),))
    with pytest.raises(ev.EvaluationScopeRefused):
        own.run(plan)
    assert observed == [True]
    monkeypatch.setattr(ev, "retrieval_metrics", actual)
    fresh = own.run(plan)
    assert fresh.rows[0].ranked_chunk_ids == ()
    assert dict(fresh.rows[0].metrics)["recall@6"] == 0


def test_public_wrong_manifest_or_unavailable_refuses_no_legacy(db, monkeypatch):
    engine, (one, two, private) = db
    _, _, _, ids, svc = fixture(engine, (one,two,private))
    original = svc.current_projection()
    publication = Mock()
    publication.current_projection.side_effect = [
        OSError("fixture"), (*original[:2], replace(original[2], manifest_sha256="0"*64)),
        original, original]
    runner = ev.PublicEvaluationRunner(publication, enabled=True)
    plan = ev.PublicEvaluationPlan((one,), (case("q",(one,),(ids[0],)),))
    scorer = Mock(wraps=ev.retrieval_metrics)
    monkeypatch.setattr(ev, "retrieval_metrics", scorer)
    for _ in range(2):
        with pytest.raises(ev.EvaluationScopeRefused):
            runner.run(plan)
    scorer.assert_not_called()
    assert runner.run(plan).rows[0].ranked_chunk_ids == (ids[0],)
    scorer.assert_called_once()


def test_public_receipt_binds_exact_plan_even_when_ranks_and_metrics_agree(db):
    engine, (one, two, private) = db
    _, _, _, ids, svc = fixture(engine, (one, two, private))
    runner = ev.PublicEvaluationRunner(svc, enabled=True)
    selected = tuple(sorted((one, two)))
    missing = case("miss", selected, (ids[0],), question="unmatched fixture")
    unscored = case("no-gold", (one,), (), question="first")
    plan = ev.PublicEvaluationPlan(selected, (missing, unscored))
    initial = runner.run(plan)
    assert initial == runner.run(plan)
    # Two valid gold sets and two distinct exact questions produce the same ranks and metrics.
    for changed_case in (replace(missing, relevant_chunk_ids=(ids[1],)),
                         replace(missing, question="UNMATCHED fixture")):
        changed = runner.run(replace(plan, cases=(changed_case, unscored)))
        assert changed.rows == initial.rows
        assert changed != initial
        assert changed.plan_identity.sha256 != initial.plan_identity.sha256
    for changed_plan in (
        replace(plan, cases=(replace(missing, top_k=5), unscored)),
        replace(plan, cases=(replace(missing, query_id="other"), unscored)),
        replace(plan, cases=(replace(missing, relevant_chunk_ids=()), unscored)),
        replace(plan, cases=(unscored, missing)),
        replace(plan, cases=(missing,)),
        replace(plan, cases=(replace(missing, document_ids=(one,)), unscored)),
        ev.PublicEvaluationPlan((one,), (replace(missing, document_ids=(one,)), unscored)),
    ):
        assert runner.run(changed_plan).plan_identity != initial.plan_identity
    # Gold is a set, not an ordered list; ordering it differently does not change identity.
    both = replace(missing, relevant_chunk_ids=ids[:2])
    forward = runner.run(replace(plan, cases=(both, unscored)))
    reversed_gold = replace(both, relevant_chunk_ids=tuple(reversed(ids[:2])))
    assert forward == runner.run(replace(plan, cases=(reversed_gold, unscored)))
    assert initial.plan_identity.eligible_count == 2
    assert initial.plan_identity.scored_count == 1
    assert initial.plan_identity.unscored_count == 1


def test_private_receipt_binds_plan_and_hides_identity(db):
    engine, (one, two, private) = db
    owner, _, _, ids, svc = fixture(engine, (one, two, private))
    extra_doc, extra_chunk, sibling = (str(uuid4()) for _ in range(3))
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO public.documents(id,user_id,title,file_type,file_path,status) "
                             "VALUES(:id,:owner,'extra-private.txt','txt','fixture','completed')"),
                     {"id": extra_doc, "owner": owner})
        for doc, cid in ((private, sibling), (extra_doc, extra_chunk)):
            conn.execute(sa.text("INSERT INTO public.document_chunks(id,document_id,chunk_index,text) "
                                 "VALUES(:id,:doc,2,'another fixture')"), {"id": cid, "doc": doc})
    runner = ev.PrivateEvaluationRunner(engine, owner_id=owner, enabled=True)
    selected = tuple(sorted((private, extra_doc)))
    miss = case("private-miss", (private,), (ids[2],), question="unmatched")
    unscored = case("private-no-gold", (private,), (), question="sharedtoken")
    plan = ev.PrivateEvaluationPlan(owner, selected, (miss, unscored))
    initial = runner.run(plan)
    assert initial == runner.run(plan)
    for changed_case in (replace(miss, relevant_chunk_ids=(UUID(sibling).int,)),
                         replace(miss, question="UNMATCHED")):
        changed = runner.run(replace(plan, cases=(changed_case, unscored)))
        assert changed.rows == initial.rows
        assert changed.snapshot_sha256 == initial.snapshot_sha256
        assert changed != initial
        assert changed.plan_identity.sha256 != initial.plan_identity.sha256
    for altered in (
        replace(plan, cases=(replace(miss, top_k=5), unscored)),
        replace(plan, cases=(replace(miss, query_id="different"), unscored)),
        replace(plan, cases=(replace(miss, relevant_chunk_ids=()), unscored)),
        replace(plan, cases=(unscored, miss)),
        replace(plan, cases=(miss,)),
        replace(plan, cases=(replace(miss, document_ids=selected), unscored)),
        replace(plan, document_ids=(private,)),
    ):
        assert runner.run(altered).plan_identity != initial.plan_identity
    assert initial.plan_identity.eligible_count == 2
    assert initial.plan_identity.scored_count == initial.plan_identity.unscored_count == 1
    assert initial.plan_identity.sha256 not in repr(initial)
    assert owner not in repr(initial)
    assert "unmatched" not in repr(initial)


def test_plan_identity_canonical_vector_binds_mode_owner_and_policy(monkeypatch):
    from hashlib import sha256
    doc = "00000000-0000-0000-0000-000000000001"
    owner = "00000000-0000-0000-0000-000000000002"
    c = case("q", (doc,), (), question="Việt", k=6)
    rows = (ev.EvaluationRow("q", (doc,), (), None),)
    public = ev.PublicEvaluationPlan((doc,), (c,))
    private = ev.PrivateEvaluationPlan(owner, (doc,), (c,))
    # Independently encoded canonical bytes, rather than calling the digest code.
    literal = (
        r'{"cases":[{"document_ids":["00000000-0000-0000-0000-000000000001"],'
        r'"query_id":"q","question":"Vi\u1ec7t","relevant_chunk_ids":[],"top_k":6}],'
        r'"document_ids":["00000000-0000-0000-0000-000000000001"],'
        r'"metric_version":"unique-credit-original-ranks-v2","mode":"public","owner_id":null,'
        r'"retrieval_policy":"sec04.public.keyword-overlap.v1",'
        r'"version":"sec04.scoped-evaluation-plan.v1"}'
    )
    first = ev._plan_identity(public, rows)
    assert first.sha256 == sha256(literal.encode("ascii")).hexdigest()
    assert first.version == "sec04.scoped-evaluation-plan.v1"
    assert first.retrieval_policy == "sec04.public.keyword-overlap.v1"
    second = ev._plan_identity(private, rows)
    assert second.retrieval_policy == "sec04.private.keyword-overlap.v1"
    assert second.sha256 != first.sha256
    assert ev._plan_identity(replace(private, owner_id=doc), rows).sha256 != second.sha256
    monkeypatch.setattr(ev, "RETRIEVAL_METRIC_VERSION", "fixture-new-metric")
    assert ev._plan_identity(public, rows).sha256 != first.sha256
    monkeypatch.setattr(ev, "RETRIEVAL_METRIC_VERSION", RETRIEVAL_METRIC_VERSION)
    monkeypatch.setattr(ev, "PUBLIC_RETRIEVAL_POLICY", "fixture-new-policy")
    assert ev._plan_identity(public, rows).sha256 != first.sha256
    with pytest.raises(ev.EvaluationScopeRefused):
        ev._plan_identity(public, ())
    with pytest.raises(ev.EvaluationScopeRefused):
        ev._plan_identity(public, (replace(rows[0], metrics=()),))


@pytest.mark.parametrize("field,bad", [
    ("question", "Việt\ud800"), ("question", "\udfff"),
    ("question", "\ud83d\ude00"), ("query_id", "q\ud800"),
    ("relevant_chunk_ids", ("\udfff",)), ("document_ids", ("\ud800",)),
])
def test_surrogate_refuses_entire_batch(field, bad, monkeypatch):
    docs = (str(uuid4()),)
    first, last = case("first", docs), case("last", docs)
    score = Mock()
    monkeypatch.setattr(ev, "_score", score)
    with pytest.raises(ev.EvaluationScopeRefused):
        ev.PublicEvaluationPlan(docs, (first, replace(last, **{field: bad})))
    score.assert_not_called()


@pytest.mark.parametrize("private", [False, True])
@pytest.mark.parametrize("field,bad", [
    ("question", "\ud800"), ("query_id", "\udfff"), ("relevant_chunk_ids", ("\ud800",)),
])
def test_surrogate_in_damaged_plan_refused_before_read(private, field, bad, monkeypatch):
    doc = str(uuid4())
    docs = (doc,)
    cases = (case("first", docs), case("last", docs))
    source = Mock()
    if private:
        plan = ev.PrivateEvaluationPlan(doc, docs, cases)
        runner = ev.PrivateEvaluationRunner(source, owner_id=doc, enabled=True)
    else:
        plan = ev.PublicEvaluationPlan(docs, cases)
        runner = ev.PublicEvaluationRunner(source, enabled=True)
    read = Mock(side_effect=ev.EvaluationScopeRefused)
    if private:
        monkeypatch.setattr(runner, "_read", read)
    else:
        monkeypatch.setattr(ev, "_public_projection", read)
    object.__setattr__(cases[-1], field, bad)
    score = Mock()
    monkeypatch.setattr(ev, "_score", score)
    with pytest.raises(ev.EvaluationScopeRefused):
        runner.run(plan)
    read.assert_not_called()
    score.assert_not_called()
    rows = tuple(ev.EvaluationRow(c.query_id, docs, (), () if c.relevant_chunk_ids else None)
                 for c in cases)
    with pytest.raises(ev.EvaluationScopeRefused):
        ev._plan_identity(plan, rows)


@pytest.mark.parametrize("field", ["owner_id", "document_ids"])
def test_surrogate_plan_fields_refused_before_hash(field):
    doc = str(uuid4())
    docs = (doc,)
    plan = ev.PrivateEvaluationPlan(doc, docs, (case("ok", docs, question="Việt 😀"),))
    rows = (ev.EvaluationRow("ok", docs, (), None),)
    assert ev._plan_identity(plan, rows).eligible_count == 1
    object.__setattr__(plan, field, "\udfff" if field == "owner_id" else ("\ud800",))
    with pytest.raises(ev.EvaluationScopeRefused):
        ev._plan_identity(plan, rows)
