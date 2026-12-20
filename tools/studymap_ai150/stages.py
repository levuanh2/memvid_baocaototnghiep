"""Replay a locked, ordered pool. A stage never receives review or qrel data."""
from benchmark import bm25


def rrf(first, second):
    scores = {}
    for ranked in (first,second):
        for rank,i in enumerate(ranked,1):
            scores[i] = scores.get(i,0) + 1/(60+rank)
    return sorted(scores,key=lambda i:(-scores[i],i))[:20]


def stage(arm, corpus):
    if arm == 'E0':
        lex = bm25(corpus)
        return lambda q, _:lex(q)
    if arm == 'E1':
        from neural import dense
        search = dense(corpus)
        return lambda q, _:search(q)
    if arm not in ('E2','E3','E4'):
        raise ValueError('Unsupported arm, no score')
    if arm=='E2':
        lex = bm25(corpus)
        return lambda q,pool:rrf(lex(q),pool)
    if arm=='E3':
        from neural import reranker
        return reranker(corpus)
    from neural import nli_filter
    filter_ids = nli_filter(corpus)
    return lambda q,pool:filter_ids(pool)
