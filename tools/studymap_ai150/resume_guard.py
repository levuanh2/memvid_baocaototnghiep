"""Bind private retrieval checkpoints to the exact measured composition."""

import importlib.metadata
import math
from pathlib import Path
import platform
import sys

from benchmark import K, digest, require, retrieval_metrics, sha

SCHEMA = 'studymap-ai150-private-resume-v2'
ROOT = Path(__file__).resolve().parents[2]
SOURCE_PATHS = (
    'tools/studymap_ai150/benchmark.py',
    'tools/studymap_ai150/stages.py',
    'tools/studymap_ai150/neural.py',
    'tools/studymap_ai150/resume_guard.py',
    'BE/evaluation/metrics.py',
    'BE/evaluation/adapters.py',
    'BE/app/domains/retrieval/nli.py',
    'BE/shared/config.py',
)
PART_BASE = {'arm', 'key', 'binding', 'row'}
ROW_KEYS = {'rank', 'pool', 'ms', 'stage_ms', 'state', 'scores'}
COMPLETED_KEYS = {'arm', 'lock', 'binding', 'rows', 'code_sha256'}


def predecessor(arm):
    return {'E2': 'E1', 'E3': 'E2', 'E4': 'E3'}.get(arm)


def receipt(arm, lock, prior=None):
    from neural import PINS, REVISIONS

    require(arm in {'E0', 'E1', 'E2', 'E3', 'E4'})
    require((prior is not None) == (predecessor(arm) is not None))
    if prior is not None:
        require(prior['value']['arm'] == predecessor(arm))
    prefixes = {'E0': '', 'E1': '0', 'E2': '0', 'E3': '01', 'E4': '012'}[arm]
    dependencies = ()
    if prefixes:
        dependencies += ('numpy', 'faiss-cpu', 'onnxruntime', 'tokenizers')
    if '1' in prefixes:
        dependencies += ('torch', 'transformers', 'safetensors')
    if '2' in prefixes:
        dependencies += ('sentencepiece', 'protobuf')
    return {
        'schema': SCHEMA,
        'arm': arm,
        'data_lock': digest(lock),
        'code_sha256': {name: sha((ROOT / name).read_bytes()) for name in SOURCE_PATHS},
        'runtime': {
            'implementation': platform.python_implementation(),
            'python_version': platform.python_version(),
            'platform': sys.platform,
            'machine': platform.machine(),
            'packages': {name: importlib.metadata.version(name) for name in dependencies},
        },
        'models': {
            prefix: {
                'source': list(REVISIONS[prefix]),
                'files': {name: value for name, value in PINS.items() if name.startswith(prefix+'/')},
            } for prefix in prefixes
        },
        'predecessor': None if prior is None else {
            'arm': prior['value']['arm'],
            'artifact_sha256': prior['source_sha256'],
            'ordered_pool_sha256': prior['pool_sha256'],
        },
    }


def trusted_row(row, *, arm, before, label, lock):
    require(type(row) is dict and set(row) == ROW_KEYS)
    pool, ranked = row['pool'], row['rank']
    require(type(pool) is list and type(ranked) is list and len(pool) <= 20)
    require(all(type(i) is int and 1 <= i <= lock['chunks'] for i in pool))
    require(len(pool) == len(set(pool)) and ranked == pool[:K])
    require(all(type(i) is int for i in ranked))
    ms, stage_ms = row['ms'], row['stage_ms']
    require(all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in (ms, stage_ms)))
    require(ms == stage_ms + (before['ms'] if before is not None else 0))
    if arm in {'E3', 'E4'}:
        require(before is not None and len(pool) <= K and set(pool) <= set(before['pool']))
        if arm == 'E4':
            survivors = set(pool)
            require(pool == [i for i in before['pool'] if i in survivors])
    status, gold = label
    require(row['state'] == status)
    computed = retrieval_metrics(ranked, set(gold), K, metric_version=lock['metric']) if gold else None
    require(row['scores'] == computed)
    return {**row, 'scores': computed}


def read_object(path):
    import json

    require(path.is_file() and not path.is_symlink())
    raw = path.read_bytes()
    try:
        value = json.loads(raw)
    except (UnicodeError, ValueError):
        raise ValueError('Benchmark contract mismatch') from None
    require(type(value) is dict)
    return value, raw


def validated_part(path, *, key, arm, binding, before, label, lock):
    part, _ = read_object(path)
    require(set(part) == PART_BASE and part['arm'] == arm and part['key'] == key
            and part['binding'] == digest(binding))
    return trusted_row(part['row'], arm=arm, before=before, label=label, lock=lock)


def checkpoint(out, arm, lock, labels):
    """Certify every predecessor recursively; return only checked rows to the next arm."""
    prior_arm = predecessor(arm)
    prior = checkpoint(out, prior_arm, lock, labels) if prior_arm else None
    binding = receipt(arm, lock, prior)
    value, raw = read_object(out/(arm+'.json'))
    require(set(value) == COMPLETED_KEYS and value['arm'] == arm and value['lock'] == digest(lock)
            and value['binding'] == binding and type(value['rows']) is dict
            and value['code_sha256'] == binding['code_sha256']['tools/studymap_ai150/benchmark.py']
            and set(value['rows']) == set(labels))
    before = prior['value']['rows'] if prior else {}
    clean = {k: trusted_row(value['rows'][k], arm=arm, before=before.get(k), label=labels[k], lock=lock)
             for k in labels}
    return {
        'value': {**value, 'rows': clean},
        'source_sha256': sha(raw),
        'pool_sha256': digest([(k, clean[k]['pool']) for k in sorted(clean)]),
    }
