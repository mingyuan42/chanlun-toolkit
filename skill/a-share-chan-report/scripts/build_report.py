#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基于缠论分析结果 + 人工研判 JSON，套用 HTML 模板生成 ECharts 研报，
并执行内联 JS 语法自检（node --check）。支持日线主图 + 可选 30 分钟副图。

用法：
  python3 build_report.py \
      --csv <kline.csv> --analysis <analysis.json> \
      [--csv30 <kline30.csv> --analysis30 <analysis30.json>] \
      --narrative <narrative.json> --template <report_template.html> --out <output.html>

narrative.json 字段见 references/narrative_schema.md。
"""
import argparse
import json
import os
import re
import subprocess
import pandas as pd


def build_data_js(csv_path, analysis, prefix='', zcolor='#1a5fb4', zlabel='日线中枢', max_bi_points=12, bi_labels=True):
    """生成一组图表的 JS 数据数组。prefix 用于多周期区分（如 'M30_'）。

    输出三组缠论结构标注数据：
      - MARKAREA：中枢区间（带文字标签"中枢N 区间"）
      - MARKLINES：中枢上下沿水平线（ZG/ZD），窄中枢也能看清
      - BIPOINTS：笔的顶底分型点（顶绿倒三角 / 底红正三角）
    """
    df = pd.read_csv(csv_path)
    df['date'] = pd.to_datetime(df['date'])
    df = df.set_index('date').sort_index()

    has_time = (df.index.hour != 0).any() or (df.index.minute != 0).any()
    fmt = '%m-%d %H:%M' if has_time else '%m-%d'
    dates = [d.strftime(fmt) for d in df.index]

    ohlc = [[round(r.open, 2), round(r.close, 2), round(r.low, 2), round(r.high, 2)]
            for r in df.itertuples()]
    vols = [round(r.volume / 10000, 1) for r in df.itertuples()]

    c = df['close']
    dif = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    dea = dif.ewm(span=9, adjust=False).mean()
    hist = (dif - dea) * 2

    idx = {d.strftime(fmt): i for i, d in enumerate(df.index)}
    bis = analysis.get('bis', [])
    biline = []
    for b in bis:
        for node in (b['start'], b['end']):
            key = node['dt'][5:16] if has_time else node['dt'][5:10]
            if key in idx:
                biline.append([key, node['price']])

    # 笔的顶底分型点：取最近 max_bi_points 笔的端点，去重（相邻笔共享端点）
    bipoints = []
    seen = set()
    for b in bis[-max_bi_points:]:
        for node in (b['start'], b['end']):
            key = node['dt'][5:16] if has_time else node['dt'][5:10]
            if key not in idx or key in seen:
                continue
            seen.add(key)
            is_top = (node['type'] == 'top')
            col = '#0f9d58' if is_top else '#d93025'  # 顶分型绿、底分型红
            bipoints.append({
                'value': [key, node['price']],
                'symbol': 'triangle',
                'symbolRotate': 0 if is_top else 180,  # 顶朝上标记高点、底朝下标记低点
                'symbolSize': 11,
                'itemStyle': {'color': col, 'borderColor': '#fff', 'borderWidth': 1},
                'label': {'show': bi_labels, 'formatter': f"{node['price']:.2f}",
                          'position': 'top' if is_top else 'bottom',
                          'fontSize': 10, 'fontWeight': 'bold', 'color': col},
            })

    # 买卖点：按引擎 bsp 标注，valid 实心、invalidated 淡化；买红/卖绿
    bsp_points = []
    for b in analysis.get('bsp', []):
        key = b['dt'][5:16] if has_time else b['dt'][5:10]
        if key not in idx:
            continue
        is_buy = b.get('dir') == 'buy'
        col = '#c62828' if is_buy else '#0b7a4b'
        invalid = b.get('status') == 'invalidated'
        tip = f"{b['dt'][:16]} {b['label']} @ {b['price']:.2f} · {b.get('status', '')}"
        if b.get('invalidated_dt'):
            tip += f"（失效于 {b['invalidated_dt'][:16]}）"
        bsp_points.append({
            'value': [key, b['price']],
            'tip': tip,
            'symbol': 'circle',
            'symbolSize': 8,
            'itemStyle': {'color': '#ffffff' if invalid else col, 'borderColor': col,
                          'borderWidth': 1.6, 'opacity': 0.9 if invalid else 1},
            'label': {
                'show': not invalid, 'formatter': b['label'],
                'position': 'bottom' if is_buy else 'top', 'distance': 4,
                'fontSize': 9.5, 'fontWeight': 'bold',
                'color': '#94a3b8' if invalid else col,
                'backgroundColor': 'rgba(255,255,255,0.9)', 'padding': [1, 3],
                'borderColor': 'rgba(255,255,255,0)', 'borderRadius': 2,
            },
        })

    # 中枢：区间底色 + 文字标签；上下沿水平线（窄中枢也可见）
    markarea = []
    marklines = []
    for i, z in enumerate(analysis.get('zss', [])):
        sd = z['start_dt'][5:16] if has_time else z['start_dt'][5:10]
        ed = z['end_dt'][5:16] if has_time else z['end_dt'][5:10]
        zname = f"{zlabel}{i+1} {z['zd']:.2f}-{z['zg']:.2f}"
        markarea.append([
            {'name': zname, 'xAxis': sd, 'yAxis': z['zd'],
             'label': {'show': True, 'formatter': f"中枢{i+1}", 'position': 'insideTop',
                       'color': zcolor, 'fontSize': 11, 'fontWeight': 'bold'}},
            {'xAxis': ed, 'yAxis': z['zg']},
        ])
        marklines.append({'yAxis': round(z['zg'], 2),
                          'label': {'formatter': f"ZG {z['zg']:.2f}", 'position': 'insideEndTop',
                                    'color': zcolor, 'fontSize': 10, 'fontWeight': 'bold'}})
        marklines.append({'yAxis': round(z['zd'], 2),
                          'label': {'formatter': f"ZD {z['zd']:.2f}", 'position': 'insideEndBottom',
                                    'color': zcolor, 'fontSize': 10, 'fontWeight': 'bold'}})

    def arr(name, val):
        return f'const {prefix}{name}=' + json.dumps(val, ensure_ascii=False) + ';'

    lines = [
        arr('DATES', dates), arr('OHLC', ohlc), arr('VOLS', vols),
        arr('DIF', [round(float(x), 3) for x in dif]),
        arr('DEA', [round(float(x), 3) for x in dea]),
        arr('HIST', [round(float(x), 3) for x in hist]),
        arr('BILINE', biline),
        arr('BIPOINTS', bipoints),
        arr('BSPOINTS', bsp_points),
        arr('MARKLINES', marklines),
        f'const {prefix}MARKAREA=' + json.dumps(markarea, ensure_ascii=False) + ';',
    ]
    return '\n'.join(lines), markarea


def _has_time_dt(dt_list):
    return any(d[11:16] not in ('00:00', '') for d in dt_list)


def _fmt_dt(s, has_time):
    return s[:16] if has_time else s[:10]


def bi_rows_html(bis, n=8):
    if not bis:
        return ''
    has_time = _has_time_dt([b['start']['dt'] for b in bis] + [b['end']['dt'] for b in bis])
    rows = []
    for b in bis[-n:]:
        dcls = 'up' if b['dir'] == 'up' else 'down'
        dlab = '向上' if b['dir'] == 'up' else '向下'
        rows.append(
            f"<tr><td class=\"mono\">{_fmt_dt(b['start']['dt'], has_time)} "
            f"<span class=\"muted\">{b['start']['type']} {b['start']['price']}</span></td>"
            f"<td class=\"mono\">{_fmt_dt(b['end']['dt'], has_time)} "
            f"<span class=\"muted\">{b['end']['type']} {b['end']['price']}</span></td>"
            f"<td><span class=\"{dcls}\">{dlab}</span></td>"
            f"<td class=\"num\">{b['chg_pct']:+.1f}%</td></tr>")
    return '\n'.join(rows)


def overview_rows_html(analysis, a30=None):
    """结构快照表（引擎 v4 字段自动汇总，无需 narrative 提供）。"""
    items = [('日线', analysis)]
    if a30 is not None:
        items.append(('30 分钟', a30))
    rows = []
    for name, an in items:
        segs = an.get('segs') or []
        if segs:
            s = segs[-1]
            seg_txt = (f"{len(segs)} 段 · 末段 {s['dir']} {s['start_bi']}~{s['end_bi']} · "
                       f"<span class=\"mono\">{s['basis']}</span>"
                       f"（{'已确认' if s['confirmed'] else '待确认'}）")
        else:
            seg_txt = '—'
        trend = an.get('trend') or {}
        kind = trend.get('kind', '—')
        kind_cn = {'uptrend': '上涨趋势', 'downtrend': '下跌趋势',
                   'consolidation': '盘整 / 扩展'}.get(kind, '')
        pos_cn = {'above': '中枢上方', 'inside': '中枢内部',
                  'below': '中枢下方', 'none': '—'}.get(trend.get('last_zs_pos', ''), '')
        trend_txt = f"<b>{kind}</b>"
        if kind_cn:
            trend_txt += f"<br><span class=\"muted\">{kind_cn} · 收盘{pos_cn}"
            if trend.get('last_zs_pct') is not None:
                trend_txt += f" {trend['last_zs_pct']:+.2f}%"
            trend_txt += "</span>"
        bsp = an.get('bsp') or []
        n_valid = sum(1 for x in bsp if x.get('status') == 'valid')
        n_inv = sum(1 for x in bsp if x.get('status') == 'invalidated')
        bsp_txt = (f"<b>{len(bsp)}</b> 条<br><span class=\"muted\">valid {n_valid} / "
                   f"invalidated {n_inv}</span>") if bsp else '—'
        rows.append(
            f"<tr><td><b>{name}</b></td>"
            f"<td class=\"num\">{an.get('bars', 0)} / {an.get('merged_bars', 0)}</td>"
            f"<td class=\"num\">{an.get('fx_count', 0)}</td>"
            f"<td class=\"num\">{len(an.get('bis', []))}</td>"
            f"<td class=\"num\">{len(an.get('zss', []))}</td>"
            f"<td>{seg_txt}</td><td>{trend_txt}</td><td>{bsp_txt}</td></tr>")
    return '\n'.join(rows)


def bsp_rows_html(analysis):
    """引擎 bsp 列表（带失效位与状态）自动表格行。"""
    bsp = analysis.get('bsp') or []
    if not bsp:
        return '<tr><td colspan="7" class="muted">无买卖点信号</td></tr>'
    has_time = _has_time_dt([b['dt'] for b in bsp])
    rows = []
    for b in bsp:
        dcls = 'b-buy' if b.get('dir') == 'buy' else 'b-sell'
        if b.get('status') == 'invalidated':
            st = '<span class="badge b-invalid">invalidated</span>'
        else:
            st = '<span class="badge b-ok">valid</span>'
        inv = b.get('invalidated_dt')
        inv_txt = _fmt_dt(inv, has_time) if inv else '—'
        rows.append(
            f"<tr><td><span class=\"badge {dcls}\">{b['label']}</span></td>"
            f"<td class=\"mono\">{_fmt_dt(b['dt'], has_time)}</td>"
            f"<td class=\"num\">{b['price']:.2f}</td>"
            f"<td class=\"num\">{b['stop_price']:.2f}</td>"
            f"<td>{st}</td><td class=\"mono\">{inv_txt}</td>"
            f"<td>{b.get('detail', '')}</td></tr>")
    return '\n'.join(rows)


def js_check(js_text):
    try:
        p = subprocess.run(['node', '--check'], input=js_text,
                           capture_output=True, text=True, timeout=30)
        if p.returncode == 0:
            return True, 'JS语法校验通过'
        return False, 'JS语法错误: ' + (p.stderr or p.stdout)[:1000]
    except FileNotFoundError:
        return None, '未找到 node，跳过语法自检（请人工核验）'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', required=True)
    ap.add_argument('--analysis', required=True)
    ap.add_argument('--csv30', default=None)
    ap.add_argument('--analysis30', default=None)
    ap.add_argument('--narrative', required=True)
    ap.add_argument('--template', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    with open(args.analysis, encoding='utf-8') as f:
        analysis = json.load(f)
    with open(args.narrative, encoding='utf-8') as f:
        nar = json.load(f)
    with open(args.template, encoding='utf-8') as f:
        tpl = f.read()

    data_js, markarea = build_data_js(args.csv, analysis, '',
                                      zcolor='#1a5fb4', zlabel='日线中枢')

    has_30 = bool(args.csv30 and args.analysis30)
    a30 = None
    if has_30:
        with open(args.analysis30, encoding='utf-8') as f:
            a30 = json.load(f)
        data_js30, markarea30 = build_data_js(args.csv30, a30, 'M30_',
                                              zcolor='#8e44ad', zlabel='30分中枢', max_bi_points=10,
                                              bi_labels=False)
        data_js += '\n' + data_js30
        tpl = tpl.replace('__M30_BI_ROWS__', bi_rows_html(a30.get('bis', [])))
        tpl = tpl.replace('__M30_BSP_ROWS__', bsp_rows_html(a30))
    else:
        tpl = re.sub(r'<!--M30_START-->.*?<!--M30_END-->', '', tpl, flags=re.S)

    mapping = {
        '__TITLE__': nar.get('title', '缠论走势分析'),
        '__H1__': nar.get('h1', '缠论走势分析'),
        '__META__': nar.get('meta', ''),
        '__VERDICT__': nar.get('verdict', ''),
        '__TLDR_ITEMS__': nar.get('tldr_items', ''),
        '__KPI_CARDS__': nar.get('kpi_cards', ''),
        '__CHART_NOTE__': nar.get('chart_note', ''),
        '__OVERVIEW_ROWS__': overview_rows_html(analysis, a30),
        '__STEP1__': nar.get('step1', ''),
        '__STEP2__': nar.get('step2', ''),
        '__STEP3__': nar.get('step3', ''),
        '__STEP4__': nar.get('step4', ''),
        '__BI_ROWS__': bi_rows_html(analysis.get('bis', [])),
        '__BI_NOTE__': nar.get('bi_note', ''),
        '__DIV_TITLE__': nar.get('div_title', '背驰验证'),
        '__DIV_TABLE__': nar.get('div_table', ''),
        '__DIV_TEXT__': nar.get('div_text', ''),
        '__BP_ROWS__': nar.get('bp_rows', ''),
        '__BP_TEXT__': nar.get('bp_text', ''),
        '__LEVEL_ROWS__': nar.get('level_rows', ''),
        '__LEVEL_NOTE__': nar.get('level_note', ''),
        '__M30_SUMMARY__': nar.get('m30_summary', ''),
        '__M30_DIVERGENCE__': nar.get('m30_divergence', ''),
        '__M30_RESONANCE__': nar.get('m30_resonance', ''),
        '__RISK_ITEMS__': nar.get('risk_items', ''),
        '__DATA__': data_js,
        '__MARKAREA__': json.dumps(markarea, ensure_ascii=False),
        '__M30_MARKAREA__': json.dumps(markarea30, ensure_ascii=False) if has_30 else '[]',
    }
    for k, v in mapping.items():
        tpl = tpl.replace(k, str(v))

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(tpl)

    scripts = re.findall(r'<script(?![^>]*src=)[^>]*>(.*?)</script>', tpl, re.S)
    js_text = '\n'.join(scripts)
    ok, msg = js_check(js_text)
    print(f"[JS自检] {msg}")
    print(f"[报告生成] {args.out}  ({len(tpl.encode('utf-8'))} bytes, 30分钟副图: {'是' if has_30 else '否'})")
    if ok is False:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
