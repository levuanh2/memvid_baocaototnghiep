"""Publish aggregate data only, validate the entire roster before export."""
import csv
from pathlib import Path
import json
import math
import statistics
import argparse
import sys
from benchmark import prepare, aggregate, digest, require, store, ARMS, retrieval_metrics
from neural import PINS, REVISIONS
from resume_guard import checkpoint

METRICS = ['recall@6','precision@6','mrr','ndcg@6','hit6','top1','p50_ms','p95_ms']
NAMES = ['BM25','BGE-M3 FAISS','Hybrid RRF','BGE reranker','NLI','CRAG','Memory Tree','PRE_REVIEW']


def validate(record, arm, lock, labels):
    require(record['arm']==arm and record['lock']==digest(lock))
    rows=record['rows']
    require(set(rows)==set(labels) and len(rows)==lock['queries'])
    for key,(state,gold) in labels.items():
        row=rows[key]
        require(row['state']==state and math.isfinite(row['ms']) and row['ms']>=0)
        require(row['rank']==row['pool'][:6] and all(type(i) is int and 1<=i<=lock['chunks']
                                                     for i in row['pool']))
        score=retrieval_metrics(row['rank'],set(gold),6,metric_version=lock['metric']) if gold else None
        require(row['scores']==score)
    require(sum(r['scores'] is not None for r in rows.values())==lock['counts']['eligible'])
    return rows


def summarize(private, lock, labels):
    results=[]
    diffs=[]
    last=None
    for arm,name in zip(ARMS,NAMES):
        file=private/(arm+'.json')
        entry=dict(arm=arm,method=name,status='NOT_RUN',n=None)
        if file.exists():
            require(arm=='E0' or last is not None)
            record = checkpoint(private, arm, lock, labels)['value'] if arm in ARMS[:5] else json.loads(file.read_text())
            rows=validate(record,arm,lock,labels)
            entry.update(aggregate(rows),status='MEASURED' if arm!='E7' else 'PRE_REVIEW')
            if last is not None:
                change={'pair':arm+' − '+results[-1]['arm'],'n':entry['n']}
                for metric in ['recall@6','mrr','ndcg@6']:
                    change[metric]=statistics.mean(r['scores'][metric]-last[k]['scores'][metric]
                        for k,r in rows.items() if r['scores'] is not None)
                change['p50_ms']=entry['p50_ms']-results[-1]['p50_ms']
                diffs.append(change)
            if arm=='E4':
                entry['removed']=sum(len(last[k]['rank'])-len(r['rank']) for k,r in rows.items())
            if arm=='E5':
                entry['rewrites']=sum(r['rewrites'] for r in rows.values())
                entry['rewritten_queries']=sum(r['rewrites']>0 for r in rows.values())
            if arm=='E6':
                entry['fallbacks']=sum(r['fallback'] for r in rows.values())
            if arm=='E7':
                require(all(r['rank']==last[k]['rank'] for k,r in rows.items()))
            last=rows
        else:
            last=None
        results.append(entry)
    return results,diffs


def plots(out, measured):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt
    for key,title in [('recall@6','Recall@6'),('mrr','MRR@6'),('ndcg@6','nDCG@6'),('p50_ms','Latency p50 (ms)')]:
        fig,ax=plt.subplots(figsize=(7,3.7),layout='constrained')
        x=[r['arm'] for r in measured]
        y=[r[key] for r in measured]
        bars=ax.bar(x,y,color='#146861',width=.52)
        ax.bar_label(bars,fmt='%.4f',padding=3)
        ax.set_ylim(0,max(y)*1.18 if key=='p50_ms' else 1.1)
        ax.set_title(title+'   ·   AI-labelled exploratory',loc='left')
        ax.set_xlabel('150 truy vấn' if key=='p50_ms' else str(measured[0]['n'])+' truy vấn đủ điều kiện')
        ax.spines[['right','top']].set_visible(False)
        fig.savefig(out/(key.replace('@','_')+'.png'),dpi=150)
        plt.close(fig)


def report(source,private,out):
    lock,_,labels,_=prepare(source)
    require(json.loads((private/'lock.json').read_text())==lock)
    results,diffs=summarize(private,lock,labels)
    measured=[r for r in results if r['n']]
    require(measured)
    out.mkdir(mode=0o700,exist_ok=False)
    manifest=dict(lock, lock_digest=digest(lock),python=sys.version.split()[0],
                  configured_models=REVISIONS, expected_file_sha256=PINS,
                  scope_policy='no query or evidence dependent source selection',
                  measured=[r['arm'] for r in measured],hardware='CPU only, no GPU')
    if any(r['arm']=='E5' for r in measured):
        ext=json.loads((private/'extended-lock.json').read_text())
        require(ext['base']==digest(lock))
        manifest['extension']=ext
    manifest['attestation']='local measurement, no official SUCCESS or independent human review'
    manifest['model_usage']='configured pins describe dependencies, only measured arms were evaluated'
    store(out/'benchmark_manifest.json',manifest)
    stem='benchmark_e0_e7_ai_150'
    store(out/(stem+'.json'),dict(profile=lock['profile'],blind=False,human_reviewer_count=0,
                                 results=results,paired_deltas=diffs))
    with (out/(stem+'.csv')).open('x',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['profile','human_reviewer_count','blind','arm','method',
                                           'status','n',*METRICS,'removed','rewrites','rewritten_queries','fallbacks'])
        writer.writeheader()
        for r in results:
            writer.writerow(dict(profile=lock['profile'],human_reviewer_count=0,blind=False,**r))
    lines=['# StudyMap · Đánh giá truy xuất trên 150 câu Test','',
           'AI-labelled exploratory · human_reviewer_count=0 · blind=false. Không phải R7 chính thức.',
           '',f"Truy xuất trên cả {lock['queries']} câu, chấm {lock['counts']['eligible']} câu có bằng chứng. "
           f"Loại {lock['counts'].get('other_status',0)} câu có trạng thái khác. "
           f"Không ánh xạ được {lock['counts'].get('unmapped',0)} câu. "
           f"Bị từ chối {lock['counts'].get('rejected',0)} câu.",
           'Cả năm tài liệu Test đều được tìm kiếm. Chia 39 đoạn, mỗi đoạn tối đa 90 từ tách theo khoảng trắng. '
           'Trích dẫn khớp UTF-16. Nhãn đoạn suy ra theo giao khác khoảng trắng, không phải nhãn đoạn chấm trực tiếp.',
           '', 'Phiên bản '+lock['metric']+'. Độ trễ cộng thời gian từng bước cho 150 câu, không tính nạp model, tạo index hay ghi tệp. '
           'Đo trên CPU dùng chung, có tải nền. Không suy ra độ trễ phục vụ thực tế.',
           '', '| Nhánh | Trạng thái | Recall@6 | Precision@6 | MRR@6 | nDCG@6 | Hit@6 | Top-1 | p50 ms | p95 ms |',
           '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in results:
        lines.append('| '+r['arm']+' '+r['method']+' | '+r['status']+' | '+' | '.join(
            (str(r[k]) if k=='top1' else f'{r[k]:.4f}') if k in r else '—' for k in METRICS)+' |')
    lines.extend(['','## Chênh lệch cùng tập câu','','| Cặp | n | Δ Recall | Δ MRR | Δ nDCG | Δ p50 ms |',
                  '|---|---:|---:|---:|---:|---:|'])
    for d in diffs:
        lines.append('| '+d['pair']+' | '+str(d['n'])+' | '+' | '.join(
            f'{d[k]:+.4f}' for k in ('recall@6','mrr','ndcg@6','p50_ms'))+' |')
    if not diffs:
        lines.append('Chưa đủ hai nhánh đã đo để so sánh.')
    lines.extend(['','## Giới hạn','',
        'E0 đo khớp từ. E1 tìm gần nghĩa. E2 kết hợp hai danh sách bằng RRF. E3 xếp lại cùng pool E2. '
        'E4 kiểm tra mâu thuẫn giữa các đoạn. E5 cần viết lại truy vấn cục bộ khi điểm thấp. '
        'E6 cần cây ghi nhớ độc lập. E7 chỉ xét PRE_REVIEW, không đo tác dụng người duyệt.',
        'Không diễn giải ô trống thành điểm 0. Không suy hiệu quả nhân quả hay chất lượng câu trả lời từ phép đo truy xuất.'])
    lines.extend(['','## Diễn giải trên tập đã đo',''])
    for row in measured:
        if 'removed' in row:
            lines.append(f"E4 loại {row['removed']} lượt đoạn qua kiểm tra NLI.")
        if 'rewrites' in row:
            lines.append(f"E5 viết lại {row['rewrites']} lượt trên {row['rewritten_queries']} câu.")
        if 'fallbacks' in row:
            lines.append(f"E6 quay về E5 ở {row['fallbacks']}/150 câu.")
    for d in diffs:
        if d['pair'].startswith('E7'):
            lines.append('E7 lưu hàng chờ bằng chứng kế thừa E6. Không có tác động của người duyệt.')
            continue
        improved=sum(d[k]>1e-12 for k in ('recall@6','mrr','ndcg@6'))
        reduced=sum(d[k]<-1e-12 for k in ('recall@6','mrr','ndcg@6'))
        lines.append(f"- {d['pair']} có {improved} chỉ số tăng, {reduced} giảm và "
                     f"{3-improved-reduced} không thay đổi trong ba chỉ số truy xuất.")
    lines.append('Không chọn kiến trúc triển khai chỉ dựa trên tập Test gắn nhãn AI. '
                 'Cần khóa lựa chọn trên Dev và đối chiếu cả chi phí lẫn chất lượng câu trả lời.')
    (out/'benchmark_e0_e7_report_vi.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    plots(out,measured)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('source','private','out'):
        p.add_argument(key,type=Path)
    args=p.parse_args()
    report(args.source,args.private,args.out)
