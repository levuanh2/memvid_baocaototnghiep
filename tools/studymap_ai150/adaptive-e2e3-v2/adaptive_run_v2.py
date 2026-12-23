"""Adaptive E2/E3 v2: real three-configuration CPU run with per-query, per-repetition rows.

Same retrieval contract as adaptive-e2e3-v1 (tools/studymap_ai150/adaptive-e2e3-v1/adaptive_run.py):
BM25 (k1=1.5, b=0.75) + BGE-M3 dense (1024-d, L2, FAISS IndexFlatIP) + RRF (60), pool <= 20,
top-6, optional BGE reranker v2-m3 (batch 5, max length 512). No answer cache, no rewrite,
no generation. The Adaptive arm runs the adaptive-e2e3-v1 policy on the query text only.

What v2 adds: every stage is timed separately with perf_counter_ns, every row is written to a
private JSONL checkpoint (resumable, never overwritten), the quality pass checks each instrumented
stage against the v1 functions, and the latency pass repeats every query x configuration with
balanced execution orders and a recorded shuffle seed.

All row files hold query ids, candidate ids and labels and stay in the private directory.
Only tools/studymap_ai150/adaptive-e2e3-v2/export_public.py writes anonymised files for Git.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import os
import random
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import mean
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
REPO = TOOL.parent.parent

CONFIGS = ('Fixed E2', 'Fixed E3', 'Adaptive')
PERMUTATIONS = list(itertools.permutations(CONFIGS))
POLICY_SHA256 = 'aaceb87d644558cb513e866d4c3c16c9222ccd77621016b3abe69f6718549ddf'
SHADOW_SHA256 = '831190a4511bbeeb33b388c62891f03369ffe2ddd777d0a379c23eecea366f8d'
METRICS_SHA256 = 'eae88db2da657cc4ef63423b6dfc1fe05dc00089d3f7eb32caf53c1d361f9c49'
INPUT_SHA256 = 'c3d0881d12a383bb494c8d7c19f59ba355f386bb0f60a8e3043f728e43981e30'
V1_MANIFEST = TOOL / 'adaptive-e2e3-v1' / 'benchmark_manifest.json'
CHECKPOINT_MANIFEST = TOOL / 'checkpoint-e2' / 'benchmark_manifest.json'
RULES = ('ambiguous', 'follow_up', 'comparison', 'multi_intent', 'multi_document', 'multi_entity',
         'explanation', 'summary', 'single_source_lookup', 'uncertain_intent', 'classifier_error')
K = 6
POOL = 20


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(value) -> str:
    return sha(json.dumps(value, sort_keys=True, separators=(',', ':')).encode())


def require(ok, message='v2 contract mismatch'):
    if not ok:
        raise ValueError(message)


def offline():
    def audit(event, args):
        if event in {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname', 'socket.sendto'}:
            raise RuntimeError('offline benchmark: network disabled')
    sys.addaudithook(audit)


# --- instrumented stages; each one is checked against the v1 function in the quality pass ----------

def tokens(text):
    return re.findall(r'\w+', unicodedata.normalize('NFC', text).casefold())


def bm25_scored(corpus):
    """Same arithmetic and tie-break as benchmark.bm25, also returning the scores."""
    from collections import Counter as C
    import statistics
    tf = [C(tokens(t)) for t in corpus]
    df = C(w for counts in tf for w in counts)
    avg = statistics.mean(c.total() for c in tf)

    def search(query):
        words = list(dict.fromkeys(tokens(query)))
        scores = {}
        for i, c in enumerate(tf, 1):
            norm = 1.5 * (0.25 + 0.75 * c.total() / avg)
            v = sum(math.log((len(tf) + 1) / (df[w] + 0.5)) * c[w] * 2.5 / (c[w] + norm)
                    for w in words if w in c)
            if v:
                scores[i] = v
        ranked = sorted(scores, key=lambda i: (-scores[i], i))[:POOL]
        return ranked, [scores[i] for i in ranked]
    return search


def rrf_scored(first, second):
    """Same as stages.rrf, also returning the fused scores."""
    scores = {}
    for ranked in (first, second):
        for rank, i in enumerate(ranked, 1):
            scores[i] = scores.get(i, 0) + 1 / (60 + rank)
    pool = sorted(scores, key=lambda i: (-scores[i], i))[:POOL]
    return pool, [scores[i] for i in pool]


def dense_split(corpus, root, ort_threads, faiss_threads):
    """neural.dense with embedding and FAISS search exposed as two timed calls."""
    import faiss
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    faiss.omp_set_num_threads(faiss_threads)
    options = ort.SessionOptions()
    options.intra_op_num_threads = ort_threads
    options.inter_op_num_threads = 1
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    model = ort.InferenceSession(str(root / '0/onnx/model.onnx'), options, providers=['CPUExecutionProvider'])
    tokenizer = Tokenizer.from_file(str(root / '0/tokenizer.json'))
    tokenizer.enable_padding(pad_id=1, pad_token='<pad>')
    tokenizer.enable_truncation(max_length=512)
    mapping = {'input_ids': 'ids', 'attention_mask': 'attention_mask', 'token_type_ids': 'type_ids'}

    def embed(texts):
        batch = tokenizer.encode_batch(texts)
        feeds = {x.name: np.asarray([getattr(t, mapping[x.name]) for t in batch], dtype=np.int64)
                 for x in model.get_inputs()}
        out = model.run(None, feeds)
        vectors = next((x for x in out if x.shape == (len(batch), 1024)), None)
        if vectors is None:
            vectors = next(x for x in out if x.ndim == 3 and x.shape[-1] == 1024)[:, 0, :]
        vectors = np.ascontiguousarray(vectors, dtype='float32')
        require(np.isfinite(vectors).all() and (np.linalg.norm(vectors, axis=1) > 0).all())
        faiss.normalize_L2(vectors)
        return vectors

    index = faiss.IndexFlatIP(1024)
    for start in range(0, len(corpus), 4):
        index.add(embed(corpus[start:start + 4]))
    require(index.ntotal == len(corpus))

    def search(vector):
        scores, ids = index.search(vector, len(corpus))
        top = sorted(zip(scores[0].tolist(), ids[0].tolist()), key=lambda t: (-t[0], t[1]))[:POOL]
        return [int(i) + 1 for _, i in top], [float(s) for s, _ in top]
    return embed, search


def reranker_scored(corpus, predict):
    """neural.reranker with scores and batch count exposed."""
    def rerank(query, pool):
        scores, batches = [], 0
        for start in range(0, len(pool), 5):
            scores.extend(predict([(query, corpus[i - 1]) for i in pool[start:start + 5]]))
            batches += 1
        order = sorted(zip(scores, pool), key=lambda pair: (-pair[0], pair[1]))
        return [i for _, i in order][:K], [float(s) for s, _ in order][:K], dict(zip(pool, scores)), batches
    return rerank


# --- data ------------------------------------------------------------------------------------------

def load(input_path: Path, synthetic: bool):
    import benchmark
    raw = input_path.read_bytes()
    if synthetic:
        benchmark.INPUT = sha(raw)  # synthetic pipeline check only; flagged in every row
    else:
        require(sha(raw) == INPUT_SHA256, 'input SHA-256 does not match the v1 manifest')
    lock, queries, labels, corpus_texts = benchmark.prepare(input_path)
    data = json.loads(raw)
    docs = {d['id']: d['text'] for d in data['documents'] if d['split'] == 'test'}
    chunk_docs = [c[0] for c in benchmark.chunks(docs)]
    final = data['final']
    dev = sum(1 for v in final.values() if v.get('split') != 'test')
    statuses = {k: final[k].get('status') for k in queries}
    type_field = next((f for f in ('question_type', 'type', 'category', 'kind') if all(f in final[k] for k in queries)), None)
    qtypes = {k: (final[k][type_field] if type_field else None) for k in queries}
    facts = dict(dev_queries=dev, test_queries=len(queries), test_documents=len(docs), chunks=len(corpus_texts),
                 status_counts=dict(Counter(statuses.values())), eligibility=dict(Counter(v[0] for v in labels.values())),
                 type_field=type_field)
    return lock, queries, labels, corpus_texts, chunk_docs, statuses, qtypes, facts


def check_lock(lock, facts, synthetic):
    expected = dict(dev_queries=78, test_queries=150, test_documents=5, chunks=39)
    for key, value in expected.items():
        require(facts[key] == value, f'{key}: expected {value}, found {facts[key]}')
    require(facts['status_counts'].get('answerable') == 116 and facts['status_counts'].get('partially_answerable') == 7)
    require(facts['eligibility'].get('eligible') == 123 and facts['eligibility'].get('other_status') == 27)
    if synthetic:
        return []
    differences = []
    for manifest_path in (CHECKPOINT_MANIFEST, V1_MANIFEST):
        manifest = json.loads(manifest_path.read_text())
        for field in ('input_sha256', 'roster', 'mapping', 'chunk_digest', 'scope_digest', 'queries', 'chunks',
                      'counts', 'metric', 'k', 'candidate_k', 'rrf_constant'):
            if field in manifest and lock.get(field) != manifest[field]:
                differences.append(dict(manifest=manifest_path.name, field=field, v1=manifest[field], v2=lock.get(field)))
    require(not differences, 'lock differs from v1: ' + json.dumps(differences))
    return differences


def verify_sources(policy_root: Path):
    files = {'BE/app/domains/retrieval/adaptive_profile.py': POLICY_SHA256,
             'BE/evaluation/round4_shadow.py': SHADOW_SHA256,
             'BE/evaluation/metrics.py': METRICS_SHA256}
    found = {name: sha((policy_root / name).read_bytes()) for name in files}
    require(found == files, 'policy/metric source SHA-256 mismatch: ' + json.dumps(found))
    return found


# --- checkpoint ------------------------------------------------------------------------------------

class Checkpoint:
    """Append-only JSONL. A key is written once; a duplicate or foreign run id stops the run."""

    def __init__(self, path: Path, run_id: str):
        self.path, self.run_id, self.rows = path, run_id, {}
        if path.exists():
            with path.open(encoding='utf-8') as f:
                for line_no, line in enumerate(f, 1):
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        # Only a torn final line from an interrupted write may be dropped.
                        rest = f.read()
                        require(not rest.strip(), f'corrupt checkpoint line {line_no}')
                        break
                    require(row['run_id'] == run_id, 'checkpoint belongs to another run')
                    require(row['key'] not in self.rows, f'duplicate checkpoint key {row["key"]}')
                    self.rows[row['key']] = row
            self._truncate_torn_tail()
        self.f = path.open('a', encoding='utf-8')

    def _truncate_torn_tail(self):
        data = self.path.read_bytes()
        if data and not data.endswith(b'\n'):
            self.path.write_bytes(data[:data.rfind(b'\n') + 1])

    def __contains__(self, key):
        return key in self.rows

    def add(self, row):
        require(row['key'] not in self.rows, f'duplicate key {row["key"]}')
        self.f.write(json.dumps(row, sort_keys=True, allow_nan=False, ensure_ascii=False) + '\n')
        self.f.flush()
        os.fsync(self.f.fileno())
        self.rows[row['key']] = row


# --- one measured retrieval ------------------------------------------------------------------------

def measure(config, query, stages, choose_profile):
    bm25, embed, dsearch, rerank = stages
    row = dict(routing_ms=None, bm25_ms=None, embedding_ms=None, dense_search_ms=None, fusion_ms=None,
               reranking_ms=None, reranker_invoked=False, reranker_batch_count=0, success=False, error_type=None,
               detected_intent=None, decision_reason=None)
    t0 = perf_counter_ns()
    try:
        if config == 'Adaptive':
            t = perf_counter_ns()
            decision = choose_profile(query, source_count=None)
            row['routing_ms'] = (perf_counter_ns() - t) / 1e6
            route = decision.profile
            row['detected_intent'], row['decision_reason'] = decision.intent, decision.reason
        else:
            route = 'FAST' if config == 'Fixed E2' else 'QUALITY'
            row['decision_reason'] = 'fixed_configuration'
        require(route in ('FAST', 'QUALITY'))
        t = perf_counter_ns(); lex, lex_scores = bm25(query); row['bm25_ms'] = (perf_counter_ns() - t) / 1e6
        t = perf_counter_ns(); vector = embed([query]); row['embedding_ms'] = (perf_counter_ns() - t) / 1e6
        t = perf_counter_ns(); dense, dense_scores = dsearch(vector); row['dense_search_ms'] = (perf_counter_ns() - t) / 1e6
        t = perf_counter_ns(); pool, rrf = rrf_scored(lex, dense); row['fusion_ms'] = (perf_counter_ns() - t) / 1e6
        require(len(set(pool)) == len(pool) <= POOL)
        rerank_scores = None
        if not pool:
            top, status = [], 'no_match'
        elif route == 'FAST':
            top, status = pool[:K], 'ok'
        else:
            t = perf_counter_ns()
            top, _, by_id, batches = rerank(query, pool)
            row['reranking_ms'] = (perf_counter_ns() - t) / 1e6
            row.update(reranker_invoked=True, reranker_batch_count=batches)
            rerank_scores = [by_id[i] for i in pool]
            require(len(top) == min(len(pool), K) and set(top) <= set(pool))
            status = 'ok'
        row.update(success=True, query_status=status, selected_route=route, bm25_ids=lex, bm25_scores=lex_scores,
                   dense_ids=dense, dense_scores=dense_scores, candidate_ids=pool, candidate_scores=rrf,
                   ranked_ids_before_reranking=pool, ranked_ids_after_reranking=top if route == 'QUALITY' else None,
                   rerank_scores=rerank_scores, top6_ids=top, candidate_count=len(pool))
    except (RuntimeError, ValueError, OSError) as exc:
        row.update(query_status='error', error_type=type(exc).__name__, selected_route=row.get('selected_route'),
                   candidate_ids=[], candidate_scores=[], top6_ids=[], candidate_count=0)
    row['total_latency_ms'] = (perf_counter_ns() - t0) / 1e6
    parts = [row[k] for k in ('routing_ms', 'bm25_ms', 'embedding_ms', 'dense_search_ms', 'fusion_ms', 'reranking_ms')]
    row['unattributed_ms'] = row['total_latency_ms'] - sum(p for p in parts if p is not None)
    return row


def score(row, gold, eligible, metric):
    from evaluation.metrics import retrieval_metrics
    keys = ('recall_at_6', 'precision_at_6', 'mrr_at_6', 'ndcg_at_6', 'hit_at_6', 'top1_relevant')
    if not eligible:
        return dict.fromkeys(keys)
    s = retrieval_metrics(row['top6_ids'], set(gold), K, metric_version=metric)
    return dict(recall_at_6=s['recall@6'], precision_at_6=s['precision@6'], mrr_at_6=s['mrr'],
                ndcg_at_6=s['ndcg@6'], hit_at_6=int(s['mrr'] > 0), top1_relevant=int(s['mrr'] == 1))


# --- runner ----------------------------------------------------------------------------------------

def environment(args):
    import platform
    import importlib.metadata as md
    env = dict(platform=platform.platform(), python=platform.python_version(), machine=platform.machine(),
               logical_cpus=os.cpu_count(), affinity_cpus=len(os.sched_getaffinity(0)))
    try:
        info = Path('/proc/cpuinfo').read_text()
        env['cpu_model'] = next(l.split(':', 1)[1].strip() for l in info.splitlines() if l.startswith('model name'))
        cores = {(l1, l2) for l1, l2 in re.findall(r'physical id\s*:\s*(\d+).*?core id\s*:\s*(\d+)', info, re.S)}
        env['physical_cores'] = len(cores) or None
        env['cpu_flags_avx512'] = 'avx512f' in info
    except (OSError, StopIteration):
        pass
    try:
        mem = Path('/proc/meminfo').read_text()
        env['ram_gib'] = round(int(re.search(r'MemTotal:\s+(\d+)', mem)[1]) / 2**20, 2)
    except (OSError, TypeError):
        pass
    for name in ('cpu.max', 'memory.max'):
        p = Path('/sys/fs/cgroup') / name
        env['cgroup_' + name.replace('.', '_')] = p.read_text().strip() if p.exists() else None
    env['packages'] = {}
    for name in ('torch', 'onnxruntime', 'numpy', 'faiss-cpu', 'transformers', 'tokenizers', 'safetensors'):
        try:
            env['packages'][name] = md.version(name)
        except md.PackageNotFoundError:
            env['packages'][name] = None
    env['threads'] = dict(onnxruntime_intra_op=args.ort_threads, onnxruntime_inter_op=1, torch=args.torch_threads,
                          faiss_omp=args.faiss_threads, tokenizers_parallelism=os.environ.get('TOKENIZERS_PARALLELISM'),
                          omp_num_threads=os.environ.get('OMP_NUM_THREADS'), mkl_num_threads=os.environ.get('MKL_NUM_THREADS'))
    env['inference'] = dict(dtype='float32', onnx_graph_optimization='ORT_DISABLE_ALL', torch_mode='inference_mode',
                            provider='CPUExecutionProvider', reranker_batch_size=5, max_length=512,
                            embedding_batch_corpus=4, embedding_batch_query=1)
    return env


def code_hashes():
    """SHA-256 of the v2 code and the v1 modules it imports; part of the run lock."""
    names = sorted(p for p in HERE.glob('*.py') if not p.name.startswith('test_'))
    out = {p.name: sha(p.read_bytes()) for p in names}
    out.update({f'../{n}': sha((TOOL / n).read_bytes()) for n in ('benchmark.py', 'neural.py', 'stages.py')})
    return out


def fingerprint(env):
    """Environment facts that must not change between sessions of one run."""
    keys = ('python', 'machine', 'cpu_model', 'logical_cpus', 'affinity_cpus', 'physical_cores', 'ram_gib',
            'cgroup_cpu_max', 'cgroup_memory_max', 'packages', 'threads', 'inference')
    return {k: env.get(k) for k in keys}


def policy_decisions(queries, choose_profile):
    """Route every query from its text alone. No label, status or retrieval result is an input."""
    return {k: choose_profile(q, source_count=None) for k, q in queries.items()}


def latency_plan(ck_rows, reps, n_queries, session_id):
    """Pick repetition ids so that `reps` repetitions are complete and each comes from one session.

    A repetition left partial by an earlier session is abandoned (its rows stay in the file, marked by
    the session log) and a new repetition id is run, so no repetition mixes warm states.
    Returns (ids to run, complete ids, abandoned ids)."""
    per = {}
    for r in ck_rows.values():
        per.setdefault(r['repetition_id'], []).append(r)
    complete, abandoned = [], []
    for rep, rows in sorted(per.items()):
        sessions = {r['session_id'] for r in rows}
        if len(rows) == n_queries * 3 and len(sessions) == 1:
            complete.append(rep)
        elif session_id not in sessions:
            abandoned.append(rep)
        else:
            raise ValueError(f'repetition {rep} is partial in the current session')
    todo, nxt = [], max(per, default=0) + 1
    while len(complete) + len(todo) < reps:
        todo.append(nxt)
        nxt += 1
    return todo, complete[:reps], abandoned


class Once:
    """Build an expensive object the first time it is asked for, never again."""

    def __init__(self):
        self.items, self.builds = {}, Counter()

    def get(self, name, factory):
        if name not in self.items:
            self.items[name] = factory()
            self.builds[name] += 1
        return self.items[name]


def run(args):
    offline()
    synthetic = args.synthetic
    os.environ.update(STUDYMAP_MODELS=str(args.models), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                      HF_HUB_DISABLE_TELEMETRY='1', TOKENIZERS_PARALLELISM='false')
    sys.path[:0] = [str(TOOL), str(args.policy_root / 'BE')]
    sources = verify_sources(args.policy_root)
    lock, queries, labels, corpus, chunk_docs, statuses, qtypes, facts = load(args.input, synthetic)
    check_lock(lock, facts, synthetic)
    import neural
    from app.domains.retrieval.adaptive_profile import POLICY_VERSION, choose_profile
    require(POLICY_VERSION == 'adaptive-e2e3-v1')
    neural.check('0')
    neural.check('1')
    import torch
    out = args.private_dir
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    env = environment(args)
    run_lock = dict(lock_digest=digest(lock), input_sha256=lock['input_sha256'], synthetic=synthetic,
                    seed=args.seed, warmup=args.warmup, sources=sources, code_sha256=code_hashes(),
                    model_pins={k: v for k, v in neural.PINS.items() if k[0] in '01'},
                    environment=fingerprint(env), limit=args.limit)
    run_id = digest(run_lock)[:16]
    lock_path = out / 'run_lock.json'
    if lock_path.exists():
        old = json.loads(lock_path.read_text())
        changed = sorted(k for k in set(old) | set(run_lock) if old.get(k) != run_lock.get(k))
        require(not changed, f'private dir holds a run with different {changed}; use a new directory')
    else:
        lock_path.write_text(json.dumps(run_lock, sort_keys=True, indent=2) + '\n')
    session_id = digest([run_id, os.getpid(), perf_counter_ns(), random.random()])[:12]
    sessions = out / 'sessions.jsonl'

    def log_session(**event):
        with sessions.open('a', encoding='utf-8') as f:
            f.write(json.dumps(dict(session_id=session_id, run_id=run_id, **event), sort_keys=True) + '\n')
            f.flush()
            os.fsync(f.fileno())

    import time
    log_session(event='start', phase=args.phase, utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), pid=os.getpid())
    (out / 'input_lock.json').write_text(json.dumps(lock, sort_keys=True, indent=2) + '\n')
    (out / 'dataset_facts.json').write_text(json.dumps(facts, sort_keys=True, indent=2) + '\n')

    # Model and index setup: outside every timed window.
    bm25 = bm25_scored(corpus)
    embed, dsearch = dense_split(corpus, Path(args.models), args.ort_threads, args.faiss_threads)
    neural.ROOT = Path(args.models)
    predict = neural.classifier('1')
    torch.set_num_threads(args.torch_threads)  # neural.classifier sets 6; restore the run setting
    rerank = reranker_scored(corpus, predict)
    stages = (bm25, embed, dsearch, rerank)
    env['torch_get_num_threads'] = torch.get_num_threads()
    (out / f'environment-{session_id}.json').write_text(json.dumps(env, sort_keys=True, indent=2) + '\n')
    (out / 'environment.json').write_text(json.dumps(env, sort_keys=True, indent=2) + '\n')

    keys = list(queries)
    anon = {k: f'q{i:03d}' for i, k in enumerate(keys, 1)}
    policy = policy_decisions(queries, choose_profile)  # offline, label-free, untimed
    docs_of = {k: sorted({chunk_docs[i - 1] for i in labels[k][1]}) for k in keys}

    def base_row(phase, rep, k, config, order, position, seq):
        state, gold = labels[k]
        return dict(run_id=run_id, session_id=session_id, synthetic=synthetic, phase=phase, repetition_id=rep,
                    query_id=k, anon_id=anon[k], configuration=config, key=f'{phase}|{rep}|{k}|{config}',
                    execution_order='>'.join(order), position_in_order=position, sequence=seq,
                    eligible=state == 'eligible', label_state=state, query_words=len(queries[k].split()),
                    gold_status=statuses[k], label_type=qtypes[k], input_sha256=lock['input_sha256'],
                    relevant_ids=gold, relevance_labels={str(i): 1 for i in gold}, gold_docs=docs_of[k],
                    policy_intent=policy[k].intent, policy_route=policy[k].profile, policy_reason=policy[k].reason,
                    triggered_rule=policy[k].reason, triggered_rule_index=RULES.index(policy[k].reason) + 1)

    def warm(n, phase):
        names = sorted(keys, key=lambda k: digest([phase, k, args.seed]))[:n]
        for i, k in enumerate(names):
            for config in PERMUTATIONS[i % 6]:
                measure(config, queries[k], stages, choose_profile)
        return len(names) * 3

    def one(phase, rep, k, config, order, position, seq, ck):
        row = base_row(phase, rep, k, config, order, position, seq)
        row.update(measure(config, queries[k], stages, choose_profile))
        state, gold = labels[k]
        row.update(score(row, gold, state == 'eligible', lock['metric']) if row['success'] else
                   score(dict(top6_ids=[]), gold, state == 'eligible', lock['metric']))
        ck.add(row)
        return row

    selected = keys[:args.limit] if args.limit else keys
    phases = ['quality', 'latency'] if args.phase == 'all' else [args.phase]
    if 'quality' in phases:
        ck = Checkpoint(out / 'quality.jsonl', run_id)
        warm_count = warm(args.warmup, 'quality')
        once = Once()
        seq = 0
        for i, k in enumerate(selected):
            order = PERMUTATIONS[i % 6]
            for pos, config in enumerate(order, 1):
                seq += 1
                if f'quality|0|{k}|{config}' in ck:
                    continue
                one('quality', 0, k, config, order, pos, seq, ck)
            rows = {c: ck.rows[f'quality|0|{k}|{c}'] for c in CONFIGS}
            check_equivalence(k, queries[k], rows, corpus, policy[k], once, args)
            if (i + 1) % 10 == 0:
                print('quality', i + 1, flush=True)
        require(all(n == 1 for n in once.builds.values()), 'v1 reference objects were built more than once')
        (out / 'quality_done.json').write_text(json.dumps(dict(run_id=run_id, warmup_retrievals=warm_count,
                                                                rows=len(ck.rows), equivalence_builds=dict(once.builds),
                                                                sessions=sorted({r['session_id'] for r in ck.rows.values()})),
                                                           indent=2) + '\n')
        log_session(event='quality_done', rows=len(ck.rows))
    if 'latency' in phases:
        ck = Checkpoint(out / 'latency.jsonl', run_id)
        todo, complete, abandoned = latency_plan(ck.rows, args.reps, len(selected), session_id)
        if abandoned:
            log_session(event='abandoned_repetitions', repetitions=abandoned)
        done_path = out / 'latency_done.json'
        meta = json.loads(done_path.read_text()) if done_path.exists() else dict(run_id=run_id, warmups={}, seeds={})
        for rep in todo:
            meta['warmups'][str(rep)] = warm(args.warmup, f'latency{rep}')
            rng = random.Random(f'{args.seed}:{rep}')
            order_keys = list(selected)
            rng.shuffle(order_keys)
            meta['seeds'][str(rep)] = f'{args.seed}:{rep}'
            seq = 0
            for i, k in enumerate(order_keys):
                order = PERMUTATIONS[(i + rep) % 6]
                for pos, config in enumerate(order, 1):
                    seq += 1
                    one('latency', rep, k, config, order, pos, seq, ck)
                if (i + 1) % 25 == 0:
                    print('latency rep', rep, i + 1, flush=True)
            complete.append(rep)
            log_session(event='repetition_done', repetition=rep)
        meta.update(rows=len(ck.rows), complete_repetitions=sorted(complete), abandoned_repetitions=sorted(
            set(meta.get('abandoned_repetitions', [])) | set(abandoned)), reps_requested=args.reps)
        done_path.write_text(json.dumps(meta, indent=2, sort_keys=True) + '\n')
    log_session(event='end')
    print('V2_RUN_DONE', run_id, flush=True)


def check_equivalence(k, query, rows, corpus, decision, once, args):
    """Instrumented stages must equal the v1 functions and the three configurations must share one pool."""
    import benchmark
    import faiss
    import neural
    import stages as v1stages
    import torch
    e2, e3, ad = rows['Fixed E2'], rows['Fixed E3'], rows['Adaptive']
    if not all(r['success'] for r in rows.values()):
        return
    require(e2['candidate_ids'] == e3['candidate_ids'] == ad['candidate_ids'], f'{k}: pools differ')
    require(ad['selected_route'] == decision.profile, f'{k}: adaptive route differs from policy')
    twin = e2 if ad['selected_route'] == 'FAST' else e3
    require(ad['top6_ids'] == twin['top6_ids'], f'{k}: adaptive rank differs from chosen branch')
    require(e2['top6_ids'] == e2['candidate_ids'][:K])

    def restore(obj):
        # v1 factories set their own thread counts; put the run settings back.
        faiss.omp_set_num_threads(args.faiss_threads)
        torch.set_num_threads(args.torch_threads)
        return obj
    lex = once.get('bm25', lambda: benchmark.bm25(corpus))
    require(lex(query) == e2['bm25_ids'], f'{k}: bm25 differs from v1')
    v1dense = once.get('dense', lambda: restore(neural.dense(corpus)))
    require(v1dense(query) == e2['dense_ids'], f'{k}: dense differs from v1')
    require(v1stages.rrf(e2['bm25_ids'], e2['dense_ids']) == e2['candidate_ids'], f'{k}: rrf differs from v1')
    v1rerank = once.get('rerank', lambda: restore(neural.reranker(corpus)))
    require(v1rerank(query, e3['candidate_ids']) == e3['top6_ids'], f'{k}: rerank differs from v1')



def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--input', type=Path, required=True, help='private StudyMap_228_AI.json')
    p.add_argument('--private-dir', type=Path, required=True, help='new private output directory, outside Git')
    p.add_argument('--policy-root', type=Path, required=True, help='checkout of integ/modular-rag (BE/ with the v1 policy)')
    p.add_argument('--models', type=Path, required=True, help='STUDYMAP_MODELS with the neural.py pins 0/ and 1/')
    p.add_argument('--phase', choices=('quality', 'latency', 'all'), default='all')
    p.add_argument('--reps', type=int, default=5)
    p.add_argument('--warmup', type=int, default=6, help='warm-up queries per phase/repetition, x3 configurations')
    p.add_argument('--seed', type=int, default=20261222)
    p.add_argument('--ort-threads', type=int, default=6)
    p.add_argument('--torch-threads', type=int, default=6)
    p.add_argument('--faiss-threads', type=int, default=1)
    p.add_argument('--limit', type=int, default=0, help='smoke runs only; never for reported results')
    p.add_argument('--synthetic', action='store_true', help='synthetic pipeline check; rows are flagged and never reported')
    args = p.parse_args(argv)
    require(not (args.synthetic and 'results' in str(args.private_dir)))
    run(args)


if __name__ == '__main__':
    main()
