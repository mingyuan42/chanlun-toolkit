#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基于缠论分析结果 + 人工研判 JSON，套用 HTML 模板生成 ECharts 多级别研报，
并执行内联 JS 语法自检（node --check）。

支持 周线 / 日线 / 30 分钟 / 5 分钟 四个级别（任意子集），按「大级别定方向、
小级别找买卖点」组织：结构快照 → 多级别联立（短线 / 中线 / 长线）→ 情景推演
→ 各级别图表与买卖点 / 笔序列 → 多级别背驰与买卖点 → 关键价位。

用法：
  # 四级别（推荐，--level 可重复，KEY ∈ week|day|m30|m5）
  python3 build_report.py \
      --level week:周线:week.csv:week_analysis.json \
      --level day:日线:day.csv:day_analysis.json \
      --level m30:30分钟:m30.csv:m30_analysis.json \
      --level m5:5分钟:m5.csv:m5_analysis.json \
      --narrative narrative.json --template report_template.html --out report.html

  # 兼容旧用法：日线 + 可选 30 分钟
  python3 build_report.py --csv day.csv --analysis day.json \
      [--csv30 m30.csv --analysis30 m30.json] \
      --narrative narrative.json --template report_template.html --out report.html

narrative.json 字段见 references/narrative_schema.md。
"""
import argparse
import json
import os
import re
import subprocess
import pandas as pd

# 级别定义：展示顺序固定为 大 → 小（长线 → 超短线）
LEVEL_DEFS = {
    'week': {
        'name': '周线', 'role': '长线', 'en': 'WEEKLY · LONG-TERM TREND',
        'prefix': 'W_', 'zlabel': '周线中枢',
        'color': '#0f766e', 'area_color': 'rgba(15,118,110,0.09)',
        'area_border': 'rgba(15,118,110,0.32)', 'line_color': 'rgba(15,118,110,0.62)',
        'max_bi': 12, 'bi_labels': False, 'dom': 'klineW', 'dom_macd': 'macdW',
        'interval': 10,
    },
    'day': {
        'name': '日线', 'role': '中线', 'en': 'DAILY · MEDIUM-TERM STRUCTURE',
        'prefix': 'D_', 'zlabel': '日线中枢',
        'color': '#1a5fb4', 'area_color': 'rgba(26,95,180,0.09)',
        'area_border': 'rgba(26,95,180,0.32)', 'line_color': 'rgba(26,95,180,0.62)',
        'max_bi': 12, 'bi_labels': False, 'dom': 'klineD', 'dom_macd': 'macdD',
        'interval': 10,
    },
    'm30': {
        'name': '30 分钟', 'role': '短线', 'en': '30-MIN · SHORT-TERM STRUCTURE',
        'prefix': 'M30_', 'zlabel': '30分中枢',
        'color': '#8e44ad', 'area_color': 'rgba(142,68,173,0.08)',
        'area_border': 'rgba(142,68,173,0.34)', 'line_color': 'rgba(142,68,173,0.62)',
        'max_bi': 10, 'bi_labels': False, 'dom': 'kline30', 'dom_macd': 'macd30',
        'interval': 30,
    },
    'm5': {
        'name': '5 分钟', 'role': '超短线', 'en': '5-MIN · INTRADAY STRUCTURE',
        'prefix': 'M5_', 'zlabel': '5分中枢',
        'color': '#b45309', 'area_color': 'rgba(180,83,9,0.09)',
        'area_border': 'rgba(180,83,9,0.34)', 'line_color': 'rgba(180,83,9,0.62)',
        'max_bi': 10, 'bi_labels': False, 'dom': 'kline5', 'dom_macd': 'macd5',
        'interval': 40,
    },
}
LEVEL_ORDER = ['week', 'day', 'm30', 'm5']


def build_data_js(csv_path, analysis, prefix='', zcolor='#1a5fb4', zlabel='日线中枢',
                  max_bi_points=12, bi_labels=True):
    """生成一个级别的图表 JS 数据数组（DATES/OHLC/VOLS/DIF/DEA/HIST/BILINE/
    BIPOINTS/BSPOINTS/MARKLINES/MARKAREA），全部带 prefix 以便多级别共存。

    日期键自动去歧义：分钟级用 MM-DD HH:MM，日线用 MM-DD；若跨度超过一年
    （如周线）MM-DD 会重复，则改用 YYYY-MM-DD 作为键与标签。
    """
    df = pd.read_csv(csv_path)
    df['date'] = pd.to_datetime(df['date'])
    df = df.set_index('date').sort_index()

    has_time = (df.index.hour != 0).any() or (df.index.minute != 0).any()
    full = [d.strftime('%Y-%m-%d %H:%M') if has_time else d.strftime('%Y-%m-%d')
            for d in df.index]
    if has_time:
        fmt = '%m-%d %H:%M'
        key_of = lambda dt: dt[5:16]
    else:
        md = [s[5:10] for s in full]
        if len(set(md)) < len(md):
            fmt = '%Y-%m-%d'
            key_of = lambda dt: dt[:10]
        else:
            fmt = '%m-%d'
            key_of = lambda dt: dt[5:10]
    dates = [d.strftime(fmt) for d in df.index]

    ohlc = [[round(r.open, 2), round(r.close, 2), round(r.low, 2), round(r.high, 2)]
            for r in df.itertuples()]
    vols = [round(r.volume / 10000, 1) for r in df.itertuples()]

    c = df['close']
    dif = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    dea = dif.ewm(span=9, adjust=False).mean()
    hist = (dif - dea) * 2

    idx = {d: i for i, d in enumerate(dates)}
    bis = analysis.get('bis', [])
    biline = []
    for b in bis:
        for node in (b['start'], b['end']):
            key = key_of(node['dt'])
            if key in idx:
                biline.append([key, node['price']])

    # 笔的顶底分型点：取最近 max_bi_points 笔的端点，去重（相邻笔共享端点）
    bipoints = []
    seen = set()
    for b in bis[-max_bi_points:]:
        for node in (b['start'], b['end']):
            key = key_of(node['dt'])
            if key not in idx or key in seen:
                continue
            seen.add(key)
            is_top = (node['type'] == 'top')
            col = '#0f9d58' if is_top else '#d93025'  # 顶分型绿、底分型红
            bipoints.append({
                'value': [key, node['price']],
                'symbol': 'triangle',
                'symbolRotate': 0 if is_top else 180,
                'symbolSize': 11,
                'itemStyle': {'color': col, 'borderColor': '#fff', 'borderWidth': 1},
                'label': {'show': bi_labels and not has_time, 'formatter': f"{node['price']:.2f}",
                          'position': 'top' if is_top else 'bottom',
                          'fontSize': 10, 'fontWeight': 'bold', 'color': col},
            })

    # 买卖点：按引擎 bsp 标注，valid 实心、invalidated 淡化；买红/卖绿
    bsp_points = []
    for b in analysis.get('bsp', []):
        key = key_of(b['dt'])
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
                'show': not invalid,
                'formatter': b['label'],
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
        sd = key_of(z['start_dt'])
        ed = key_of(z['end_dt'])
        zname = f"{zlabel}{i+1} {z['zd']:.2f}-{z['zg']:.2f}"
        markarea.append([
            {'name': zname, 'xAxis': sd, 'yAxis': z['zd'],
             'label': {'show': True, 'formatter': f"中枢{i+1}",
                       'position': 'insideTop', 'distance': 2,
                       'color': zcolor, 'fontSize': 10.5, 'fontWeight': 'bold',
                       'backgroundColor': 'rgba(255,255,255,0.78)', 'padding': [0, 3],
                       'borderRadius': 2}},
            {'xAxis': ed, 'yAxis': z['zg']},
        ])
        marklines.append({'yAxis': round(z['zg'], 2), 'label': {'show': False}})
        marklines.append({'yAxis': round(z['zd'], 2), 'label': {'show': False}})

    def arr(name, val, const=False):
        kw = 'const' if const else 'let'
        return f'{kw} {prefix}{name}=' + json.dumps(val, ensure_ascii=False) + ';'
    # 用 const 避免污染全局 let；多级别各用独立前缀
    lines = [
        arr('DATES', dates, True), arr('OHLC', ohlc, True), arr('VOLS', vols, True),
        arr('DIF', [round(float(x), 3) for x in dif], True),
        arr('DEA', [round(float(x), 3) for x in dea], True),
        arr('HIST', [round(float(x), 3) for x in hist], True),
        arr('BILINE', biline, True),
        arr('BIPOINTS', bipoints, True),
        arr('BSPOINTS', bsp_points, True),
        arr('MARKLINES', marklines, True),
        arr('MARKAREA', markarea, True),
    ]
    return '\n'.join(lines)


def _has_time_dt(dt_list):
    return any(d[11:16] not in ('00:00', '') for d in dt_list)


def _fmt_dt(s, has_time):
    return s[:16] if has_time else s[:10]


def bi_rows_html(bis, n=8):
    if not bis:
        return '<tr><td colspan="4" class="muted">无笔</td></tr>'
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
            f"<td class=\"num\">{b['chg_pct']:+.2f}%</td></tr>")
    return '\n'.join(rows)


def _kind_txt(an):
    trend = an.get('trend') or {}
    kind = trend.get('kind', '—')
    kind_cn = {'uptrend': '上涨趋势', 'downtrend': '下跌趋势',
               'consolidation': '盘整 / 中枢扩展'}.get(kind, '')
    pos_cn = {'above': '中枢上方', 'inside': '中枢内部',
              'below': '中枢下方', 'none': '—'}.get(trend.get('last_zs_pos', ''), '')
    txt = f"<b>{kind}</b>"
    if kind_cn:
        txt += f"<br><span class=\"muted\">{kind_cn} · 收盘{pos_cn}"
        if trend.get('last_zs_pct') is not None:
            txt += f" {trend['last_zs_pct']:+.2f}%"
        txt += "</span>"
    return txt


def _seg_txt(an):
    segs = an.get('segs') or []
    if not segs:
        return '—'
    s = segs[-1]
    return (f"{len(segs)} 段 · 末段 {s['dir']} {s['start_bi']}~{s['end_bi']} · "
            f"<span class=\"mono\">{s['basis']}</span>"
            f"（{'已确认' if s['confirmed'] else '待确认'}）")


def _bsp_summary(an):
    bsp = an.get('bsp') or []
    if not bsp:
        return '—'
    n_valid = sum(1 for x in bsp if x.get('status') == 'valid')
    n_inv = sum(1 for x in bsp if x.get('status') == 'invalidated')
    return (f"<b>{len(bsp)}</b> 条<br><span class=\"muted\">valid {n_valid} / "
            f"invalidated {n_inv}</span>")


def overview_rows_html(levels):
    """结构快照表（引擎 v4 字段自动汇总，无需 narrative 提供）。levels: [(key, name, analysis)]"""
    rows = []
    for key, name, an in levels:
        rows.append(
            f"<tr><td><b>{name}</b><br><span class=\"muted\">{LEVEL_DEFS[key]['role']}</span></td>"
            f"<td class=\"num\">{an.get('bars', 0)} / {an.get('merged_bars', 0)}</td>"
            f"<td class=\"num\">{an.get('fx_count', 0)}</td>"
            f"<td class=\"num\">{len(an.get('bis', []))}</td>"
            f"<td class=\"num\">{len(an.get('zss', []))}</td>"
            f"<td>{_seg_txt(an)}</td><td>{_kind_txt(an)}</td><td>{_bsp_summary(an)}</td></tr>")
    return '\n'.join(rows)


def matrix_rows_html(levels, nar):
    """多级别联立矩阵：结构列自动生成 + 「推演含义」列取 narrative 的 cell_<key>。"""
    rows = []
    for key, name, an in levels:
        d = LEVEL_DEFS[key]
        bsp = an.get('bsp') or []
        if bsp:
            valid_bsp = [x for x in bsp if x.get('status') == 'valid']
            b = valid_bsp[-1] if valid_bsp else bsp[-1]
            cls = 'b-buy' if b.get('dir') == 'buy' else 'b-sell'
            has_time = _has_time_dt([b['dt']])
            st_txt = 'valid' + ('' if b.get('confirmed', True) else ' · 待确认')
            n_valid = len(valid_bsp)
            n_inv = sum(1 for x in bsp if x.get('status') == 'invalidated')
            latest = (f"<span class=\"badge {cls}\">{b['label']}</span> "
                      f"<span class=\"mono\">{_fmt_dt(b['dt'], has_time)}</span> @ "
                      f"<b>{b['price']:.2f}</b><br><span class=\"muted\">{st_txt} · "
                      f"valid {n_valid} / invalidated {n_inv}</span>")
        else:
            latest = '—'
        cell = nar.get(f'cell_{key}', '') or '—'
        rows.append(
            f"<tr><td><b>{name}</b><br><span class=\"muted\">{d['role']}</span></td>"
            f"<td>{_kind_txt(an)}</td>"
            f"<td>{_seg_txt(an)}</td>"
            f"<td>{latest}</td>"
            f"<td>{cell}</td></tr>")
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
        elif not b.get('confirmed', True):
            st = '<span class="badge b-wait">valid · 待确认</span>'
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


def parse_level_specs(args):
    """返回按 LEVEL_ORDER 排序的 [(key, name, csv, analysis_json_path)]。"""
    raw = []
    if args.level:
        for spec in args.level:
            parts = spec.split(':', 3)
            if len(parts) != 4:
                raise SystemExit(f"--level 需要 KEY:NAME:CSV:JSON，收到: {spec}")
            key, name, csv, js = parts
            if key not in LEVEL_DEFS:
                raise SystemExit(f"--level KEY 必须是 {LEVEL_ORDER} 之一，收到: {key}")
            raw.append((key, name, csv, js))
    else:
        raw.append(('day', '日线', args.csv, args.analysis))
        if args.csv30 and args.analysis30:
            raw.append(('m30', '30 分钟', args.csv30, args.analysis30))
    seen = [r[0] for r in raw]
    if len(set(seen)) != len(seen):
        raise SystemExit(f"--level 存在重复级别: {seen}")
    raw.sort(key=lambda r: LEVEL_ORDER.index(r[0]))
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--level', action='append', default=[], metavar='KEY:NAME:CSV:JSON',
                    help='级别规格，可重复；KEY ∈ week|day|m30|m5')
    ap.add_argument('--csv', default=None, help='（兼容旧用法）日线 CSV')
    ap.add_argument('--analysis', default=None, help='（兼容旧用法）日线分析 JSON')
    ap.add_argument('--csv30', default=None)
    ap.add_argument('--analysis30', default=None)
    ap.add_argument('--narrative', required=True)
    ap.add_argument('--template', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    specs = parse_level_specs(args)
    with open(args.narrative, encoding='utf-8') as f:
        nar = json.load(f)
    with open(args.template, encoding='utf-8') as f:
        tpl = f.read()

    levels = []      # [(key, name, analysis)]
    data_chunks = []
    mounts = []
    for key, name, csv_path, an_path in specs:
        d = LEVEL_DEFS[key]
        with open(an_path, encoding='utf-8') as f:
            an = json.load(f)
        levels.append((key, name, an))
        data_chunks.append(build_data_js(
            csv_path, an, prefix=d['prefix'], zcolor=d['color'], zlabel=d['zlabel'],
            max_bi_points=d['max_bi'], bi_labels=d['bi_labels']))
        p = d['prefix']
        mounts.append(
            "mountLevel(['%s','%s'],{dates:%sDATES,ohlc:%sOHLC,vols:%sVOLS,dif:%sDIF,dea:%sDEA,"
            "hist:%sHIST,biline:%sBILINE,bipoints:%sBIPOINTS,bspoints:%sBSPOINTS,"
            "markArea:%sMARKAREA,markLines:%sMARKLINES,color:'%s',areaColor:'%s',"
            "areaBorder:'%s',lineColor:'%s'},%d,'chanlun-%s');" % (
                d['dom'], d['dom_macd'], p, p, p, p, p, p, p, p, p, p, p,
                d['color'], d['area_color'], d['area_border'], d['line_color'],
                d['interval'], key))
        intro_v = nar.get(f'intro_{key}') or nar.get(
            {'day': 'chart_note', 'm30': 'm30_summary'}.get(key, ''), '')
        note_v = nar.get(f'note_{key}') or nar.get(
            {'day': 'chart_note', 'm30': 'm30_divergence'}.get(key, ''), '')
        tpl = tpl.replace('__INTRO_%s__' % key.upper(), intro_v)
        tpl = tpl.replace('__NOTE_%s__' % key.upper(), note_v)
        tpl = tpl.replace('__%sBSP_ROWS__' % p, bsp_rows_html(an))
        tpl = tpl.replace('__%sBI_ROWS__' % p, bi_rows_html(an.get('bis', [])))

    present = {k for k, _, _ in levels}
    # 未提供的级别：移除其区块
    for key in LEVEL_ORDER:
        if key not in present:
            tpl = re.sub(r'<!--LVL_%s_START-->.*?<!--LVL_%s_END-->' % (key.upper(), key.upper()),
                         '', tpl, flags=re.S)

    # 章节编号：01 快照 / 02 联立 / 03 推演 / 04.. 各级别 / 之后 背驰、价位
    secno = {}
    n = 4
    for key in LEVEL_ORDER:
        if key in present:
            secno[key] = f"{n:02d}"
            n += 1
    secno['div'] = f"{n:02d}"
    secno['level'] = f"{n + 1:02d}"
    for key, no in secno.items():
        tpl = tpl.replace('__SECNO_%s__' % key.upper(), no)

    mapping = {
        '__TITLE__': nar.get('title', '缠论走势分析'),
        '__H1__': nar.get('h1', '缠论走势分析'),
        '__META__': nar.get('meta', ''),
        '__VERDICT__': nar.get('verdict', ''),
        '__TLDR_ITEMS__': nar.get('tldr_items', ''),
        '__KPI_CARDS__': nar.get('kpi_cards', ''),
        '__OVERVIEW_ROWS__': overview_rows_html(levels),
        '__LEVEL_MATRIX_ROWS__': matrix_rows_html(levels, nar),
        '__VIEW_SHORT_TAG__': nar.get('short_tag', '—'),
        '__VIEW_SHORT_TEXT__': nar.get('short_text', ''),
        '__VIEW_MID_TAG__': nar.get('mid_tag', '—'),
        '__VIEW_MID_TEXT__': nar.get('mid_text', ''),
        '__VIEW_LONG_TAG__': nar.get('long_tag', '—'),
        '__VIEW_LONG_TEXT__': nar.get('long_text', ''),
        '__RESONANCE__': nar.get('resonance', ''),
        '__SCENARIO_ROWS__': nar.get('scenario_rows', ''),
        '__DIV_TITLE__': nar.get('div_title', '背驰验证'),
        '__DIV_TABLE__': nar.get('div_table', ''),
        '__DIV_TEXT__': nar.get('div_text', ''),
        '__BP_ROWS__': nar.get('bp_rows', ''),
        '__BP_TEXT__': nar.get('bp_text', ''),
        '__LEVEL_ROWS__': nar.get('level_rows', ''),
        '__LEVEL_NOTE__': nar.get('level_note', ''),
        '__RISK_ITEMS__': nar.get('risk_items', ''),
        '__DATA__': '\n'.join(data_chunks) + '\nmountLevels();\n',
        '__MOUNT_CALLS__': '\n'.join(mounts),
    }
    for k, v in mapping.items():
        tpl = tpl.replace(k, str(v))

    leftover = sorted(set(re.findall(r'__[A-Z0-9_]+__', tpl)) - {'__MOUNT_CALLS__'})
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(tpl)

    scripts = re.findall(r'<script(?![^>]*src=)[^>]*>(.*?)</script>', tpl, re.S)
    js_text = '\n'.join(scripts)
    ok, msg = js_check(js_text)
    print(f"[JS自检] {msg}")
    print(f"[报告生成] {args.out}  ({len(tpl.encode('utf-8'))} bytes, 级别: "
          f"{', '.join(k for k, _, _ in levels)})")
    if leftover:
        print(f"[警告] 未替换占位符: {leftover}")
    if ok is False:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
