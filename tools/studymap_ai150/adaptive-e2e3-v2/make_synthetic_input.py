"""Write a SYNTHETIC stand-in with the same shape as StudyMap_228_AI.json.

Only for checking that the v2 pipeline, checkpoints and analysis run end to end. Synthetic rows are
flagged in every output and must never be reported as results. No real question or document text.
"""
import hashlib
import json
import random
import sys
from pathlib import Path

WORDS = ('mang giao thuc goi tin dinh tuyen bang thong do tre khung du lieu ma hoa khoa chinh bang quan he '
         'chuan hoa truy van chi muc giao dich khoa ngoai tien trinh luong bo nho trang lich bieu ngat '
         'thanh ghi bo dem may chu may khach phien xac thuc quyen han tep thu muc he dieu hanh nhan '
         'thuat toan do phuc tap mang no ron ham mat mat gradient tham so lop an do chinh xac du doan').split()
TEMPLATES = [('{a} {b} là gì?', 'definition'), ('Có bao nhiêu {a} trong {b}?', 'numerical'),
             ('{a} {b} được dùng ở đâu?', 'factoid'), ('So sánh {a} và {b}.', 'comparison'),
             ('Giải thích vì sao {a} ảnh hưởng {b}.', 'explanation'), ('Tóm tắt phần {a} {b}.', 'summary'),
             ('{a} {b} {c} như thế nào trong hệ thống?', 'other')]
STATUS = ['answerable'] * 116 + ['partially_answerable'] * 7 + ['ambiguous'] * 5 + ['contradiction'] * 2 + \
         ['false_premise'] * 5 + ['out_of_scope'] * 10 + ['unanswerable'] * 5


def main(out):
    rng = random.Random(7)
    documents = []
    sizes = [720, 720, 720, 630, 720]
    for d, n in enumerate(sizes, 1):
        text = ' '.join(rng.choice(WORDS) + str(rng.randint(0, 40)) for _ in range(n))
        documents.append(dict(id=f'synthetic-doc-{d}', split='test', text=text))
    documents.append(dict(id='synthetic-dev', split='dev', text=' '.join(rng.choice(WORDS) for _ in range(300))))
    for d in documents:
        d['sha'] = hashlib.sha256(d['text'].encode()).hexdigest()
    final = {}
    statuses = STATUS[:]
    rng.shuffle(statuses)
    for i, status in enumerate(statuses, 1):
        doc = rng.choice(documents[:5])
        words = doc['text'].split(' ')
        start_word = rng.randrange(0, len(words) - 12)
        offsets, pos = [], 0
        for w in words:
            offsets.append(pos)
            pos += len(w) + 1
        a = offsets[start_word]
        b = offsets[start_word + 8] + len(words[start_word + 8])
        template, _ = rng.choice(TEMPLATES)
        picked = words[start_word:start_word + 9]
        query = template.format(a=' '.join(picked[:2]), b=' '.join(picked[3:5]), c=picked[6])
        spans = [dict(doc=doc['id'], start=a, end=b, text=doc['text'][a:b])] if status in ('answerable', 'partially_answerable') else []
        final[f'T{i:03d}'] = dict(split='test', query=query, decision='approve', done=True, skip=False, spans=spans, status=status)
    for i in range(1, 79):
        final[f'D{i:03d}'] = dict(split='dev', query='dev synthetic', decision='approve', done=True, skip=False, spans=[], status='unanswerable')
    data = dict(human_reviewer_count=0, blind=False, locked=True, synthetic=True, documents=documents, final=final)
    Path(out).write_text(json.dumps(data, ensure_ascii=False))
    print(hashlib.sha256(Path(out).read_bytes()).hexdigest())


if __name__ == '__main__':
    main(sys.argv[1])
