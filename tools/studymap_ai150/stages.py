"""Replay a locked, ordered pool. A stage never receives review or qrel data."""
import json
from benchmark import bm25, digest, require


def rrf(first, second):
    scores = {}
    for ranked in (first,second):
        for rank,i in enumerate(ranked,1):
            scores[i] = scores.get(i,0) + 1/(60+rank)
    return sorted(scores,key=lambda i:(-scores[i],i))[:20]


def stage(arm, corpus, out, lock, queries):
    if arm == 'E0':
        lex = bm25(corpus)
        return lambda q, _:lex(q), None
    if arm == 'E1':
        from neural import dense
        search = dense(corpus)
        return lambda q, _:search(q), None
    if arm not in ('E2','E3','E4'):
        raise ValueError('Unsupported arm, no score')
    prior = 'E'+str(int(arm[1])-1)
    record = json.loads((out/(prior+'.json')).read_text())
    require(record['arm']==prior and record['lock']==digest(lock))
    rows = record['rows']
    require(set(rows)==set(queries))
    previous = {k:dict(pool=r['pool'],ms=r['ms']) for k,r in rows.items()}
    if arm=='E2':
        lex = bm25(corpus)
        return lambda q,pool:rrf(lex(q),pool),previous
    if arm=='E3':
        from neural import reranker
        return reranker(corpus),previous
    from neural import nli_filter
    filter_ids = nli_filter(corpus)
    return lambda q,pool:filter_ids(pool),previous
