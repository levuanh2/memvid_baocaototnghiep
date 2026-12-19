"""Metadata-only inventory. No runner, model, filesystem or provider access."""
import hashlib
import json
import re
import sys

CODE = '4d4ac5e54f3dd8f0fdf4f936c3b6165be12b5675'
HISTORY = 'b18c795de598c748683dce4a3e43f8c8cde50ab0'
METRIC = 'unique-credit-original-ranks-v2'
CONFIGS = (
    'E0_bm25.yaml',
    'E1_faiss.yaml',
    'E2_hybrid.yaml',
    'E3_rerank.yaml',
    'E4_nli.yaml',
    'E5_crag.yaml',
    'E6_full_automatic.yaml',
    'E7_full_hitl.yaml',
)
COMMON = ('assisted_review_receipt', 'official_frozen_manifest', 'independent_scope',
          'index_identity', 'representation_qrels', 'paired_controls', 'dev_config_freeze', 'local_generator',
          'retrieval_adapter')


def inventory():
    """Historical settings only. These are not live runner inputs."""
    result = {}
    for i, filename in enumerate(CONFIGS):
        rerank = i >= 3
        mode = ('bm25', 'faiss')[i] if i < 2 else 'hybrid'
        required = list(COMMON)
        if mode in ('faiss', 'hybrid'):
            required.append('embedding_adapter')
        if i in (2, 3):
            required.append('same_ordered_fusion_pool')
        for first, key in ((3, 'reranker'), (4, 'nli'), (5, 'crag_rewrite'), (6, 'memory_tree')):
            if i >= first:
                required.append(key)
        graph = ('hybrid_only' if i < 2 else
                 'cli_missing_isolated_memory_answer' if i >= 6 else 'unverified')
        result[f'E{i}'] = dict(
            historical_file=filename, mode=mode, candidate_k=20, retrieval_top_k=20 if rerank else 6,
            rerank_enabled=rerank, rerank_top_n=6, metric_k=6,
            metric_field='rerank.top_n' if rerank else 'retrieval.top_k',
            legacy='unverified', graph=graph, required=required,
            evaluation='PRE_REVIEW' if i == 7 else 'automatic')
    return result


def check_historical_config(arm, raw):
    """Opt-in audit of supplied public YAML bytes. Never load an index or a dataset."""
    spec = inventory()[arm]
    normalized = raw.replace(b'\r\n', b'\n').rstrip(b'\n') + b'\n'
    if hashlib.sha256(normalized).hexdigest() != YAML_SHA[arm]:
        raise ValueError('Historical YAML mismatch')
    import yaml
    cfg = yaml.safe_load(normalized)
    r, rr = cfg['retrieval'], cfg['rerank']
    fields = (cfg['experiment_id'] + '.yaml', r['mode'], r['candidate_k'], r['top_k'],
              rr['enabled'], rr['top_n'], rr['top_n'] if rr['enabled'] else r['top_k'])
    if fields != tuple(spec[k] for k in ('historical_file', 'mode', 'candidate_k',
                                         'retrieval_top_k', 'rerank_enabled', 'rerank_top_n',
                                         'metric_k')):
        raise ValueError('Historical route mismatch')
    if (cfg['split'], cfg['representation_id'], cfg['generator_model']) != (
            'test', 'R2', 'qwen2.5:7b-instruct'):
        raise ValueError('Historical controls mismatch')
    for flag, token in [('nli', 'nli'), ('crag', 'crag_rewrite'), ('memory_tree', 'memory_tree')]:
        if cfg[flag]['enabled'] != (token in spec['required']):
            raise ValueError('Historical feature mismatch')
    if cfg['hitl']['enabled'] != (arm == 'E7'):
        raise ValueError('Historical review mode mismatch')


HISTORICAL = 'HISTORICAL_FULL_PIPELINE'
RETRIEVAL = 'RETRIEVAL_ONLY_E0_E3'


def _retrieval_proposal():
    arms = {}
    for arm, mode in [('E0', 'bm25'), ('E1', 'faiss'), ('E2', 'hybrid'), ('E3', 'hybrid')]:
        required = ['assisted_review_receipt', 'locked_split_cohort', 'official_frozen_manifest',
                    'independent_scope', 'matched_sources', 'index_identity', 'representation_qrels',
                    'paired_controls', 'dev_config_freeze', 'retrieval_adapter']
        if arm != 'E0':
            required.append('embedding_adapter')
        if mode == 'hybrid':
            required.append('same_ordered_fusion_pool')
        if arm == 'E3':
            required.append('reranker')
        arms[arm] = dict(mode=mode, required=required, candidate_k=20, metric_k=6,
                         selection='rerank_pool_to_6' if arm == 'E3' else 'first_6')
    return arms


def plan(*, bindings=None, verifier=None, mode=HISTORICAL):
    """Verifier authenticates a complete set of private receipt digests out of band."""
    if mode not in (HISTORICAL, RETRIEVAL):
        raise ValueError('Unknown inventory')
    arms = inventory() if mode == HISTORICAL else _retrieval_proposal()
    needed = {item for spec in arms.values() for item in spec['required']}
    refs = bindings if type(bindings) is dict else {}
    supplied = {k: v for k, v in refs.items() if k in needed and type(v) is str
                and re.fullmatch('[a-f0-9]{64}', v)}
    report = dict(status='BENCHMARK NOT RUN', executable=False, profile='StudyMap-228-assisted-v1',
                  blind=False, exploratory=True, code_reference=CODE, mode=mode,
                  required_metric=METRIC, arms=arms, blockers=['no_assisted_runner_binding',
                                                             'official_preflight_not_run'])
    if mode == HISTORICAL:
        report.update(yaml_reference=HISTORY, historical_yaml_sha256=dict(YAML_SHA),
                      historical_split='test', historical_representation='R2',
                      historical_generator='qwen2.5:7b-instruct',
                      other_experiments='A0–A4 separate', hitl_efficacy=False)
        report['blockers'].append('historical_configs_only')
    else:
        report.update(proposed=True, metrics=['Recall@6', 'MRR@6', 'nDCG@6'],
                      denominator='locked_split_cohort', paired_pool='E2/E3 identical ordered top 20')
        report['blockers'].append('unverified_retrieval_only_entrypoint')
    verified = False
    if not callable(verifier):
        report['blockers'].append('external_verifier_missing')
    elif set(supplied) != set(refs):
        report['blockers'].append('invalid_receipt_references')
    else:
        request = dict(operation='audit_plan', plan=report, bindings=supplied)
        try:
            verified = verifier(json.dumps(request, sort_keys=True, separators=(',', ':')).encode()) is True
        except Exception:
            verified = False
        if not verified:
            report['blockers'].append('custodian_verification_failed')
    for arm, spec in arms.items():
        spec['unverified'] = [k for k in spec['required'] if not verified or k not in supplied]
        spec['blockers'] = list(report['blockers']) + spec['unverified']
        if mode == HISTORICAL and arm in ('E2', 'E3'):
            spec['blockers'].append('historical_fusion_depth_6_vs_20_requires_paired_control')
        if arm == 'E7':
            spec['expected_review_state'] = 'awaiting_real_human_review'
    return report


YAML_SHA = {
    'E0': '3a14cc548348af1e4a8ef77cb797a7ea0fd8d7e5df1d114cb66e6e9de8502262',
    'E1': 'a90868f66d1df23d91eb619acd31b5d6e3d881f0f6297b5e35ac24149454868a',
    'E2': 'eb6dd14baea315356bd6171f25fef8a9d8283e2d1576ac5d77c39987807cb241',
    'E3': 'ca55291ec21c76a355ef2dbf9c4b969c308ca03f02ebc3007cf4c0f8025c185c',
    'E4': '58e1baf3d6719b7c51daad8cfc9f59be31219c10861365b4ad4713142a8170a3',
    'E5': '2c72b8531364e35359293565645f20c2d639d1d7057c6175dfc487640223035a',
    'E6': 'c38671dfaae8313fe09a16d4edbeb8202a14eaa9ca5856411cdfcecc1fd24eb1',
    'E7': '4a8d473868067268a0a1b2d61c390253eb52dde2b70dfb5536a23373e5b88067',
}


def main(argv):
    if argv == ['--dry-run', '--retrieval-only']:
        print(json.dumps(plan(mode=RETRIEVAL), ensure_ascii=False, indent=2))
        return 1
    if argv != ['--dry-run']:
        print('Offline inventory only. Supply --dry-run.', file=sys.stderr)
        return 2
    print(json.dumps(plan(), ensure_ascii=False, indent=2))
    return 1  # Always blocked. No launch path exists.


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
