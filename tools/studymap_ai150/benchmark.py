"""AI-labelled exploratory retrieval, separate from R7. All row data stays local."""
from collections import Counter
from pathlib import Path
import argparse, hashlib, json, math, re, statistics, time, unicodedata
from evaluation.metrics import RETRIEVAL_METRIC_VERSION, retrieval_metrics

BASE = '261cae80113f46e0c5419900fea1bb750e8bcf50'
INPUT = 'c3d0881d12a383bb494c8d7c19f59ba355f386bb0f60a8e3043f728e43981e30'
K = 6
ARMS = ['E'+str(i) for i in range(8)]


def require(ok):
    if not ok:
        raise ValueError('Benchmark contract mismatch')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, separators=(',', ':')).encode())


def chunks(docs):
    out = []
    for doc, text in docs.items():
        words = list(re.finditer(r'\S+', text))
        for i in range(0, len(words), 90):
            a, b = words[i].start(), words[i:i+90][-1].end()
            out.append((doc, len(text[:a].encode('utf-16-le'))//2,
                        len(text[:b].encode('utf-16-le'))//2, text[a:b]))
    return out


def map_row(row, docs, corpus):
    if row['decision'] == 'reject':
        return 'rejected', []
    require(row['decision'] in ('approve', 'edit') and row['done'] is True and row['skip'] is False)
    gold = set()
    for span in row['spans']:
        doc, a, b = span['doc'], span['start'], span['end']
        if doc not in docs:
            return 'unmapped', []
        text = docs[doc].encode('utf-16-le')
        if not (type(a) is type(b) is int and 0 <= a < b <= len(text)//2
                and text[2*a:2*b].decode('utf-16-le') == span['text']):
            return 'unmapped', []
        hits = {i for i, (src, l, h, _) in enumerate(corpus, 1) if src == doc and
                max(l,a) < min(h,b) and text[2*max(l,a):2*min(h,b)].decode('utf-16-le').strip()}
        if not hits:
            return 'unmapped', []
        gold.update(hits)
    if row['status'] not in ('answerable', 'partially_answerable'):
        return 'other_status', []
    return ('eligible', sorted(gold)) if gold else ('missing_evidence', [])


def prepare(path):
    raw = path.read_bytes()
    require(sha(raw) == INPUT)
    data = json.loads(raw)
    require(data['human_reviewer_count'] == 0 and data['blind'] is False)
    docs = {d['id']:d['text'] for d in data['documents'] if d['split'] == 'test'}
    require(len(docs) == 5 and all(sha(d['text'].encode()) == d['sha'] for d in data['documents']))
    corpus = chunks(docs)
    test = {k:v for k,v in data['final'].items() if v['split'] == 'test'}
    require(len(test) == 150 and len(corpus) == 39)
    queries = {k:test[k]['query'] for k in sorted(test)}
    require(all(type(q) is str and q.strip() for q in queries.values()))
    labels = {k:map_row(test[k],docs,corpus) for k in queries}
    counts = Counter(v[0] for v in labels.values())
    lock = dict(profile='AI-labelled exploratory', human_reviewer_count=0, blind=False,
                integration=BASE, input_sha256=INPUT, roster=digest(list(queries)), mapping=digest(labels),
                chunk_digest=digest(corpus), scope='all five Test documents', queries=len(queries),
                scope_digest=digest(list(docs)), chunks=len(corpus), counts=dict(counts),
                status_counts=dict(Counter(r['status'] for r in test.values())),
                chunking='90 whitespace words, stride 90, input order, 1-based IDs',
                evidence='exact UTF16 quote; proxy qrels by nonblank intersection',
                metric=RETRIEVAL_METRIC_VERSION, k=K, candidate_k=20, rrf_constant=60,
                source_locked=data['locked'], latency='sum of measured stage ms, excludes model/index load',
                source_hashes={p.name:sha(p.read_bytes()) for p in sorted(Path(__file__).parent.glob('*.py'))
                               if p.name in ('benchmark.py','neural.py','stages.py','resume_guard.py')})
    return lock, queries, labels, [c[3] for c in corpus]


def tokens(text):
    return re.findall(r'\w+', unicodedata.normalize('NFC',text).casefold())


def bm25(corpus):
    tf = [Counter(tokens(t)) for t in corpus]
    df = Counter(w for counts in tf for w in counts)
    avg = statistics.mean(c.total() for c in tf)
    def search(query):
        words = list(dict.fromkeys(tokens(query)))
        scores = {}
        for i, c in enumerate(tf, 1):
            norm = 1.5 * (0.25 + 0.75*c.total()/avg)
            v = sum(math.log((len(tf)+1)/(df[w]+0.5))*c[w]*2.5/(c[w]+norm)
                    for w in words if w in c)
            if v:
                scores[i] = v
        return sorted(scores, key=lambda i:(-scores[i],i))[:20]
    return search


def store(path, data):
    with path.open('x', encoding='utf8') as f:
        json.dump(data, f, sort_keys=True, allow_nan=False)


def run(path, out, arm):
    lock, queries, labels, corpus = prepare(path)
    frozen = out/'lock.json'
    if not frozen.exists():
        store(frozen, lock)
    require(json.loads(frozen.read_text()) == lock)
    target = out/(arm+'.json')
    require(not target.exists())
    from stages import stage
    from resume_guard import checkpoint, predecessor, receipt, trusted_row, validated_part
    prior_arm = predecessor(arm)
    prior_checkpoint = checkpoint(out, prior_arm, lock, labels) if prior_arm else None
    binding = receipt(arm, lock, prior_checkpoint)
    previous = prior_checkpoint['value']['rows'] if prior_checkpoint else None
    search = stage(arm, corpus)
    rows = {}
    for key, query in queries.items():
        part_path = out/(arm+'-'+sha(key.encode())+'.part')
        before = previous[key] if previous is not None else None
        if part_path.exists() or part_path.is_symlink():
            rows[key] = validated_part(part_path, key=key, arm=arm, binding=binding,
                                       before=before, label=labels[key], lock=lock)
            continue
        prior = before or {}
        start = time.perf_counter_ns()
        pool = search(query, tuple(prior.get('pool', ())))
        elapsed = (time.perf_counter_ns()-start)/1e6
        require(type(pool) is list and len(pool) <= 20)
        require(all(type(i) is int and 1 <= i <= len(corpus) for i in pool))
        ranked = pool[:K]
        state, gold = labels[key]
        scores = retrieval_metrics(ranked,set(gold),K,metric_version=lock['metric']) if gold else None
        rows[key] = dict(rank=ranked, pool=pool, ms=elapsed+prior.get('ms',0),
                         stage_ms=elapsed, state=state, scores=scores)
        rows[key] = trusted_row(rows[key], arm=arm, before=before, label=labels[key], lock=lock)
        store(part_path, dict(arm=arm, key=key, binding=digest(binding), row=rows[key]))
    require(len(rows) == lock['queries'])
    store(target, dict(arm=arm, lock=digest(lock), binding=binding, rows=rows,
                       code_sha256=sha(Path(__file__).read_bytes())))
    print(arm, lock['counts'], aggregate(rows))


def aggregate(rows):
    scores = [v['scores'] for v in rows.values() if v['scores'] is not None]
    times = sorted(v['ms'] for v in rows.values())
    return dict({k:statistics.mean(s[k] for s in scores)
                 for k in ['recall@6','precision@6','mrr','ndcg@6']},
                hit6=statistics.mean(s['mrr']>0 for s in scores),
                top1=sum(s['mrr']==1 for s in scores), n=len(scores),
                p50_ms=statistics.median(times), p95_ms=times[math.ceil(.95*len(times))-1])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('input',type=Path)
    p.add_argument('private_dir',type=Path)
    p.add_argument('arm',choices=ARMS)
    args = p.parse_args()
    run(args.input,args.private_dir,args.arm)
