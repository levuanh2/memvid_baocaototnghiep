"""Blind intent-labelling sheet for the 150 Test questions (addon; output stays PRIVATE, never in Git).

The sheet shows a random label id and the question text only: no route, rule, score, status, document
or v1/v2 result. The label-id to query-id mapping is written to a separate file so the annotator never
needs it. Categories are defined independently of the router's rules.
Usage: python -I addons/make_intent_sheet.py PRIVATE_INPUT_JSON PRIVATE_OUT_DIR [--seed 20261223]
Then the filled CSV goes to rule_subgroups.py --human-labels FILLED --mapping intent_label_mapping.json
(the mapping carries the input and roster hashes, so a sheet made from another input or roster is refused).
The sheet is an unfilled worksheet; it never goes to Git or any public place.
"""
import argparse
import csv
import hashlib
import json
import random
from pathlib import Path

CATEGORIES = [
    ('dinh_nghia', 'Hỏi khái niệm hoặc định nghĩa của một thuật ngữ.'),
    ('du_kien', 'Hỏi một dữ kiện cụ thể (ai, ở đâu, khi nào, cái gì) trả lời được bằng một chi tiết.'),
    ('so_lieu', 'Hỏi một con số, số lượng, tỷ lệ, thời lượng.'),
    ('cong_thuc', 'Hỏi công thức, cú pháp hoặc biểu thức.'),
    ('giai_thich', 'Hỏi vì sao, như thế nào, cơ chế, các bước.'),
    ('so_sanh', 'So sánh hai hay nhiều đối tượng, nêu khác hoặc giống nhau.'),
    ('tom_tat', 'Yêu cầu tóm tắt, tổng quan một phần hoặc cả tài liệu.'),
    ('nhieu_y', 'Một câu chứa hai yêu cầu trở lên.'),
    ('mo_ho', 'Không rõ hỏi gì, thiếu ngữ cảnh, hoặc có phủ định khiến yêu cầu không rõ.'),
    ('khac', 'Không thuộc nhóm nào ở trên.'),
]


def test_roster(data):
    return sorted(k for k, v in data['final'].items() if v.get('split') == 'test')


def roster_sha256(data):
    return hashlib.sha256('\n'.join(test_roster(data)).encode()).hexdigest()


ISSUE = 'sheet_issue.json'


def pairs_sha256(mapping, data):
    """Binds each label id to its query id and to that question's text."""
    lines = [f"{lid}\t{q}\t{hashlib.sha256(data['final'][q]['query'].encode()).hexdigest()}" for lid, q in sorted(mapping.items())]
    return hashlib.sha256('\n'.join(lines).encode()).hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('input', type=Path)
    p.add_argument('out_dir', type=Path)
    p.add_argument('--seed', type=int, default=20261223)
    a = p.parse_args(argv)
    raw = a.input.read_bytes()
    data = json.loads(raw)
    test = test_roster(data)
    order = test[:]
    random.Random(a.seed).shuffle(order)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    mapping = {f'L{i:03d}': k for i, k in enumerate(order, 1)}
    (a.out_dir / 'intent_label_mapping.json').write_text(json.dumps(dict(
        input_sha256=hashlib.sha256(raw).hexdigest(), roster_sha256=roster_sha256(data), seed=a.seed,
        pairs_sha256=pairs_sha256(mapping, data),
        taxonomy=[c for c, _ in CATEGORIES], mapping=mapping), indent=1) + '\n', encoding='utf-8')
    with (a.out_dir / 'intent_labeling_sheet.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['label_id', 'question', 'intent', 'note'])
        for lid, k in mapping.items():
            w.writerow([lid, data['final'][k]['query'], '', ''])
    try:
        from openpyxl import Workbook
        from openpyxl.worksheet.datavalidation import DataValidation
        wb = Workbook()
        ws = wb.active
        ws.title = 'Gan_nhan'
        ws.append(['label_id', 'question', 'intent', 'note'])
        for lid, k in mapping.items():
            ws.append([lid, data['final'][k]['query'], None, None])
        dv = DataValidation(type='list', formula1='"' + ','.join(c for c, _ in CATEGORIES) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f'C2:C{len(mapping) + 1}')
        ws.column_dimensions['B'].width = 90
        guide = wb.create_sheet('Huong_dan')
        guide.append(['Mã nhãn', 'Định nghĩa'])
        for c, d in CATEGORIES:
            guide.append([c, d])
        guide.append([])
        guide.append(['Cách làm', 'Đọc từng câu hỏi, chọn một nhãn ở cột intent. Không cần biết hệ thống trả lời thế nào.'])
        wb.save(a.out_dir / 'intent_labeling_sheet.xlsx')
    except ImportError:
        pass
    (a.out_dir / ISSUE).write_text(json.dumps(dict(
        input_sha256=hashlib.sha256(raw).hexdigest(),
        mapping_sha256=hashlib.sha256((a.out_dir / 'intent_label_mapping.json').read_bytes()).hexdigest(),
        sheet_csv_sha256=hashlib.sha256((a.out_dir / 'intent_labeling_sheet.csv').read_bytes()).hexdigest()),
        indent=1) + '\n', encoding='utf-8')
    print('SHEET_WRITTEN', len(mapping), 'questions in', a.out_dir, '(private; do not commit)')


if __name__ == '__main__':
    main()
