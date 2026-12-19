"""Extract the UI template and label-free R7 input outside Git."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

SOURCE = 'bfbb09e23433251c4f40aa7a6f9af4a75158f1fdbf886852a1965fe064ee2397'
DIGEST = '24006804bfb5f15f0442f7b5a1d59e4c1139593e05598cc71ee320c17cd0bfe5'
PACK = '4ecbb43e9fbb339f43f5928e504123f6839b9f27ce2dca3c76951c2ff5f4a994'


def sha(data):
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def prepare(source, out):
    source = source.read_text(encoding='utf-8-sig')
    if sha(source) != SOURCE:
        raise ValueError('Expected the original StudyMap_228_import.html')
    match = re.search(r"const D=(.*?),digest='([0-9a-f]{64})'", source, re.S)
    if not match or match[2] != DIGEST or sha(match[1]) != DIGEST:
        raise ValueError('Wrong or modified StudyMap source')
    original = match[1]
    data = json.loads(original)
    if Counter(r['split'] for r in data['rows']) != {'development': 78, 'test': 150}:
        raise ValueError('Unexpected split')
    if len({r['id'] for r in data['rows']}) != 228:
        raise ValueError('Duplicate question ID')
    for row in data['rows']:
        del row['ai']
    data['digest'] = DIGEST
    packet = json.dumps(data)
    if sha(packet) != PACK:
        raise ValueError('Wrong R7 packet')
    template = source[:match.start(1)] + '__LOCAL_STUDYMAP_PACKET__' + source[match.end(1):]
    html = template.replace('__LOCAL_STUDYMAP_PACKET__', original)
    if sha(html) != SOURCE:
        raise ValueError('Round-trip failed')
    out = out.resolve()
    if any((p / '.git').exists() for p in (out, *out.parents)):
        raise ValueError('Choose a private directory outside Git')
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / 'StudyMap_228_import.html.in').write_bytes(template.encode('utf-8'))
    (out / 'packet.json').write_bytes(packet.encode('ascii'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source_html', type=Path)
    parser.add_argument('new_private_dir', type=Path)
    args = parser.parse_args()
    prepare(args.source_html, args.new_private_dir)
