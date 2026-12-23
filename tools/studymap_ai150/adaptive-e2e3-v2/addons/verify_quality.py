"""Quality-only verification receipt for the addons (does not touch the approved runner or its run lock).

Copies the files the quality-only check reads (run_lock.json, quality.jsonl, quality_done.json,
sessions.jsonl and the quality-only stage results) into a private scratch directory, runs the approved
verify_results.py --quality-only there, and writes PRIVATE/addons/quality_verified.json only if the
verification passed and the originals still hash the same afterwards. Working on copies means the run's
own PRIVATE/verification.json and stage are never touched, so this can run while latency continues. rule_subgroups.py and check_release.py then
require the current quality.jsonl to have exactly the verified SHA-256, so a row edited after verification
is refused.
Usage: python addons/verify_quality.py PRIVATE_DIR STAGE_DIR --input INPUT_JSON --policy-root INTEG_CHECKOUT
"""
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

RECEIPT = Path('addons') / 'quality_verified.json'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('private_dir', type=Path)
    p.add_argument('stage_dir', type=Path)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--policy-root', type=Path, required=True)
    a = p.parse_args(argv)
    from release import QUALITY_ONLY_RESULTS
    import verify_results
    private_files = ('run_lock.json', 'quality.jsonl', 'quality_done.json', 'sessions.jsonl')
    stage_files = tuple(f'results/{n}' for n in QUALITY_ONLY_RESULTS)

    def hashes():
        h = {f: sha(a.private_dir / f) for f in private_files if (a.private_dir / f).exists()}
        h.update({f: sha(a.stage_dir / f) for f in stage_files if (a.stage_dir / f).exists()})
        h['input'] = sha(a.input)
        return h
    before = hashes()
    (a.private_dir / 'addons').mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix='qverify.', dir=a.private_dir / 'addons'))
    try:
        priv, stage = scratch / 'private', scratch / 'stage'
        (stage / 'results').mkdir(parents=True)
        priv.mkdir()
        for f in private_files:
            if (a.private_dir / f).exists():
                shutil.copy2(a.private_dir / f, priv / f)
        for f in stage_files:
            if (a.stage_dir / f).exists():
                shutil.copy2(a.stage_dir / f, stage / f)
        report = verify_results.main([str(priv), str(stage), '--input', str(a.input),
                                      '--policy-root', str(a.policy_root), '--quality-only'])
        copied = {f: sha(priv / f) for f in private_files if (priv / f).exists()}
        report_bytes = (priv / 'verification.json').read_bytes()
    finally:
        shutil.rmtree(scratch)
    after = hashes()
    same = before == after and all(copied.get(f) == before.get(f) for f in copied)
    ok = bool(report.get('ok')) and same and 'quality.jsonl' in before
    out = a.private_dir / RECEIPT
    if out.exists():
        out.unlink()
    (a.private_dir / 'addons' / 'quality_verification.json').write_bytes(report_bytes)
    if ok:
        out.write_text(json.dumps(dict(ok=True, scope='quality-only', run_id=report['run_id'],
                                       quality_jsonl_sha256=before['quality.jsonl'], run_lock_sha256=before['run_lock.json'],
                                       input_sha256=before['input'], files_sha256=before,
                                       verification_sha256=hashlib.sha256(report_bytes).hexdigest()),
                                  indent=1, sort_keys=True) + '\n', encoding='utf-8')
    before_after = same
    print(json.dumps(dict(ok=ok, unchanged_during_verification=before_after, verification_ok=bool(report.get('ok')))))
    return ok


if __name__ == '__main__':
    raise SystemExit(0 if main() else 1)
