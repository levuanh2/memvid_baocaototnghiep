"""Offline normalized interface. Trust inputs must be verified outside the backup."""
import hashlib
import json
from datetime import datetime

from evaluation import evidence

PROFILE = 'StudyMap-228-assisted-v1'
DEV, TEST = 'development', 'test'


def require(ok):
    if not ok:
        raise ValueError('Invalid assisted review contract')


def name(value):
    return type(value) is str and bool(value.strip())


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def digest(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False))


def instant(value):
    require(name(value))
    result = datetime.fromisoformat(value)
    require(result.utcoffset() is not None)
    return result


def _authorize(verifier, operation, manifest, dataset_digest, history, freeze, **claims):
    require(callable(verifier))
    require(name(dataset_digest) and len(dataset_digest) == 64
            and all(c in '0123456789abcdef' for c in dataset_digest))
    request = dict(profile=PROFILE, operation=operation, manifest=digest(manifest),
                   dataset_digest=dataset_digest, history=history, freeze=freeze, **claims)
    payload = json.dumps(request, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode()
    try:
        verdict = verifier(payload)
    except Exception:
        raise ValueError('Custodian unavailable') from None
    require(verdict is True)


def admit(ids, manifest, history, freeze=None, *, verifier=None, dataset_digest=None):
    require(type(ids) is list and ids and all(name(key) and key in manifest for key in ids))
    _authorize(verifier, 'admit', manifest, dataset_digest, history, freeze,
               candidates=[(key, manifest[key]['split']) for key in ids])
    return _gate(ids, manifest, history, freeze, dataset_digest)


def _gate(ids, manifest, history, freeze, dataset_digest):
    """Call before loading candidates, including all IDs referenced by restore."""
    require(freeze is None or (type(freeze) is dict and 'verified' not in freeze))
    require(history in ('unknown', 'exposed', 'verified_unexposed'))
    require(type(ids) is list and ids and len(set(ids)) == len(ids))
    for key in ids:
        require(key in manifest and manifest[key]['split'] in (DEV, TEST))
        if manifest[key]['split'] == TEST:
            require(freeze is not None and freeze['manifest'] == digest(manifest))
            require(freeze['development_count'] == 78 and freeze['dataset_digest'] == dataset_digest)
            dev = freeze['dev_receipt']
            require('verified' not in dev and dev['split'] == DEV)
            require(dev['manifest'] == freeze['manifest'] and dev['dataset_digest'] == dataset_digest)
            require(dev['locked_at'] == freeze['dev_locked'] and name(dev['batch']))
            require(freeze['config_digest'] == digest(freeze['config']) and freeze['config'])
            require(instant(freeze['dev_locked']) < instant(freeze['frozen_at']))
    return dict(profile=PROFILE, blind=False, exploratory=True,
                independent_double_review=False, pre_freeze_exposure=history)


def load_candidates(ids, manifest, loader, *, history='unknown', freeze=None,
                    verifier=None, dataset_digest=None):
    """Shared open/restore boundary. Loader receives only admitted IDs."""
    require(type(ids) is list)
    ids = ids.copy()
    status = admit(ids, manifest, history, freeze, verifier=verifier, dataset_digest=dataset_digest)
    return status, [loader(key) for key in ids]


def canonical(item, doc):
    unit = doc['units'][item['unit_id']]
    record = doc['record']
    require(record['canonical_text_sha256'] == sha(record['canonical_text']))
    require(sum(u['locator'] == unit['locator'] for u in record['units']) == 1)
    a, b = item['start_utf16'], item['end_utf16']
    raw = unit['text'].encode('utf-16-le')
    require(type(a) is type(b) is int and 0 <= a < b <= len(raw) // 2)
    start = len(raw[:2*a].decode('utf-16-le'))
    end = len(raw[:2*b].decode('utf-16-le'))
    quote = item['quote']
    require(name(quote) and unit['text'][start:end] == quote)
    span = dict(doc_id=item['doc_id'], locator=unit['locator'], start_offset=start,
                end_offset=end, evidence_text=quote, evidence_text_sha256=sha(quote))
    result = evidence.bridge_span_to_canonical(span, doc_id=item['doc_id'],
                                              source_unit=unit, canonical_record=record)
    evidence.validate_canonical_span(result, record)
    return result


def qrels(span, doc):
    chunks = doc['chunks']
    text = doc['record']['canonical_text']
    for chunk in chunks:
        a, b = chunk['canonical_char_start'], chunk['canonical_char_end']
        require(type(a) is type(b) is int and 0 <= a < b <= len(text))
        require(chunk['doc_id'] == span['doc_id'] and text[a:b] == chunk['text'])
        require(name(chunk['chunk_id']))
    return {row['chunk_id'] for row in evidence.map_span_to_chunks(span, chunks)
            if row['relevant'] is True}


def review(batch, *, manifest, documents, reviewer, receipt, history='unknown', freeze=None,
           verifier=None):
    """One complete split. No filesystem writes, generation, or lock creation."""
    try:
        require('verified' not in batch and 'verified' not in receipt)
        _authorize(verifier, 'review', manifest, batch['dataset_digest'], history, freeze,
                   split=batch['split'], batch=digest(batch), documents=digest(documents),
                   reviewer=reviewer, receipt=receipt)
        return _review(batch, manifest, documents, reviewer, receipt, history, freeze)
    except (TypeError, KeyError, ValueError, AttributeError, IndexError, OverflowError):
        raise ValueError('Invalid or unverified assisted review') from None


def _waterfall(keys, split, receipt, accepted, excluded):
    """Private, complete split. Only the reviewed scope subset may be retrieved."""
    require(not (accepted.keys() & excluded.keys()))
    require(accepted.keys() | excluded.keys() == keys)
    ids = sorted(keys)
    cohort = dict(split=split, manifest=receipt['manifest'], ids=ids)
    counts = dict(accepted=0, rejected=0, unresolved=0)
    outcomes = {}
    for key in ids:
        reason = excluded.get(key)
        if key in accepted:
            state = 'accepted'
        elif reason == 'reject':
            state = 'rejected'
        else:
            require(reason in ('skipped', 'unfinished', 'incomplete_scope',
                               'missing_evidence', 'unmapped_evidence'))
            state = 'unresolved'
        outcomes[key] = dict(state=state, reason=reason)
        counts[state] += 1
    require(sum(counts.values()) == len(ids))
    return dict(cohort=cohort, cohort_digest=digest(cohort), waterfall=outcomes,
                counts=counts, denominator=len(ids))


def _review(batch, manifest, docs, reviewer, receipt, history, freeze):
    require(batch['profile'] == PROFILE and batch['blind'] is False)
    require(name(reviewer) and receipt['reviewer_id'] == reviewer)
    require(receipt['batch'] == digest(batch))
    require(receipt['manifest'] == digest(manifest) and receipt['documents'] == digest(docs))
    require(receipt['dataset_digest'] == batch['dataset_digest'])
    require(name(batch['dataset_digest']) and len(batch['dataset_digest']) == 64
            and all(c in '0123456789abcdef' for c in batch['dataset_digest']))
    locked = instant(receipt['locked_at'])
    scoped = instant(receipt['scope_locked_at'])
    require(scoped < locked and receipt['scope_origin'] == 'independent_task')
    split = batch['split']
    require(split in (DEV, TEST) and receipt['split'] == split)
    require(len(manifest) == 228 and all(name(k) for k in manifest))
    for group, size in ((DEV, 78), (TEST, 150)):
        require(sum(row['split'] == group for row in manifest.values()) == size)
    dev_sources = {r['source_id'] for r in manifest.values() if r['split'] == DEV}
    test_sources = {r['source_id'] for r in manifest.values() if r['split'] == TEST}
    require(dev_sources.isdisjoint(test_sources))
    require(not set(docs).intersection(test_sources if split == DEV else dev_sources))
    keys = {k for k, row in manifest.items() if row['split'] == split}
    rows = batch['rows']
    require(type(rows) is list and len(rows) == len(keys) and {r['id'] for r in rows} == keys)
    status = _gate(list(keys), manifest, history, freeze, batch['dataset_digest'])
    if split == TEST:
        require(receipt['config_digest'] == freeze['config_digest'])
        require(instant(freeze['frozen_at']) < locked)
    accepted, excluded, scopes = {}, {}, {}
    chunk_ids = set()
    for doc in docs.values():
        require(doc['split'] == split)
        for chunk in doc['chunks']:
            require(chunk['chunk_id'] not in chunk_ids)
            chunk_ids.add(chunk['chunk_id'])
    for row in rows:
        key = row['id']
        spec = manifest[key]
        require(row['split'] == split and row['source_id'] == spec['source_id'])
        require(name(spec['source_id']) and spec['source_id'] in docs)
        require(row['origin']['kind'] == 'ai' and digest(row['origin']) == spec['origin_digest'])
        scope = spec['scope']
        require(type(scope) is list and len(set(scope)) == len(scope))
        require(all(name(d) and d in docs for d in scope))
        final = row.get('final')
        if final is None:
            excluded[key] = 'unfinished'
            continue
        require(final['reviewer_id'] == reviewer and final['review_mode'] == 'human_review_of_ai')
        require(type(final['done']) is bool and type(final['skip']) is bool)
        if final['skip'] or not final['done']:
            excluded[key] = 'skipped' if final['skip'] else 'unfinished'
            continue
        when = instant(final['reviewed_at'])
        require(scoped < when <= locked)
        if split == TEST:
            require(instant(freeze['frozen_at']) < when)
        require(final['decision'] in ('accept', 'edit', 'reject') and name(final['reason']))
        if final['decision'] == 'reject':
            excluded[key] = 'reject'
            continue
        if not scope or spec['scope_complete'] is not True:
            excluded[key] = 'incomplete_scope'
            continue
        require(spec['source_id'] in scope and name(final['answer']))
        require(type(final['evidence']) is list)
        if not final['evidence']:
            excluded[key] = 'missing_evidence'
            continue
        spans, relevant = [], set()
        for item in final['evidence']:
            require(item['doc_id'] in scope)
            doc = docs[item['doc_id']]
            span = canonical(item, doc)
            hits = qrels(span, doc)
            if not hits:
                excluded[key] = 'unmapped_evidence'
                break
            spans.append(span)
            relevant.update(hits)
        else:
            scopes[key] = list(scope)
            accepted[key] = dict(answer=final['answer'], spans=spans, qrels=sorted(relevant))
    roster = _waterfall(keys, split, receipt, accepted, excluded)
    return dict(**status, **roster, split=split, total=len(keys), accepted=accepted,
                excluded=excluded, retrieval_scope=scopes, receipt_digest=digest(receipt))
