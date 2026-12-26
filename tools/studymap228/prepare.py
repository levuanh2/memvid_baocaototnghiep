"""Extract the UI template and label-free R7 input outside Git."""
import argparse
import hashlib
import json
import re
import os
import sys
import shutil
import tempfile
import stat
from collections import Counter
from pathlib import Path

SOURCE = 'bfbb09e23433251c4f40aa7a6f9af4a75158f1fdbf886852a1965fe064ee2397'
DIGEST = '24006804bfb5f15f0442f7b5a1d59e4c1139593e05598cc71ee320c17cd0bfe5'
PACK = '4ecbb43e9fbb339f43f5928e504123f6839b9f27ce2dca3c76951c2ff5f4a994'


def sha(data):
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def inside_git(parent):
    return any(os.path.lexists(p / '.git') for p in (parent, *parent.parents))


def prepare(source, out, *, private_local_confirmed=False):
    if private_local_confirmed is not True:
        raise ValueError('Confirm private local storage before extraction')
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
    parent = out.parent.resolve(strict=True)
    if not parent.is_dir() or out.name in ('', '..'):
        raise ValueError('Choose a new directory in an existing private folder')
    if inside_git(parent):
        raise ValueError('Choose a private directory outside Git')
    if os.name == 'nt':
        roots = [Path(v).resolve() for k, v in os.environ.items()
                 if k.lower().startswith('onedrive') and v]
        if (parent.drive.startswith('\\') or any(parent.is_relative_to(r) for r in roots)
                or any(part.lower().startswith(('onedrive', 'dropbox', 'google drive'))
                       for part in parent.parts)):
            raise ValueError('Network and synced folders are unsupported')
    else:
        info = parent.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError('Parent must be owner-only')
    dest = parent / out.name
    if os.path.lexists(dest):
        raise FileExistsError('Output already exists')
    stage = Path(tempfile.mkdtemp(prefix='.sm228-', dir=parent))
    try:
        (stage / 'StudyMap_228_import.html.in').write_bytes(template.encode('utf-8'))
        (stage / 'packet.json').write_bytes(packet.encode('ascii'))
        publish(stage, dest)
    except BaseException:
        shutil.rmtree(stage)
        raise


def publish(stage, dest):
    if os.name == 'nt':
        stage.rename(dest)  # Windows refuses an existing target.
    elif sys.platform == 'linux':
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        # AT_FDCWD, RENAME_NOREPLACE. Never fall back to replacing rename.
        if libc.renameat2(-100, os.fsencode(stage), -100, os.fsencode(dest), 1):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code))
    else:
        raise OSError('Exclusive directory publication unsupported')


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('source_html', type=Path)
    parser.add_argument('new_private_dir', type=Path)
    parser.add_argument('--private-local-confirmed', required=True, action='store_true',
                        help='Verified private ACL, local, unmanaged and not synced')
    args = parser.parse_args(argv)
    prepare(args.source_html, args.new_private_dir,
            private_local_confirmed=args.private_local_confirmed)


if __name__ == '__main__':
    main()
