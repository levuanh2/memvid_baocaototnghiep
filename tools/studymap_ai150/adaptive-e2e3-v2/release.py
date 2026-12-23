"""Release boundary for v2: required inventory, typed schemas, format checks, hashes and publication.

Only the files in INVENTORY may leave the private directory, and only after verify_results.py has
checked them. publish() copies exactly the verified files (no wildcard), checks their hashes after the
copy and refuses to run when the destination already holds files that this release did not verify.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import shutil
import struct
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from v2common import RELEASE_SCHEMA

FIGURES = ('fig1_chat_luong', 'fig2_phan_bo_ngau_nhien', 'fig3_khoang_tin_cay_ndcg', 'fig4_cai_thien_theo_nhom',
           'fig5_ecdf_do_tre', 'fig6_mean_p50_p95', 'fig7_phan_ra_thoi_gian', 'fig8_danh_doi')
RESULTS = tuple(n for n in RELEASE_SCHEMA if n != 'verification.json')
QUALITY_ONLY_RESULTS = ('benchmark_summary.csv', 'benchmark_summary.json', 'per_query_quality.csv', 'routing_distribution.csv',
                        'group_comparison.csv', 'routing_error_analysis.csv', 'v1_vs_v2_quality.csv', 'prior_group_recheck.csv',
                        'random_baseline_summary.csv', 'random_baseline_hist.json', 'bootstrap_ci.csv', 'statistical_tests.csv',
                        'document_sensitivity.csv')
META = ('benchmark_manifest.json', 'environment.json')
WORKBOOK_SHEETS = {'Tong_hop': 'benchmark_summary.csv', 'Ngau_nhien': 'random_baseline_summary.csv',
                   'KTC_bootstrap': 'bootstrap_ci.csv', 'Kiem_dinh': 'statistical_tests.csv', 'Nhom': 'group_comparison.csv',
                   'Loi_dinh_tuyen': 'routing_error_analysis.csv', 'Phan_bo_dinh_tuyen': 'routing_distribution.csv',
                   'Do_tre': 'latency_summary.csv', 'Do_tre_KTC': 'latency_ci.csv', 'Phan_ra': 'latency_breakdown.csv',
                   'Chan_doan_do_tre': 'latency_diagnostics.csv', 'V1_V2': 'v1_vs_v2.csv', 'Doi_chieu_nhom_v1': 'prior_group_recheck.csv',
                   'Nhay_tai_lieu': 'document_sensitivity.csv', 'Tung_truy_van': 'per_query_quality.csv'}
JSON_KEYS = {'benchmark_summary.json': {'summary', 'prior_group_recheck', 'n_queries', 'n_eligible', 'synthetic'},
             'random_baseline_hist.json': {'B', 'seed', 'design', 'hist'},
             'latency_point.json': {'point', 'reps', 'rank_mismatch', 'route_flips', 'rows'}}
# Column domains. Every column listed in RELEASE_SCHEMA is required; anything else is refused.
BOOL_COLS = {'eligible', 'match', 'adaptive_chose_lower', 'reranker_invoked'}
TEXT_COLS = {'configuration', 'anon_id', 'detected_intent', 'selected_route', 'decision_reason', 'group', 'value', 'metric',
             'item', 'design', 'comparison', 'role', 'method', 'quantity', 'kind', 'key', 'left_out_document',
             'adaptive_route', 'execution_order', 'better_branch', 'repetition', 'note'}
JSON_COLS = {'outcomes'}
SPECIAL = {('benchmark_summary.csv', 'success'): 'int', ('routing_distribution.csv', 'eligible'): 'int', ('per_query_latency.csv', 'success'): 'bool',
           ('prior_group_recheck.csv', 'prior'): 'json', ('prior_group_recheck.csv', 'v2'): 'json',
           ('random_baseline_summary.csv', 'e2_budget'): 'count', ('bootstrap_ci.csv', 'n'): 'count',
           ('statistical_tests.csv', 'n'): 'count', ('latency_diagnostics.csv', 'value'): 'number',
           ('latency_diagnostics.csv', 'key'): 'text', ('v1_vs_v2_latency.csv', 'match'): 'boolnull',
           ('v1_vs_v2.csv', 'match'): 'boolnull'}
_TEXT = re.compile(r"[A-Za-z0-9_@.,:;+\-|()/=>' ]{1,120}")
_COUNT = re.compile(r"\d+(\+\d+)?")


def column_domain(file, col):
    if (file, col) in SPECIAL:
        return SPECIAL[(file, col)]
    if col in BOOL_COLS:
        return 'bool'
    if col in TEXT_COLS:
        return 'text'
    if col in JSON_COLS:
        return 'json'
    return 'number'


def cell_ok(domain, v):
    if v == '':
        return domain in ('number', 'text', 'json', 'int', 'boolnull')  # empty = not applicable
    if domain in ('bool', 'boolnull'):
        return v in ('True', 'False')
    if domain == 'text':
        return bool(_TEXT.fullmatch(v))
    if domain == 'count':
        return bool(_COUNT.fullmatch(v))
    if domain == 'json':
        try:
            x = json.loads(v)
        except ValueError:
            return False
        return isinstance(x, (dict, list, int, float, bool)) and len(v) <= 400 and all(
            ord(ch) < 128 for ch in v)
    try:
        x = float(v)
    except ValueError:
        return False
    return math.isfinite(x) and (domain != 'int' or x == int(x))


def sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_files(quality_only: bool):
    res = QUALITY_ONLY_RESULTS if quality_only else RESULTS
    files = [f'results/{n}' for n in res]
    if not quality_only:
        files += [f'figures/{f}.{ext}' for f in FIGURES for ext in ('svg', 'png')] + [f'meta/{m}' for m in META]
    return sorted(files)


def check_csv(path: Path):
    """Exact column set and a domain check on every cell (number, bool, count, identifier text or small JSON)."""
    with path.open(encoding='utf-8', newline='') as f:
        rows = list(csv.reader(f))
    if not rows:
        return ['empty']
    head, body = rows[0], rows[1:]
    required = RELEASE_SCHEMA[path.name]
    problems = [f'missing column {c}' for c in required if c not in head]
    problems += [f'column {c}' for c in head if c not in required]
    if len(set(head)) != len(head):
        problems.append('duplicate columns')
    if not body:
        problems.append('no rows')
    domains = [column_domain(path.name, c) for c in head]
    for i, r in enumerate(body, 2):
        if len(r) != len(head):
            problems.append(f'row {i} width')
            continue
        for col, dom, v in zip(head, domains, r):
            if not cell_ok(dom, v):
                problems.append(f'row {i} {col}: not a {dom}')
    return problems[:10]


def check_png(path: Path):
    b = path.read_bytes()
    if b[:8] != b'\x89PNG\r\n\x1a\n' or b[12:16] != b'IHDR':
        return ['not a PNG']
    w, h = struct.unpack('>II', b[16:24])
    problems = [] if w >= 1200 and h >= 900 else [f'too small for 300 DPI ({w}x{h})']
    i, chunks = 8, []
    while i < len(b):
        n = struct.unpack('>I', b[i:i + 4])[0]
        chunks.append(b[i + 4:i + 8])
        i += 12 + n
    # compressed or international text chunks could hide text from the scanner; matplotlib writes only tEXt
    problems += [f'chunk {c.decode()}' for c in chunks if c in (b'zTXt', b'iTXt')]
    if b'IEND' not in chunks:
        problems.append('truncated')
    return problems


def check_svg(path: Path):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        return [f'xml: {e}']
    if not root.tag.endswith('svg'):
        return ['root is not svg']
    texts = [t.text for t in root.iter() if t.tag.endswith('text') and t.text]
    return [] if texts else ['no text labels']


def _same(cell, text):
    if cell is None:
        return text == ''
    if isinstance(cell, bool):
        return str(cell) == text
    if isinstance(cell, (int, float)):
        try:
            return abs(float(cell) - float(text)) <= 1e-9 * max(1.0, abs(float(cell)))
        except ValueError:
            return False
    return str(cell) == text


def check_workbook(path: Path, results: Path):
    from openpyxl import load_workbook
    try:
        wb = load_workbook(path, read_only=True)
    except (zipfile.BadZipFile, OSError, KeyError) as e:
        return [f'workbook: {e}']
    problems = []
    if set(wb.sheetnames) != set(WORKBOOK_SHEETS):
        problems.append(f'sheets {sorted(set(wb.sheetnames) ^ set(WORKBOOK_SHEETS))}')
    for sheet, src in WORKBOOK_SHEETS.items():
        if sheet not in wb.sheetnames or not (results / src).exists():
            continue
        rows = list(wb[sheet].iter_rows(values_only=True))
        with (results / src).open(encoding='utf-8', newline='') as f:
            ref = list(csv.reader(f))
        if [str(c) for c in rows[0]] != ref[0] or len(rows) != len(ref):
            problems.append(f'{sheet}: differs from {src}')
            continue
        bad = sum(not _same(x, y) for r_wb, r_csv in zip(rows[1:], ref[1:]) for x, y in zip(r_wb, r_csv))
        if bad:
            problems.append(f'{sheet}: {bad} cells differ from {src}')
    return problems[:10]


def check_json(path: Path):
    try:
        doc = json.loads(path.read_text(encoding='utf-8'), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    except ValueError as e:
        return [f'json: {e}']
    want = JSON_KEYS.get(path.name)
    if want is not None and set(doc) != want:
        return [f'keys {sorted(set(doc) ^ want)}']
    return []


def inventory(stage: Path, quality_only: bool):
    """Return (problems by file, hashes of the expected files)."""
    expected = expected_files(quality_only)
    present = sorted(str(p.relative_to(stage)) for p in stage.rglob('*') if p.is_file())
    problems = {}
    for rel in sorted(set(expected) - set(present)):
        problems[rel] = ['missing']
    for rel in sorted(set(present) - set(expected)):
        problems[rel] = ['not in release inventory']
    hashes = {}
    for rel in expected:
        p = stage / rel
        if not p.exists():
            continue
        hashes[rel] = sha(p)
        if p.suffix == '.csv':
            got = check_csv(p)
        elif p.suffix == '.png':
            got = check_png(p)
        elif p.suffix == '.svg':
            got = check_svg(p)
        elif p.suffix == '.xlsx':
            got = check_workbook(p, stage / 'results')
        elif p.suffix == '.json':
            got = check_json(p)
        else:
            got = ['unexpected type']
        if got:
            problems[rel] = got
    return problems, hashes


def publish(verification: Path, stage: Path, dest: Path):
    """Copy exactly the verified files. Everything is checked before the first write; files are written to
    temporary names and renamed only after all copies match their hashes. Re-publishing the same release
    is a no-op; any other file in the destination stops the publish."""
    import os
    report = json.loads(verification.read_text())
    if not report.get('release_ready'):
        raise SystemExit('verification is not release_ready; nothing published')
    hashes = dict(report['file_sha256'])
    targets = {rel: dest / {'results': 'results', 'figures': 'figures', 'meta': '.'}[rel.split('/')[0]] / Path(rel).name
               for rel in hashes}
    receipt = dest / 'results' / 'verification.json'
    owned = {p.resolve() for p in targets.values()} | {receipt.resolve()}
    problems = [f'{rel} changed after verification' for rel in hashes if sha(stage / rel) != hashes[rel]]
    problems += [f'stale {p.relative_to(dest)}' for d in (dest / 'results', dest / 'figures') if d.exists()
                 for p in d.iterdir() if p.is_file() and p.name != '.gitkeep' and p.resolve() not in owned]
    problems += [f'{t.relative_to(dest)} holds another version' for rel, t in targets.items()
                 if t.exists() and sha(t) != hashes[rel]]
    if receipt.exists() and sha(receipt) != sha(verification):
        problems.append('results/verification.json holds another receipt')
    if problems:
        raise SystemExit('nothing published: ' + '; '.join(sorted(problems)[:10]))
    todo = {rel: t for rel, t in targets.items() if not t.exists()}
    temps = {}
    try:
        for rel, t in todo.items():
            t.parent.mkdir(parents=True, exist_ok=True)
            tmp = t.with_name(f'.{t.name}.publishing')
            shutil.copyfile(stage / rel, tmp)
            if sha(tmp) != hashes[rel]:
                raise SystemExit(f'{rel} copy differs; nothing published')
            temps[tmp] = t
        if not receipt.exists():
            receipt.parent.mkdir(parents=True, exist_ok=True)
            tmp = receipt.with_name('.verification.json.publishing')
            shutil.copyfile(verification, tmp)
            temps[tmp] = receipt
    except BaseException:
        for tmp in temps:
            tmp.unlink(missing_ok=True)
        raise
    for tmp, t in temps.items():
        os.replace(tmp, t)
    print('PUBLISHED', len(todo), 'new files,', len(targets) - len(todo), 'already identical; review before committing')


if __name__ == '__main__':
    import sys
    publish(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
