"""Figures (SVG + PNG 300 DPI), the paper workbook and the combined v1-v2 table, from results/*.csv.

Also writes the full private per-query CSV next to the private JSONL (never into Git).
Usage: python make_outputs.py PRIVATE_DIR RESULTS_DIR FIGURES_DIR
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np

from v2common import CONFIGS, read_jsonl, write_csv

NAVY, TEAL, GRAY, LIGHT = '#1F3A5F', '#2A9D8F', '#8D99AE', '#D9DEE5'
COLOR = {'Fixed E2': GRAY, 'Fixed E3': NAVY, 'Adaptive': TEAL, 'Random': LIGHT}
NAME = {'Fixed E2': 'E2 cố định', 'Fixed E3': 'E3 cố định', 'Adaptive': 'Adaptive', 'Random': 'Ngẫu nhiên (TB)'}


def rd(path):
    with Path(path).open(encoding='utf-8') as f:
        return list(csv.DictReader(f))


def fnum(x):
    return float(x) if x not in ('', None) else float('nan')


def setup():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 9, 'axes.edgecolor': '#444444',
                         'axes.spines.top': False, 'axes.spines.right': False, 'figure.facecolor': 'white',
                         'axes.facecolor': 'white', 'savefig.facecolor': 'white', 'svg.fonttype': 'none',
                         'axes.grid': True, 'grid.color': '#E6E6E6', 'grid.linewidth': .6, 'axes.axisbelow': True,
                         'svg.hashsalt': 'adaptive-e2e3-v2'})  # stable SVG ids across re-exports
    return plt


def save(fig, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(folder / f'{name}.svg', metadata={'Date': None})
    fig.savefig(folder / f'{name}.png', dpi=300, metadata={'Software': None})


def figures(res, out):
    plt = setup()
    summary = {r['configuration']: r for r in rd(res / 'benchmark_summary.csv')}
    rand = {(r['design'], r['metric']): r for r in rd(res / 'random_baseline_summary.csv')}
    keys = [('recall_at_6', 'Recall@6'), ('precision_at_6', 'Precision@6'), ('mrr_at_6', 'MRR@6'),
            ('ndcg_at_6', 'nDCG@6'), ('hit_at_6', 'Hit@6')]
    # 1 quality comparison
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    x = np.arange(len(keys))
    series = list(CONFIGS) + ['Random']
    w = .2
    for j, s in enumerate(series):
        vals = [fnum(rand[('uniform150', lab)]['sim_mean']) if s == 'Random' else fnum(summary[s][k]) for k, lab in keys]
        bars = ax.bar(x + (j - 1.5) * w, vals, w, color=COLOR[s], label=NAME[s], edgecolor='#444444' if s == 'Random' else 'none', linewidth=.4)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + .01, f'{v:.3f}'.replace('.', ','), ha='center', va='bottom', fontsize=6, rotation=90)
    ax.set_xticks(x, [lab for _, lab in keys])
    ax.set_ylim(0, 1.15)
    ax.set_ylabel('Giá trị trung bình (123 truy vấn)')
    ax.legend(ncol=4, fontsize=7, loc='upper center', frameon=False, bbox_to_anchor=(.5, 1.12))
    save(fig, out, 'fig1_chat_luong')
    plt.close(fig)
    # 2 random distribution
    hist = json.loads((res / 'random_baseline_hist.json').read_text())
    h = hist['hist']['nDCG@6']
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    edges = np.array(h['edges'])
    ax.bar(edges[:-1], h['counts'], width=np.diff(edges), align='edge', color=LIGHT, edgecolor=GRAY, linewidth=.3,
           label=f'Định tuyến ngẫu nhiên ({hist["B"]:,} lần)'.replace(',', '.'))
    for v, lab, col, ls in ((h['adaptive'], 'Adaptive', TEAL, '-'), (h['e2'], 'E2 cố định', GRAY, '--'), (h['e3'], 'E3 cố định', NAVY, '--')):
        ax.axvline(v, color=col, ls=ls, lw=1.4, label=f'{lab}: {v:.4f}'.replace('.', ','))
    ax.set_xlabel('nDCG@6 trung bình trên 123 truy vấn')
    ax.set_ylabel('Số lần mô phỏng')
    ax.legend(fontsize=7, frameon=False)
    save(fig, out, 'fig2_phan_bo_ngau_nhien')
    plt.close(fig)
    # 3 CI of nDCG differences
    ci = [r for r in rd(res / 'bootstrap_ci.csv') if r['metric'] == 'nDCG@6']
    names = {'Fixed E3 - Fixed E2': 'E3 − E2', 'Adaptive - Fixed E3': 'Adaptive − E3', 'Adaptive - Fixed E2': 'Adaptive − E2',
             'E3 - E2 | Adaptive chose E2': 'E3 − E2 (nhóm chọn E2)', 'E3 - E2 | Adaptive chose E3': 'E3 − E2 (nhóm chọn E3)',
             '(E3 - E2 | chose E3) - (E3 - E2 | chose E2)': 'Chênh lệch giữa hai nhóm'}
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    for i, r in enumerate(ci):
        m, lo, hi = fnum(r['mean_diff']), fnum(r['ci95_low']), fnum(r['ci95_high'])
        y = len(ci) - 1 - i
        ax.errorbar(m, y, xerr=[[m - lo], [hi - m]], fmt='o', color=NAVY if i < 3 else TEAL, ecolor=GRAY, capsize=3, ms=4)
        ax.text(hi + .004, y, f'{m:.4f} [{lo:.4f}; {hi:.4f}]'.replace('.', ','), va='center', fontsize=6.5)
    ax.axvline(0, color='#444444', lw=.8)
    ax.set_yticks(range(len(ci)), [names.get(r['comparison'], r['comparison']) for r in ci][::-1])
    ax.set_xlabel('Chênh lệch nDCG@6, khoảng tin cậy 95% (bootstrap ghép cặp)')
    xmin = min(fnum(r['ci95_low']) for r in ci)
    xmax = max(fnum(r['ci95_high']) for r in ci)
    ax.set_xlim(min(xmin, 0) - .01, xmax + .09)
    save(fig, out, 'fig3_khoang_tin_cay_ndcg')
    plt.close(fig)
    # 4 gain by query group
    g = [r for r in rd(res / 'group_comparison.csv') if r['metric'] == 'nDCG@6' and (r['group'].startswith('reason:') or r['group'].startswith('route_'))]
    lab = {'route_E2_FAST': 'Nhóm chọn E2', 'route_E3_QUALITY': 'Nhóm chọn E3'}
    vi_reason = {'single_source_lookup': 'tra cứu một nguồn', 'uncertain_intent': 'ý định chưa rõ', 'explanation': 'giải thích',
                 'comparison': 'so sánh', 'multi_intent': 'nhiều ý', 'summary': 'tóm tắt', 'ambiguous': 'mơ hồ/phủ định',
                 'multi_document': 'nhiều tài liệu', 'multi_entity': 'nhiều thực thể', 'follow_up': 'câu hỏi nối tiếp'}
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    ys = range(len(g))
    for y, r in zip(ys, g):
        m, lo, hi = fnum(r['mean_delta']), fnum(r['ci95_normal_low']), fnum(r['ci95_normal_high'])
        name = lab.get(r['group']) or 'Luật: ' + vi_reason.get(r['group'].split(':', 1)[1], r['group'].split(':', 1)[1])
        ax.barh(y, m, color=TEAL if r['group'].startswith('route') else NAVY, height=.6)
        ax.errorbar(m, y, xerr=[[m - lo], [hi - m]], fmt='none', ecolor=GRAY, capsize=2)
        ax.text(max(hi, m) + .005, y, f'n = {r["n"]}', va='center', fontsize=6.5)
        ax.text(-0.004, y, name, va='center', ha='right', fontsize=7)
    ax.set_yticks([])
    ax.axvline(0, color='#444444', lw=.8)
    ax.set_xlabel('ΔnDCG@6 trung bình (E3 − E2), thanh lỗi: KTC 95% xấp xỉ chuẩn')
    save(fig, out, 'fig4_cai_thien_theo_nhom')
    plt.close(fig)
    # 5 ECDF latency
    lat = rd(res / 'per_query_latency.csv')
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    for c in CONFIGS:
        v = np.sort([fnum(r['total_latency_ms']) for r in lat if r['configuration'] == c])
        ax.step(v, np.arange(1, len(v) + 1) / len(v), where='post', color=COLOR[c], lw=1.5, label=NAME[c])
    ax.set_xscale('log')
    ax.set_xlabel('Thời gian truy xuất mỗi truy vấn (ms, thang log)')
    ax.set_ylabel('Tỷ lệ tích lũy')
    ax.legend(frameon=False, fontsize=7)
    save(fig, out, 'fig5_ecdf_do_tre')
    plt.close(fig)
    # 6 mean / p50 / p95
    ls = {r['configuration']: r for r in rd(res / 'latency_summary.csv') if r['group'] == 'all' and r['repetition'] == 'pooled'}
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    stats = [('mean', 'Trung bình'), ('p50', 'P50'), ('p95', 'P95')]
    x = np.arange(len(stats))
    for j, c in enumerate(CONFIGS):
        vals = [fnum(ls[c][k]) for k, _ in stats]
        bars = ax.bar(x + (j - 1) * .26, vals, .26, color=COLOR[c], label=NAME[c])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v * 1.08, f'{v:,.0f}'.replace(',', '.'), ha='center', fontsize=6)
    ax.set_yscale('log')
    ax.set_xticks(x, [s for _, s in stats])
    ax.set_ylabel('ms (thang log)')
    ax.legend(frameon=False, fontsize=7)
    save(fig, out, 'fig6_mean_p50_p95')
    plt.close(fig)
    # 7 stage breakdown
    bd = {r['configuration']: r for r in rd(res / 'latency_breakdown.csv') if r['group'] == 'all'}
    stages = [('routing_ms', 'Định tuyến', '#B8C4D6'), ('bm25_ms', 'BM25', '#6C8EBF'), ('embedding_ms', 'Embedding truy vấn', GRAY),
              ('dense_search_ms', 'FAISS', '#A8DADC'), ('fusion_ms', 'RRF', '#5E6B7D'), ('reranking_ms', 'Xếp hạng lại', NAVY),
              ('unattributed_ms', 'Khác', '#EEEEEE')]
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    left = np.zeros(len(CONFIGS))
    for key, name, col in stages:
        vals = np.array([fnum(bd[c][f'{key}_mean']) for c in CONFIGS])
        ax.barh([NAME[c] for c in CONFIGS], vals, left=left, color=col, label=name, edgecolor='white', linewidth=.4)
        left += vals
    for y, c in enumerate(CONFIGS):
        ax.text(left[y] * 1.01, y, f'{left[y]:,.0f} ms'.replace(',', '.'), va='center', fontsize=7)
    ax.set_xlabel('Thời gian trung bình mỗi truy vấn theo thành phần (ms)')
    ax.set_xlim(0, left.max() * 1.18)
    ax.legend(ncol=4, fontsize=6.5, frameon=False, loc='lower center', bbox_to_anchor=(.5, 1.0))
    save(fig, out, 'fig7_phan_ra_thoi_gian')
    plt.close(fig)
    # 8 trade-off
    fig, ax = plt.subplots(figsize=(5.6, 3.6))
    for c in CONFIGS:
        xm, yv = fnum(ls[c]['mean']), fnum(summary[c]['ndcg_at_6'])
        ax.scatter(xm, yv, s=60, color=COLOR[c], zorder=3, edgecolor='white')
        ax.annotate(f'{NAME[c]}\n{yv:.4f}; {xm:,.0f} ms'.replace(',', 'X').replace('.', ',').replace('X', '.'), (xm, yv),
                    textcoords='offset points', xytext=(8, -14 if c == 'Adaptive' else 6), fontsize=7)
    ax.set_xscale('log')
    ax.set_xlabel('Thời gian trung bình mỗi truy vấn (ms, thang log)')
    ax.set_ylabel('nDCG@6 (123 truy vấn)')
    lo = min(fnum(summary[c]['ndcg_at_6']) for c in CONFIGS)
    hi = max(fnum(summary[c]['ndcg_at_6']) for c in CONFIGS)
    ax.set_ylim(lo - .02, hi + .02)
    save(fig, out, 'fig8_danh_doi')
    plt.close(fig)


def workbook(res, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    wb.remove(wb.active)
    sheets = [('Tong_hop', 'benchmark_summary.csv'), ('Ngau_nhien', 'random_baseline_summary.csv'), ('KTC_bootstrap', 'bootstrap_ci.csv'),
              ('Kiem_dinh', 'statistical_tests.csv'), ('Nhom', 'group_comparison.csv'), ('Loi_dinh_tuyen', 'routing_error_analysis.csv'),
              ('Phan_bo_dinh_tuyen', 'routing_distribution.csv'), ('Do_tre', 'latency_summary.csv'), ('Do_tre_KTC', 'latency_ci.csv'),
              ('Phan_ra', 'latency_breakdown.csv'), ('Chan_doan_do_tre', 'latency_diagnostics.csv'), ('V1_V2', 'v1_vs_v2.csv'),
              ('Doi_chieu_nhom_v1', 'prior_group_recheck.csv'), ('Nhay_tai_lieu', 'document_sensitivity.csv'),
              ('Tung_truy_van', 'per_query_quality.csv')]
    for title, name in sheets:
        p = res / name
        if not p.exists():
            continue
        ws = wb.create_sheet(title)
        rows = rd(p)
        if not rows:
            continue
        ws.append(list(rows[0]))
        for c in ws[1]:
            c.font = Font(bold=True, color='FFFFFF')
            c.fill = PatternFill('solid', fgColor='1F3A5F')
        for r in rows:
            vals = []
            for v in r.values():
                try:
                    vals.append(float(v) if v not in ('', 'True', 'False') and not v.startswith(('{', '[')) else v)
                except ValueError:
                    vals.append(v)
            ws.append(vals)
        ws.freeze_panes = 'A2'
    import datetime
    stamp = datetime.datetime(2026, 1, 1)
    wb.properties.created = wb.properties.modified = stamp  # stable workbook bytes across re-exports
    wb.save(path)


def main(private_dir: Path, res: Path, fig_dir: Path):
    a, b = rd(res / 'v1_vs_v2_quality.csv'), rd(res / 'v1_vs_v2_latency.csv') if (res / 'v1_vs_v2_latency.csv').exists() else []
    write_csv(res / 'v1_vs_v2.csv', a + b)
    for name in ('quality', 'latency'):
        src = private_dir / f'{name}.jsonl'
        if src.exists():
            rows = read_jsonl(src)
            write_csv(private_dir / f'{name}_rows.csv', rows)
    figures(res, fig_dir)
    workbook(res, res / 'BANG_SO_LIEU_BAI_BAO.xlsx')
    print('outputs written')


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
