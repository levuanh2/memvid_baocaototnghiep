"""Release check for the addon aggregates.

Requires the exact set of files for the mode (no stale human-label exports in no-human mode), fixed CSV
columns, a summary bound to the same input (and, with --private, to the current quality.jsonl, its quality-only
verification receipt and the run), and no
question text, document text or private fields. On success it writes addons_receipt.json last, with the
SHA-256 of every other file; a later check against an existing receipt fails if any file changed.
Raw input, the blind sheet and its mapping are never part of this set.
Usage: python addons/check_release.py PRIVATE_INPUT_JSON OUT_DIR --mode no-human|human [--private PRIVATE_DIR]
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from verify_results import PRIVATE_FIELDS, file_text, scan_texts  # noqa: E402
from rule_subgroups import CONF_COLS, DOC_COLS, DOC_COUNT_COLS, SUBGROUP_COLS, TEST_COLS, VERIFIED, lock_digest  # noqa: E402

RECEIPT = 'addons_receipt.json'
BASE = {'rule_subgroups.csv': SUBGROUP_COLS, 'rule_subgroup_tests.csv': TEST_COLS,
        'rule_subgroup_doc_sensitivity.csv': DOC_COLS, 'rule_subgroup_doc_counts.csv': DOC_COUNT_COLS,
        'rule_subgroups_summary.json': None, 'input_fields_summary.json': None}
HUMAN = {'human_intent_subgroups.csv': SUBGROUP_COLS, 'router_vs_human_intent.csv': CONF_COLS}
FIELDS_SUMMARY_KEYS = {'input_sha256', 'test_rows', 'field_names', 'candidate_intent_fields', 'verdict', 'primary_role',
                       'independent_intent_label_verified'}
NEVER = ('intent_labeling_sheet', 'intent_label_mapping', 'StudyMap_228', 'quality.jsonl', 'latency.jsonl')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(input_path: Path, out: Path, mode: str, private: Path = None):
    raw = input_path.read_bytes()
    data = json.loads(raw)
    in_sha = hashlib.sha256(raw).hexdigest()
    expected = dict(BASE, **(HUMAN if mode == 'human' else {}))
    present = {p.name for p in out.iterdir() if p.is_file()} if out.is_dir() else set()
    problems = []
    if not out.is_dir():
        problems.append('output directory missing')
    for name in sorted(present - set(expected) - {RECEIPT}):
        problems.append(f'{name}: not expected in {mode} mode')
    for name in sorted(set(expected) - present):
        problems.append(f'{name}: missing')
    if any(p.is_dir() for p in out.iterdir()) if out.is_dir() else False:
        problems.append('subdirectories present')
    for name in present:
        if any(n in name for n in NEVER):
            problems.append(f'{name}: private file name')
    for name, cols in expected.items():
        f = out / name
        if name not in present:
            continue
        if cols is not None:
            with f.open(encoding='utf-8', newline='') as fh:
                r = csv.reader(fh)
                header = next(r, None)
                body = list(r)
            if header != cols:
                problems.append(f'{name}: columns differ from schema')
            if not body:
                problems.append(f'{name}: no rows')
    if 'rule_subgroups_summary.json' in present:
        s = json.loads((out / 'rule_subgroups_summary.json').read_text(encoding='utf-8'))
        rc = s.get('receipt') or {}
        if rc.get('input_sha256') != in_sha:
            problems.append('summary not bound to this input')
        if not (rc.get('rows') == 450 and rc.get('queries') == 150 and rc.get('eligible') == 123
                and (rc.get('verification') or {}).get('ok') is True):
            problems.append('summary receipt does not show a complete verified quality pass')
        if s.get('routing_changed') is not False:
            problems.append('summary does not state routing unchanged')
        if (s.get('human_labels') is None) != (mode == 'no-human'):
            problems.append('human-label section does not match the mode')
        if private is not None:
            lock = json.loads((private / 'run_lock.json').read_text(encoding='utf-8'))
            vr_path = private / VERIFIED
            vr = json.loads(vr_path.read_text(encoding='utf-8')) if vr_path.exists() else {}
            current = sha(private / 'quality.jsonl')
            if rc.get('quality_jsonl_sha256') != current or rc.get('run_id') != lock_digest(lock) or \
                    vr.get('ok') is not True or vr.get('quality_jsonl_sha256') != current or vr.get('run_id') != rc.get('run_id'):
                problems.append('summary not bound to the current, verified quality.jsonl and run')
    if 'input_fields_summary.json' in present:
        fs = json.loads((out / 'input_fields_summary.json').read_text(encoding='utf-8'))
        if set(fs) != FIELDS_SUMMARY_KEYS or fs.get('input_sha256') != in_sha:
            problems.append('input_fields_summary.json: keys or input hash wrong')
        if fs.get('independent_intent_label_verified') is not False:
            problems.append('input_fields_summary.json claims a verified intent label')
    texts = scan_texts(data)
    if len(texts) <= 100:
        problems.append('text scanner did not load')
    for name in sorted(present & set(expected)):
        content = file_text(out / name)
        problems += [f'{name}: question or document text' for t in texts if t in content][:1]
        first = content.splitlines()[0] if content else ''
        problems += [f'{name}: {fld}' for fld in PRIVATE_FIELDS if f'"{fld}"' in content or f',{fld},' in f',{first},']
    hashes = {name: sha(out / name) for name in sorted(present & set(expected))}
    if RECEIPT in present:
        old = json.loads((out / RECEIPT).read_text(encoding='utf-8'))
        if old.get('files') != hashes or old.get('mode') != mode or old.get('input_sha256') != in_sha:
            problems.append(f'{RECEIPT}: files changed since the receipt')
    return problems, hashes, in_sha


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('input', type=Path)
    p.add_argument('out_dir', type=Path)
    p.add_argument('--mode', choices=('no-human', 'human'), required=True)
    p.add_argument('--private', type=Path)
    a = p.parse_args(argv)
    problems, hashes, in_sha = check(a.input, a.out_dir, a.mode, a.private)
    ok = not problems
    if ok and not (a.out_dir / RECEIPT).exists():
        summary = json.loads((a.out_dir / 'rule_subgroups_summary.json').read_text(encoding='utf-8'))
        (a.out_dir / RECEIPT).write_text(json.dumps(dict(
            mode=a.mode, input_sha256=in_sha, run_id=summary['receipt']['run_id'],
            quality_jsonl_sha256=summary['receipt']['quality_jsonl_sha256'], files=hashes), indent=1, sort_keys=True) + '\n',
            encoding='utf-8')
    print(json.dumps(dict(ok=ok, mode=a.mode, files=len(hashes), problems=problems), indent=1))
    return ok


if __name__ == '__main__':
    raise SystemExit(0 if main() else 1)
