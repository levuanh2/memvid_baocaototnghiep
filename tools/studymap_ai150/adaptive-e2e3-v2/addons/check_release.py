"""Release check for the addon aggregates: allowlisted files only, no question or document text, no private fields.
Usage: python addons/check_release.py PRIVATE_INPUT_JSON OUT_DIR
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from verify_results import PRIVATE_FIELDS, file_text, scan_texts  # noqa: E402

ALLOWED = {'rule_subgroups.csv', 'rule_subgroup_tests.csv', 'rule_subgroups_summary.json', 'human_intent_subgroups.csv',
           'router_vs_human_intent.csv', 'input_fields_summary.json'}


def main():
    data = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    out = Path(sys.argv[2])
    texts = scan_texts(data)
    problems = []
    for f in sorted(p for p in out.rglob('*') if p.is_file()):
        if f.name not in ALLOWED:
            problems.append(f'{f.name}: not allowlisted')
            continue
        content = file_text(f)
        problems += [f'{f.name}: question or document text' for t in texts if t in content][:1]
        problems += [f'{f.name}: {fld}' for fld in PRIVATE_FIELDS if f'"{fld}"' in content or f',{fld},' in f',{content.splitlines()[0]},']
    print(json.dumps(dict(ok=not problems and len(texts) > 100, problems=problems), indent=1))
    raise SystemExit(0 if not problems and len(texts) > 100 else 1)


if __name__ == '__main__':
    main()
