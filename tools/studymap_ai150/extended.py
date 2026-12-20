"""Offline retrieval-path CRAG, Memory Tree and private pre-review handoff."""
import argparse
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from types import SimpleNamespace

from benchmark import (aggregate, bm25, chunks, digest, prepare, require, retrieval_metrics,
                       sha, store)
from neural import ROOT, check, dense, nli_filter, reranker
from policies import bind
from report import validate
from resume_guard import checkpoint
from stages import rrf

QWEN = 'Qwen/Qwen2.5-7B-Instruct-GGUF@bb5d59e06d9551d752d08b292a50eb208b07ab1f'
GGUF = ['dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db',
        '539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a']
LLAMA = '3b6bb9bc57d086af53a81d1a54bd1c1adc63b72a4cdc70811b2f5cf2c3d88a8a'


@lru_cache(maxsize=1)
def verified_llama():
    binary=Path(os.environ['LLAMA_COMPLETION']).resolve(strict=True)
    files=[ROOT/f'qwen2.5-7b-instruct-q4_k_m-0000{i}-of-00002.gguf' for i in (1,2)]
    for path, expected in zip([binary]+files,[LLAMA]+GGUF):
        with path.open('rb') as f:
            require(hashlib.file_digest(f,'sha256').hexdigest()==expected)
    return binary,files[0].resolve()


def local_completion(private, system, user, limit):
    binary,model=verified_llama()
    require('<|im_' not in user and '<|endoftext|>' not in user)
    prompt=(f'<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n'
            f'{user}<|im_end|>\n<|im_start|>assistant\n')
    with tempfile.TemporaryDirectory(dir=private) as tmp:
        path=Path(tmp)/'input'
        path.write_text(prompt,encoding='utf8')
        result=subprocess.run([str(binary),'-m',str(model),'-f',str(path),'-no-cnv',
             '--no-display-prompt','--no-warmup','-c','4096','-t','6','-n',str(limit),
             '--temp','0','-s','42','--no-escape','--color','off'],
             env={'HOME':tmp,'HF_HUB_OFFLINE':'1','LC_ALL':'C.UTF-8'},
             stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=900)
        require(result.returncode==0)
        text=result.stdout.decode('utf8').split('<|im_end|>')[0].strip()
        require(text and prompt not in text)
        return text


def grade(policy,query,ids,corpus):
    return policy.grade_documents(query,[corpus[i-1] for i in ids],
                                  relevance_threshold=.25,wrong_floor=.10)


def crag(queries,prior,corpus,private):
    policy=bind()
    state={k:dict(text=q, rank=prior[k]['rank'],ms=prior[k]['ms'],rewrites=0)
           for k,q in queries.items()}
    for round_no in range(3):
        pending=[]
        for k,item in state.items():
            if item.get('grade')=='correct':
                continue
            start=time.perf_counter()
            item['grade']=grade(policy,item['text'],item['rank'],corpus)
            item['ms']+=(time.perf_counter()-start)*1000
            if item['grade']!='correct' and round_no<2:
                pending.append(k)
        if not pending:
            break
        verified_llama()
        for k in pending:
            item=state[k]
            start=time.perf_counter()
            old=item['text'].strip()
            rewritten=local_completion(private,policy._SYS,old,96)
            item['text']=rewritten if rewritten.lower()!=old.lower() else old
            item['rewrites']+=1
            item['ms']+=(time.perf_counter()-start)*1000
        # Unload each CPU model before loading the next one.
        lex=bm25(corpus)
        for factory in (dense,reranker,nli_filter):
            apply=factory(corpus)
            for k in pending:
                item=state[k]
                start=time.perf_counter()
                q=item['text']
                if factory is dense:
                    item['rank']=rrf(lex(q),apply(q))
                elif factory is reranker:
                    item['rank']=apply(q,item['rank'])
                else:
                    item['rank']=apply(item['rank'])
                item['ms']+=(time.perf_counter()-start)*1000
            del apply
    for row in state.values():
        del row['text']
    return state


def nodes_for(docs,private):
    def ask(text,system_prompt,**unused):
        return local_completion(private,system_prompt,text,256)
    policy=bind(ask_ai=ask,SLM_MODEL_NAME=QWEN)
    nodes=[]
    catalog={str(i):dict(source_stem=src,chunk_id=i,text=text)
             for i,(src,_,_,text) in enumerate(chunks(docs),1)}
    for offset,src in enumerate(docs):
        group=[v for v in catalog.values() if v['source_stem']==src]
        parts=policy._simple_section_group(group)
        for j,ids in enumerate([[c['chunk_id'] for c in group]]+[p['chunk_ids'] for p in parts]):
            level='section' if j else 'document'
            texts=[]
            for i in ids:
                t=catalog[str(i)]['text'].strip()
                if texts and sum(map(len,texts))+len(t)>(4000 if j else 8000):
                    break
                texts.append(t)
            summary=policy._llm_summarize_for_memory('\n\n'.join(texts),level=level)
            nodes.append(dict(source_stem=src,memory_id=f'{offset}-{j}',type=level,
                              summary=summary,chunk_refs=ids,
                              children=[] if j else [f'{offset}-{i+1}' for i in range(len(parts))]))
    return catalog,nodes


def memory(queries,prior,docs,private):
    import numpy as np
    import faiss
    import onnxruntime as ort
    from tokenizers import Tokenizer
    catalog,nodes=nodes_for(docs,private)
    check('0')
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=6
    opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    session=ort.InferenceSession(str(ROOT/'0/onnx/model.onnx'),opts,providers=['CPUExecutionProvider'])
    tok=Tokenizer.from_file(str(ROOT/'0/tokenizer.json'))
    tok.enable_truncation(max_length=512)
    def encode(values,**kwargs):
        t=tok.encode(values[0])
        vec=session.run(['sentence_embedding'],{'input_ids':np.array([t.ids],dtype='int64'),
            'attention_mask':np.array([t.attention_mask],dtype='int64')})[0]
        require(np.isfinite(vec).all() and np.linalg.norm(vec)>0)
        faiss.normalize_L2(vec)
        return vec
    index=faiss.IndexFlatL2(1024)
    for node in nodes:
        index.add(encode([node['summary']]))
    policy=bind(_load_memory_index=lambda:(index,{'nodes':nodes}),
                _load_memory_trees=lambda:[{'nodes':nodes}],_load_index_meta=lambda:catalog,
                _require_mem_model=lambda:SimpleNamespace(encode=encode))
    state={}
    for key,q in queries.items():
        start=time.perf_counter()
        candidates=policy.find_memory_candidates(q,top_k=5)
        use=bool(candidates and candidates['route']=='memory')
        ids=[int(i) for i in candidates['evidence_chunk_ids'][:6]] if use else prior[key]['rank']
        elapsed=(time.perf_counter()-start)*1000
        state[key]=dict(rank=ids,ms=elapsed+(0 if use else prior[key]['ms']),fallback=not use)
    return state


def extended(source,private,arm):
    lock,queries,labels,corpus=prepare(source)
    require(json.loads((private/'lock.json').read_text())==lock)
    prior_arm='E'+str(int(arm[1])-1)
    prior_record = (checkpoint(private, prior_arm, lock, labels)['value'] if arm=='E5'
                    else json.loads((private/(prior_arm+'.json')).read_text()))
    previous=validate(prior_record,prior_arm,lock,labels)
    prior={k:dict(rank=r['rank'],ms=r['ms']) for k,r in previous.items()}
    extra=dict(qwen=QWEN,weights=GGUF,runtime=LLAMA,base=digest(lock),
               code={n:sha(Path(__file__).with_name(n).read_bytes()) for n in ('policies.py','extended.py')})
    extra_path=private/'extended-lock.json'
    if not extra_path.exists():
        require(arm=='E5')
        store(extra_path,extra)
    require(json.loads(extra_path.read_text())==extra)
    if arm=='E5':
        state=crag(queries,prior,corpus,private)
    elif arm=='E6':
        docs={d['id']:d['text'] for d in json.loads(source.read_bytes())['documents'] if d['split']=='test'}
        state=memory(queries,prior,docs,private)
    else:
        require(arm=='E7')
        # An evidence review queue only. No generated answer or human outcome.
        state={}
        queue=[]
        for k,q in queries.items():
            start=time.perf_counter()
            ids=prior[k]['rank']
            queue.append(dict(query_id=k,query=q,evidence_ids=ids,
                              state='awaiting_real_human_review',reviewer_action=None))
            state[k]=dict(rank=ids,ms=prior[k]['ms']+(time.perf_counter()-start)*1000)
        store(private/'PRE_REVIEW.json',queue)
    require(set(state)==set(labels))
    for key,row in state.items():
        status,gold=labels[key]
        row.update(pool=row['rank'],state=status,scores=retrieval_metrics(
            row['rank'],set(gold),6,metric_version=lock['metric']) if gold else None)
    result=dict(arm=arm,lock=digest(lock),extension=digest(extra),rows=state)
    validate(result,arm,lock,labels)
    store(private/(arm+'.json'),result)
    print(arm,aggregate(state))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('private',type=Path)
    parser.add_argument('arm',choices=['E5','E6','E7'])
    args=parser.parse_args()
    extended(args.source,args.private,args.arm)
