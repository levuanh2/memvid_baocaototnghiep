"""Write the public benchmark_manifest.json and environment.json for v2 (metadata only, no rows).

Usage: python export_manifest.py PRIVATE_DIR RESULTS_DIR META_OUT_DIR
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from v2common import write_json

V1_CONFIG = dict(bm25=dict(k1=1.5, b=0.75), dense='BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181 onnx, 1024-d, L2',
                 index='FAISS IndexFlatIP', rrf_constant=60, candidate_pool=20, top_k=6,
                 reranker='BAAI/bge-reranker-v2-m3@953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e', reranker_batch=5,
                 max_length=512, chunking='90 whitespace words, stride 90 (no overlap)', answer_cache=False,
                 query_rewrite=False, generation=False, policy='adaptive-e2e3-v1')


def sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(private_dir: Path, results: Path, meta_out: Path):
    v2 = Path(__file__).resolve().parent
    load = lambda n: json.loads((private_dir / n).read_text()) if (private_dir / n).exists() else None
    run_lock, input_lock, env = load('run_lock.json'), load('input_lock.json'), load('environment.json')
    qd, ld, facts = load('quality_done.json'), load('latency_done.json'), load('dataset_facts.json')
    tool = v2.parent
    v1 = json.loads((tool / 'adaptive-e2e3-v1' / 'benchmark_manifest.json').read_text())
    neural = (tool / 'neural.py').read_text()
    differences = []
    if env:
        for k, v in v1['package_versions'].items():
            if env['packages'].get(k) != v:
                differences.append(dict(item=f'package {k}', v1=v, v2=env['packages'].get(k)))
        if env['python'] != v1['python']:
            differences.append(dict(item='python', v1=v1['python'], v2=env['python']))
        t = env['threads']
        if [t['onnxruntime_intra_op'], t['torch'], t['faiss_omp']] != [6, 6, 1]:
            differences.append(dict(item='threads (ORT intra, torch, FAISS)', v1=[6, 6, 1],
                                    v2=[t['onnxruntime_intra_op'], t['torch'], t['faiss_omp']]))
        differences.append(dict(item='hardware', v1=v1.get('hardware'), v2=env.get('cpu_model')))
    sessions = []
    if (private_dir / 'sessions.jsonl').exists():
        sessions = [json.loads(l) for l in (private_dir / 'sessions.jsonl').read_text().splitlines() if l.strip()]
    manifest_sessions = [dict(session_id=e['session_id'], event=e['event'], utc=e.get('utc'), phase=e.get('phase'),
                              repetition=e.get('repetition'), repetitions=e.get('repetitions')) for e in sessions]
    differences.append(dict(item='warm-up', v1='none (model/index load only)', v2=f'{run_lock["warmup"]} queries x 3 configurations per phase/repetition' if run_lock else None))
    differences.append(dict(item='latency measurement', v1='one elapsed interval per query x configuration, one pass',
                            v2='perf_counter_ns per stage and in total, 1 quality pass + repeated latency passes'))
    manifest = dict(
        benchmark='adaptive-e2e3-v2 reproduction', profile='AI-labelled exploratory', human_reviewer_count=0, blind=False,
        synthetic=bool(run_lock and run_lock['synthetic']),
        note='Exploratory re-analysis on a Test set already seen in v1; AI labels; 5 documents. Not R7, not production.',
        input_sha256=input_lock and input_lock['input_sha256'], input_lock=input_lock, dataset_facts=facts,
        configuration=V1_CONFIG, run=run_lock, quality_pass=qd, latency_pass=ld,
        seeds=dict(run=run_lock and run_lock['seed'], latency_shuffle=ld and ld.get('seeds')),
        policy_sources=run_lock and run_lock['sources'], v1_manifest_sha256=sha(tool / 'adaptive-e2e3-v1' / 'benchmark_manifest.json'),
        code_sha256={p.name: sha(p) for p in sorted(v2.glob('*.py')) if p.name != 'export_manifest.py'} |
                    {f'../{n}': sha(tool / n) for n in ('benchmark.py', 'neural.py', 'stages.py')},
        model_revisions=v1['model_revisions'], model_pins=v1['model_pins'],
        differences_from_v1=differences, sessions=manifest_sessions,
        analysis=dict(primary_metric='nDCG@6', random_routing_B=None, bootstrap_B=None, permutations=None))
    for name, key in (('random_baseline_summary.csv', 'random_routing_B'),):
        p = results / name
        if p.exists():
            import csv
            manifest['analysis'][key] = int(next(csv.DictReader(p.open()))['B'])
    p = results / 'bootstrap_ci.csv'
    if p.exists():
        import csv
        manifest['analysis']['bootstrap_B'] = int(next(csv.DictReader(p.open()))['B'])
    p = results / 'statistical_tests.csv'
    if p.exists():
        import csv
        perms = {r['permutations'] for r in csv.DictReader(p.open()) if r['permutations']}
        manifest['analysis']['permutations'] = sorted(int(x) for x in perms)
    write_json(meta_out / 'benchmark_manifest.json', manifest)
    if env:
        write_json(meta_out / 'environment.json', env)
    print('manifest written; differences from v1:', len(differences))


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
