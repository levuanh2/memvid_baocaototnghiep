"""Does the input carry an independent intent / question-type label? (addon, prints field metadata only)

Lists the fields of the Test rows and, for fields with few distinct values, their value counts. Free
text (query, spans, reasons, notes) is never printed: such fields show only their name and how many
rows have them. `primary` is a document id and is reported as such, never as an intent label. The
router's own output is not in the input and is never treated as ground truth. A low-cardinality field is
only a *candidate*: the script never claims that an independent intent annotation exists, because that
needs provenance (who labelled, how, blind or not) that field names and value counts cannot show.
Usage: python -I addons/inspect_input_fields.py PRIVATE_INPUT_JSON [OUT_JSON]
"""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

TEXT = {'query', 'spans', 'text', 'answer', 'note', 'notes', 'reason', 'rationale', 'comment', 'explanation', 'evidence'}
DOCUMENT_ID = {'primary', 'doc', 'document', 'source', 'doc_id'}
PROVENANCE = {'reviewer_id', 'review_mode', 'reviewer', 'annotator', 'annotator_id', 'model', 'prompt', 'reviewed_at'}
MAX_VALUES = 25


def inspect(data):
    rows = [v for v in data['final'].values() if v.get('split') == 'test']
    fields = Counter(k for r in rows for k in r)
    report = {}
    for f, n in sorted(fields.items()):
        vals = [r[f] for r in rows if f in r]
        kinds = sorted({type(v).__name__ for v in vals})
        entry = dict(rows_with_field=n, types=kinds)
        if f in TEXT or any(isinstance(v, str) and len(v) > 40 for v in vals):
            entry['role'] = 'free text (values not shown)'
        elif f in PROVENANCE:
            entry['role'] = 'annotation provenance, not an intent label'
            distinct = Counter(json.dumps(v, sort_keys=True, ensure_ascii=False) for v in vals)
            entry['distinct'] = len(distinct)
            if len(distinct) <= MAX_VALUES:
                entry['value_counts'] = dict(sorted(distinct.items()))
        elif f in DOCUMENT_ID:
            entry['role'] = 'document id, not an intent label'
            entry['distinct'] = len({json.dumps(v, sort_keys=True) for v in vals})
        else:
            distinct = Counter(json.dumps(v, sort_keys=True, ensure_ascii=False) for v in vals)
            entry['distinct'] = len(distinct)
            if len(distinct) <= MAX_VALUES:
                entry['value_counts'] = dict(sorted(distinct.items()))
        report[f] = entry
    top = sorted(k for k in data if k not in ('final', 'documents'))
    candidates = [f for f, e in report.items() if 'value_counts' in e and 'role' not in e and f not in
                  ('split', 'decision', 'done', 'skip', 'status') and 1 < e['distinct'] <= MAX_VALUES]
    verdict = ('candidate fields only; not evidence of an independent intent annotation (provenance unverified)'
               if candidates else 'no candidate intent field found')
    return dict(test_rows=len(rows), top_level_keys=top, fields=report, candidate_intent_fields=candidates,
                independent_intent_label_verified=False, verdict=verdict)


def main():
    path = Path(sys.argv[1])
    data = json.loads(path.read_bytes())
    out = dict(input_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), **inspect(data))
    text = json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(text + '\n', encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
