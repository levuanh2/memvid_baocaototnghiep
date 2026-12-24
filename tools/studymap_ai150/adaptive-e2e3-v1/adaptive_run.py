"""ADP-03: separately timed three-arm paired CPU run. No row export."""
import csv
import hashlib
import itertools
import importlib.metadata
import json
import os
from collections import Counter
from pathlib import Path
import platform
from statistics import mean
import sys
from time import perf_counter_ns

BASE = Path(__file__).resolve().parent
sys.path[:0] = [str(BASE/'tools/studymap_ai150'), str(BASE/'BE')]
os.environ.update(STUDYMAP_MODELS=str(BASE/'models'), HF_HUB_OFFLINE='1',
                  TRANSFORMERS_OFFLINE='1', TOKENIZERS_PARALLELISM='false')
def audit(event, args):
    if event in {'socket.connect','socket.getaddrinfo','socket.gethostbyname','socket.sendto'}:
        raise RuntimeError('offline benchmark: network disabled')
sys.addaudithook(audit)
from benchmark import prepare, require, retrieval_metrics, digest, bm25, aggregate, sha
from stages import rrf
from neural import dense, reranker, PINS, REVISIONS, check
from app.domains.retrieval.adaptive_profile import choose_profile, POLICY_VERSION

POLICY = '65aae4cb6ffd60ab8ef15c52f6eda4453c08d685'
ARMS = ('Fixed E2', 'Fixed E3', 'Adaptive')
SCORES = ('recall@6','precision@6','mrr','ndcg@6')
ERR = (RuntimeError, ValueError, OSError)
def measure(arm, query, search, rerank, select):
    t=perf_counter_ns()
    route={'Fixed E2':'FAST','Fixed E3':'QUALITY'}.get(arm)
    pool, rank, calls = [], [], 0
    outcome = 'error'
    try:
        if route is None:
            route=select(query,source_count=None).profile
        require(route in ('FAST','QUALITY'))
        pool=search(query)
        require(type(pool) is list and len(set(pool))==len(pool) and len(pool)<=20)
        if not pool:
            outcome='no_match'
        elif route=='FAST':
            rank=pool[:6]
            outcome='ok'
        else:
            calls=1
            rank=rerank(query,pool)
            require(type(rank) is list and len(rank)==min(len(pool),6)
                    and len(set(rank))==len(rank) and set(rank)<=set(pool))
            outcome='ok'
    except ERR:
        rank=[]
    return dict(route=route,pool=pool,rank=rank,calls=calls,outcome=outcome,
                ms=(perf_counter_ns()-t)/1e6)

def run():
    manifest=json.loads((BASE/'tools/studymap_ai150/checkpoint-e2/benchmark_manifest.json').read_text())
    lock,qs,labels,corpus=prepare(BASE/'private/StudyMap_228_AI.json')
    for field in ['input_sha256','roster','mapping','chunk_digest','scope_digest','queries','chunks','counts','metric','k','candidate_k','rrf_constant']:
        require(lock[field]==manifest[field])
    policy_hash=sha((BASE/'BE/app/domains/retrieval/adaptive_profile.py').read_bytes())
    require(policy_hash=='aaceb87d644558cb513e866d4c3c16c9222ccd77621016b3abe69f6718549ddf')
    for prefix in ['0','1']:
        check(prefix)
    d=dense(corpus)
    s=bm25(corpus)
    r=reranker(corpus)
    def search(q):
        ids=rrf(s(q),d(q))
        require(all(type(i) is int and 1<=i<=len(corpus) for i in ids))
        return ids
    permutations=list(itertools.permutations(ARMS))
    rows={a:{} for a in ARMS}
    pool_pairs=route_pairs=0
    for i,(key,query) in enumerate(qs.items()):
        _,gold=labels[key]
        for arm in permutations[i%len(permutations)]:
            row=measure(arm,query,search,r,choose_profile)
            row['scores']=retrieval_metrics(row['rank'],set(gold),6,metric_version=lock['metric']) if gold else None
            rows[arm][key]=row
        b,c,a=[rows[arm][key] for arm in ARMS]
        if all(x['outcome']!='error' for x in (b,c,a)):
            require(b['pool']==c['pool']==a['pool'])
            pool_pairs+=1
        counterpart={'FAST':b,'QUALITY':c}.get(a['route'])
        if a['outcome']=='ok' and counterpart is not None and counterpart['outcome']=='ok':
            require(a['rank']==counterpart['rank'])
            route_pairs+=1
        if (i+1)%25==0:
            print('ADP progress',i+1,flush=True)
    arms={}
    for arm,data in rows.items():
        require(len(data)==150)
        summary=aggregate(data)
        require(summary['n']==123)
        arms[arm]=dict(summary,n_total=len(data),outcome=dict(Counter(x['outcome'] for x in data.values())),
                        routes=dict(Counter(x['route'] or 'UNKNOWN' for x in data.values())),
                        rerank_calls=sum(x['calls'] for x in data.values()))
    adaptive=rows['Adaptive']
    diffs={arm:{**{k:mean(adaptive[q]['scores'][k]-rows[arm][q]['scores'][k]
                           for q in qs if adaptive[q]['scores'] is not None) for k in SCORES},
                'p50_ms':arms['Adaptive']['p50_ms']-arms[arm]['p50_ms'],
                'p95_ms':arms['Adaptive']['p95_ms']-arms[arm]['p95_ms']}
           for arm in ARMS[:2]}
    report=dict(arms=arms,paired_deltas_adaptive_minus_fixed=diffs,pool_pairs=pool_pairs,
                successful_route_rank_pairs=route_pairs)
    meta=dict(lock, policy_commit=POLICY,policy_sha256=policy_hash,
              policy_version=POLICY_VERSION, measure='per query by separate arm; excludes model/index warmup',
              runner_sha256=sha(Path(__file__).read_bytes()),benchmark_source='fb07ab74f81c75f76ac0bce1dc586f570528b9be',
              answer_cache=False,query_rewrite=False,source_count=None,
              model_revisions={k:REVISIONS[k] for k in ('0','1')},
              model_pins={k:v for k,v in PINS.items() if k[0] in '01'},
              python=platform.python_version(), hardware='isolated CPU',
              package_versions={n:importlib.metadata.version(n) for n in
                ('torch','onnxruntime','numpy','faiss-cpu','transformers','tokenizers','safetensors')},
              source_dependencies_sha256={n:sha((BASE/n).read_bytes()) for n in
                ('BE/evaluation/metrics.py','BE/evaluation/round4_shadow.py')},
              outcome_denominator='all 150 latency/outcome; 123 gold-eligible including error/no_match for scores',
              ordering='6 rotating permutations, one query x 3 arms measured independently')
    folder=BASE/'report'
    for name,doc in [('aggregate.json',report),('manifest.json',meta)]:
        path=folder/name
        path.write_text(json.dumps(doc,sort_keys=True,allow_nan=False,indent=2)+'\n')
        require(json.loads(path.read_text())==doc or name=='manifest.json' and digest(json.loads(path.read_text()))==digest(doc))
    with (folder/'aggregate.csv').open('w',newline='',encoding='utf-8') as f:
        headers=['arm','n_total','n','recall@6','precision@6','mrr','ndcg@6','hit6','top1',
                 'p50_ms','p95_ms','rerank_calls','outcome','routes']
        writer=csv.DictWriter(f,headers)
        writer.writeheader()
        for arm, summary in arms.items():
            writer.writerow(dict(summary,arm=arm,outcome=json.dumps(summary['outcome'],sort_keys=True),
                                 routes=json.dumps(summary['routes'],sort_keys=True)))
    with (folder/'aggregate.csv').open(newline='',encoding='utf-8') as f:
        require(set(row['arm'] for row in csv.DictReader(f))==set(ARMS))
    print('VERIFIED_AGGREGATE',json.dumps(report,allow_nan=False,sort_keys=True),flush=True)
    print('MANIFEST_SHA256',sha((folder/'manifest.json').read_bytes()),flush=True)

if __name__=='__main__':
    run()
