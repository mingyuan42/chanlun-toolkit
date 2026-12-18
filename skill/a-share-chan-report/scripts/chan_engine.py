#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""缠论结构分析引擎 v2（自包含，不依赖 czsc）。

v1：包含处理 → 分型 → 宽松笔 → 三笔重叠中枢（简单合并）→ 单指标背驰。
v2：对照开源实现 chan.py（Vespa314）与 czsc（waditu）升级，与 chanlun-studio
    src/engine/chan.js v2 保持同一算法口径：
  1. K线包含处理：方向由「前两根非包含K线」决定（修复丢失极值的缺陷）；
  2. 严格笔：跨度 ≥4 根原始K线（含端点 5 根）、顶底交替、同向更极端则延伸端点、
     端点须为区间真实极值（原始K线定位）；参数 min_gap=4；
  3. 中枢：三笔重叠成枢（ZG=min(高)、ZD=max(低)），后续笔与 [ZD,ZG] 有重叠则延伸，
     记录 GG/DD、起始笔/结束笔；ZG/ZD 在延伸中保持不变；
  4. 笔力度指标：MACD 同向柱面积 + 柱峰极值 + 幅度 + 跨度；
  5. 背驰：双指标（面积比/柱峰比），divergence_rate=0.9；
  6. 形态学买卖点：一类=创新极值且背驰；二类=一类后回撤不破前极值；
     三类=离开中枢后的首次回抽不回中枢（低点>ZG / 高点<ZD；每个中枢仅判定一次）；
  7. last_div：末段下跌笔与其前一跌笔的背驰对照（供研判文字使用）。

用法：
  python3 chan_engine.py <csv_path> [--label 名称] [--json out.json]

CSV 需含列：date, open, high, low, close, volume（date 可解析为日期/时间，按时间升序）。
输出：人类可读的结构摘要到 stdout；--json 时另存结构化结果供报告脚本使用。
"""
import argparse
import json
import pandas as pd

# 参数口径默认对齐 chan.py / chan.js v2
CHAN_PARAMS = {
    'divergence_rate': 0.9,   # 背驰比例阈值
    'max_bs2_rate': 0.9999,   # 二类买卖点回撤比上限
    'min_bi_len': 4,          # 严格笔：端点原始K线间隔 ≥4（含端点共5根）
}


def load(path):
    try:
        df = pd.read_csv(path, encoding='utf-8-sig')
    except UnicodeDecodeError:
        df = pd.read_csv(path)
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date').reset_index(drop=True)
    return df


def merge_kline(df):
    """1. K线包含处理，返回标准K线 [{h,l,hi_idx,lo_idx,raw_start,raw_end}]。"""
    merged = []
    for idx, (d, hi, lo) in enumerate(zip(df['date'], df['high'], df['low'])):
        cur = {'h': float(hi), 'l': float(lo),
               'hi_idx': idx, 'lo_idx': idx, 'raw_start': idx, 'raw_end': idx}
        if not merged:
            merged.append(cur)
            continue
        prev = merged[-1]
        contain = (cur['h'] >= prev['h'] and cur['l'] <= prev['l']) or \
                  (cur['h'] <= prev['h'] and cur['l'] >= prev['l'])
        if not contain:
            merged.append(cur)
            continue
        # 方向由前两根非包含K线决定（前一根相对前前一根向上则取高高，否则取低低）
        prev2 = merged[-2] if len(merged) >= 2 else None
        if prev2 is None:
            up = cur['h'] > prev['h']
        elif prev['h'] != prev2['h']:
            up = prev['h'] > prev2['h']
        else:
            up = prev['l'] > prev2['l']
        if up:
            if cur['h'] > prev['h']:
                prev['h'] = cur['h']
                prev['hi_idx'] = cur['hi_idx']
            if cur['l'] > prev['l']:
                prev['l'] = cur['l']
                prev['lo_idx'] = cur['lo_idx']
        else:
            if cur['l'] < prev['l']:
                prev['l'] = cur['l']
                prev['lo_idx'] = cur['lo_idx']
            if cur['h'] < prev['h']:
                prev['h'] = cur['h']
                prev['hi_idx'] = cur['hi_idx']
        prev['raw_end'] = cur['raw_end']
    return merged


def find_fenxing(mk):
    """2. 分型识别（在标准K线上）：返回 [{k_idx,type,h,l}]。"""
    fx = []
    for i in range(1, len(mk) - 1):
        a, b, c = mk[i - 1], mk[i], mk[i + 1]
        if b['h'] > a['h'] and b['h'] > c['h'] and b['l'] > a['l'] and b['l'] > c['l']:
            fx.append({'k_idx': i, 'type': 'top', 'h': b['h'], 'l': b['l']})
        elif b['h'] < a['h'] and b['h'] < c['h'] and b['l'] < a['l'] and b['l'] < c['l']:
            fx.append({'k_idx': i, 'type': 'bottom', 'h': b['h'], 'l': b['l']})
    return fx


def build_bi(mk, fx, df, min_gap=None):
    """3. 严格笔（对齐 czsc / chan.py 严格笔口径）。

    ① 顶底交替；② 端点原始K线间隔 ≥min_gap（含端点共 5 根）；
    ③ 同类型分型更极端时延伸当前笔端点（笔延伸）；④ 端点价格以原始K线极值为准。
    """
    min_gap = CHAN_PARAMS['min_bi_len'] if min_gap is None else min_gap
    dates = [d.strftime('%Y-%m-%d %H:%M') for d in df['date']]
    fractals = []
    for f in fx:
        k = mk[f['k_idx']]
        raw_index = k['hi_idx'] if f['type'] == 'top' else k['lo_idx']
        price = round(f['h'] if f['type'] == 'top' else f['l'], 2)
        fractals.append({'k_idx': f['k_idx'], 'type': f['type'], 'price': price,
                         'raw_index': raw_index, 'dt': dates[raw_index]})
    seq = []
    for f in fractals:
        if not seq:
            seq.append(f)
            continue
        last = seq[-1]
        if f['type'] == last['type']:
            if (f['type'] == 'top' and f['price'] > last['price']) or \
               (f['type'] == 'bottom' and f['price'] < last['price']):
                seq[-1] = f
            continue
        sep = abs(f['raw_index'] - last['raw_index'])
        price_ok = f['price'] > last['price'] if f['type'] == 'top' else f['price'] < last['price']
        if sep >= min_gap and price_ok:
            seq.append(f)

    bis = []
    for i in range(len(seq) - 1):
        a, b = seq[i], seq[i + 1]
        bis.append({
            'idx': i,
            'start': {'dt': a['dt'], 'price': a['price'], 'type': a['type'],
                      'raw_index': a['raw_index'], 'k_idx': a['k_idx']},
            'end': {'dt': b['dt'], 'price': b['price'], 'type': b['type'],
                    'raw_index': b['raw_index'], 'k_idx': b['k_idx']},
            'dir': 'up' if a['type'] == 'bottom' else 'down',
            'high': max(a['price'], b['price']),
            'low': min(a['price'], b['price']),
            'chg_pct': round((b['price'] / a['price'] - 1) * 100, 2),
            'signals': [],
        })
    return bis


def find_zhongshu(bis):
    """4. 中枢：三笔重叠成枢 + 与 [ZD,ZG] 有重叠的后续笔延伸；含 GG/DD/进入离开笔。"""
    zss = []
    i = 0
    while i + 2 < len(bis):
        b1, b2, b3 = bis[i], bis[i + 1], bis[i + 2]
        zg = round(min(b1['high'], b2['high'], b3['high']), 2)
        zd = round(max(b1['low'], b2['low'], b3['low']), 2)
        if zg > zd:
            zs = {
                'zg': zg, 'zd': zd,
                'gg': round(max(b1['high'], b2['high'], b3['high']), 2),
                'dd': round(min(b1['low'], b2['low'], b3['low']), 2),
                'mid': round((zg + zd) / 2, 2),
                'start_k': i, 'end_k': i + 2,
                'start_dt': b1['start']['dt'], 'end_dt': b3['end']['dt'],
                # 中枢方向：以构成中枢的第一笔方向描述（下跌笔起=回调中枢 / 上涨笔起=反弹中枢）
                'dir': 'up' if b1['dir'] == 'down' else 'down',
            }
            j = i + 3
            while j < len(bis) and bis[j]['high'] >= zd and bis[j]['low'] <= zg:
                zs['gg'] = round(max(zs['gg'], bis[j]['high']), 2)
                zs['dd'] = round(min(zs['dd'], bis[j]['low']), 2)
                zs['end_k'] = j
                zs['end_dt'] = bis[j]['end']['dt']
                j += 1
            zss.append(zs)
            i = j
        else:
            i += 1
    return zss


def macd(df, fast=12, slow=26, sig=9):
    emaf = df['close'].ewm(span=fast, adjust=False).mean()
    emas = df['close'].ewm(span=slow, adjust=False).mean()
    dif = emaf - emas
    dea = dif.ewm(span=sig, adjust=False).mean()
    return dif, dea, (dif - dea) * 2


def attach_bi_metrics(bis, hist_list):
    """5. 笔力度指标：MACD 同向柱面积 + 柱峰 + 幅度 + 跨度（按原始K线索引闭区间统计）。"""
    for b in bis:
        si = min(b['start']['raw_index'], b['end']['raw_index'])
        ei = max(b['start']['raw_index'], b['end']['raw_index'])
        red_area = green_area = 0.0
        red_peak = green_peak = 0.0
        for h in hist_list[si:ei + 1]:
            if h >= 0:
                red_area += h
                red_peak = max(red_peak, h)
            else:
                green_area += -h
                green_peak = max(green_peak, -h)
        amp = abs(b['end']['price'] - b['start']['price']) / b['start']['price'] * 100
        b['metrics'] = {
            'amp': round(amp, 2),
            'bars': ei - si + 1,
            # 上升笔看红柱，下跌笔看绿柱
            'area': round(red_area if b['dir'] == 'up' else green_area, 2),
            'peak': round(red_peak if b['dir'] == 'up' else green_peak, 3),
            'area_all': {'red': round(red_area, 2), 'green': round(green_area, 2)},
        }


def detect_bsp(bis, zss, params=None):
    """6. 形态学买卖点（chan.py 参数口径）。

    一类：创新低/新高，且背离（柱峰比 ≤0.9 且面积比 ≤1.0，或面积比 ≤0.9 且柱峰比 ≤1.0）；
    二类：一类买卖点之后的次级别回撤不破一类极值（回撤比 ≤ max_bs2_rate）；
    三类：离开中枢后的首次回抽不回中枢（低点 > ZG / 高点 < ZD）。每个中枢仅判定一次：
          离开笔 = 中枢最后一笔 end_k，回抽笔 = end_k+1；离开笔终点越过 ZG/ZD 且
          回抽笔不回到中枢区间才成立，避免同一中枢对后续每次回抽重复触发。
    """
    p = dict(CHAN_PARAMS)
    if params:
        p.update(params)
    bsp = []
    last_bi_idx = len(bis) - 1

    def push(bi_idx, dr, typ, label, detail):
        node = bis[bi_idx]['end']
        bsp.append({'bi_idx': bi_idx, 'dir': dr, 'type': typ, 'label': label,
                    'dt': node['dt'], 'price': node['price'], 'raw_index': node['raw_index'],
                    'detail': detail})

    # 三类买卖点候选：每个中枢唯一触发点 i = end_k + 1
    tri_buy, tri_sell = {}, {}
    for z in zss:
        e = z['end_k']
        if e < 0 or e + 1 >= len(bis):
            continue
        out_bi, back_bi = bis[e], bis[e + 1]
        if out_bi['dir'] == 'down' and out_bi['low'] < z['zd'] and \
           back_bi['dir'] == 'up' and back_bi['high'] < z['zd']:
            tri_sell.setdefault(e + 1, z)
        if out_bi['dir'] == 'up' and out_bi['high'] > z['zg'] and \
           back_bi['dir'] == 'down' and back_bi['low'] > z['zg']:
            tri_buy.setdefault(e + 1, z)

    for i, b in enumerate(bis):
        prev_same = bis[i - 2] if i >= 2 else None
        if b['dir'] == 'down':
            # —— 一类买点：创新低 + 底背驰
            if prev_same and prev_same['dir'] == 'down' and b['low'] < prev_same['low'] - 1e-9:
                area_ratio = b['metrics']['area'] / (prev_same['metrics']['area'] or 1e-9)
                peak_ratio = b['metrics']['peak'] / (prev_same['metrics']['peak'] or 1e-9)
                divergent = (peak_ratio <= p['divergence_rate'] and area_ratio <= 1.0) or \
                            (area_ratio <= p['divergence_rate'] and peak_ratio <= 1.0)
                if divergent:
                    push(i, 'buy', '1', '一买',
                         f"创新低 {b['low']} < {prev_same['low']}；柱峰比 {peak_ratio:.2f}、面积比 {area_ratio:.2f}")
                    b['signals'].append('1B')
            # —— 二类买点：一买后回踩不破一买低点
            if prev_same and prev_same['dir'] == 'down' and '1B' in prev_same['signals'] and b['low'] > prev_same['low']:
                break_bi = bis[i - 1]
                retrace = b['metrics']['amp'] / (break_bi['metrics']['amp'] or 1e-9)
                if retrace <= p['max_bs2_rate']:
                    push(i, 'buy', '2', '二买',
                         f"一买后回踩 {b['low']} 不破前低 {prev_same['low']}；回撤比 {retrace:.2f}")
                    b['signals'].append('2B')
            # —— 三类买点：向上离开中枢后的首次回抽不回中枢（低点 > ZG）
            z_buy = tri_buy.get(i)
            if z_buy:
                push(i, 'buy', '3', '三买',
                     f"离开中枢 ZG {z_buy['zg']} 后回抽 {b['low']} 不回中枢")
                b['signals'].append('3B')
        else:
            # —— 一类卖点：创新高 + 顶背驰
            if prev_same and prev_same['dir'] == 'up' and b['high'] > prev_same['high'] + 1e-9:
                area_ratio = b['metrics']['area'] / (prev_same['metrics']['area'] or 1e-9)
                peak_ratio = b['metrics']['peak'] / (prev_same['metrics']['peak'] or 1e-9)
                divergent = (peak_ratio <= p['divergence_rate'] and area_ratio <= 1.0) or \
                            (area_ratio <= p['divergence_rate'] and peak_ratio <= 1.0)
                if divergent:
                    push(i, 'sell', '1', '一卖',
                         f"创新高 {b['high']} > {prev_same['high']}；柱峰比 {peak_ratio:.2f}、面积比 {area_ratio:.2f}")
                    b['signals'].append('1S')
            # —— 二类卖点：一卖后反抽不过一卖高点
            if prev_same and prev_same['dir'] == 'up' and '1S' in prev_same['signals'] and b['high'] < prev_same['high']:
                break_bi = bis[i - 1]
                retrace = b['metrics']['amp'] / (break_bi['metrics']['amp'] or 1e-9)
                if retrace <= p['max_bs2_rate']:
                    push(i, 'sell', '2', '二卖',
                         f"一卖后反抽 {b['high']} 不过前高 {prev_same['high']}；回撤比 {retrace:.2f}")
                    b['signals'].append('2S')
            # —— 三类卖点：向下离开中枢后的首次回抽不回中枢（高点 < ZD）
            z_sell = tri_sell.get(i)
            if z_sell:
                push(i, 'sell', '3', '三卖',
                     f"离开中枢 ZD {z_sell['zd']} 后反抽 {b['high']} 不回中枢")
                b['signals'].append('3S')
    for pt in bsp:
        pt['confirmed'] = pt['bi_idx'] < last_bi_idx
    return bsp


def find_last_divergence(bis):
    """7. 最近一次下跌笔背驰对照（寻找创新低的下跌笔与其前一跌笔）。"""
    down = [b for b in bis if b['dir'] == 'down']
    if len(down) < 2:
        return None
    cur_idx = len(down) - 1
    for i in range(len(down) - 1, 0, -1):
        if all(down[i]['low'] <= d['low'] for d in down[:i]):
            cur_idx = i
            break
    cur, prev = down[cur_idx], down[max(0, cur_idx - 1)]
    area_ratio = cur['metrics']['area'] / (prev['metrics']['area'] or 1e-9)
    peak_ratio = cur['metrics']['peak'] / (prev['metrics']['peak'] or 1e-9)
    divergence = (cur['low'] <= prev['low'] and peak_ratio <= 0.9 and area_ratio <= 1.0) or \
                 (area_ratio <= 0.9 and peak_ratio <= 1.0)
    return {
        'prev_dt': prev['end']['dt'], 'cur_dt': cur['end']['dt'],
        'prev_low': prev['low'], 'cur_low': cur['low'],
        'prev_area': prev['metrics']['area'], 'cur_area': cur['metrics']['area'],
        'prev_peak': prev['metrics']['peak'], 'cur_peak': cur['metrics']['peak'],
        'area_ratio': round(area_ratio, 2), 'peak_ratio': round(peak_ratio, 2),
        'divergence': bool(divergence),
    }


def build_div(bis, hist_list):
    """末笔与前一同向笔的背驰对照（旧接口字段保留：cur/prev.green/red/min/max）。"""
    if len(bis) < 3:
        return None
    last = bis[-1]
    prev = None
    for b in reversed(bis[:-1]):
        if b['dir'] == last['dir']:
            prev = b
            break
    if not prev:
        return None

    def seg(b):
        si = min(b['start']['raw_index'], b['end']['raw_index'])
        ei = max(b['start']['raw_index'], b['end']['raw_index'])
        hs = hist_list[si:ei + 1]
        return {'start': b['start']['dt'], 'end': b['end']['dt'],
                'start_px': b['start']['price'], 'end_px': b['end']['price'],
                'green': round(sum(abs(x) for x in hs if x < 0), 2),
                'red': round(sum(x for x in hs if x > 0), 2),
                'min': round(min([0.0] + hs), 3), 'max': round(max([0.0] + hs), 3),
                'bars': len(hs)}

    cur, prv = seg(last), seg(prev)
    area_ratio = last['metrics']['area'] / (prev['metrics']['area'] or 1e-9)
    peak_ratio = last['metrics']['peak'] / (prev['metrics']['peak'] or 1e-9)
    divergent = (peak_ratio <= 0.9 and area_ratio <= 1.0) or (area_ratio <= 0.9 and peak_ratio <= 1.0)
    new_extreme = (last['low'] < prev['low'] - 1e-9) if last['dir'] == 'down' else (last['high'] > prev['high'] + 1e-9)
    return {'dir': last['dir'], 'cur': cur, 'prev': prv,
            'area_ratio': round(area_ratio, 2), 'peak_ratio': round(peak_ratio, 2),
            'new_extreme': bool(new_extreme), 'divergent': bool(divergent)}


def analyze(path, label='标的'):
    df = load(path)
    mk = merge_kline(df)
    fx = find_fenxing(mk)
    bis = build_bi(mk, fx, df)
    dif, dea, hist = macd(df)
    hist_list = [float(x) for x in hist.tolist()]
    attach_bi_metrics(bis, hist_list)
    zss = find_zhongshu(bis)
    bsp = detect_bsp(bis, zss)
    last_div = find_last_divergence(bis)
    div = build_div(bis, hist_list)

    result = {
        'engine_version': 'v2.1',
        'params': dict(CHAN_PARAMS),
        'label': label,
        'bars': len(df),
        'start': str(df['date'].iloc[0].date()),
        'end': str(df['date'].iloc[-1].date()),
        'last_close': round(float(df['close'].iloc[-1]), 2),
        'max_high': round(float(df['high'].max()), 2),
        'min_low': round(float(df['low'].min()), 2),
        'merged_bars': len(mk),
        'fx_count': len(fx),
        'bis': bis,
        'zss': zss,
        'bsp': bsp,
        'last_div': last_div,
        'macd': {'dif': round(float(dif.iloc[-1]), 3), 'dea': round(float(dea.iloc[-1]), 3),
                 'hist': round(float(hist.iloc[-1]), 3),
                 'hist5': [round(float(x), 3) for x in hist.tail(5).tolist()]},
        'div': div,
    }
    return result, df, dif, dea, hist


def print_summary(r):
    print(f"\n{'='*60}\n{r['label']}  共{r['bars']}根K线  {r['start']} ~ {r['end']}  [引擎 {r.get('engine_version', 'v1')}]")
    print(f"最新收盘: {r['last_close']}  区间最高: {r['max_high']}  区间最低: {r['min_low']}")
    print(f"[合并K线] {r['merged_bars']}根  [分型] {r['fx_count']}个  [严格笔] {len(r['bis'])}笔  [中枢] {len(r['zss'])}个")
    print(f"\n--- 笔序列（最近12笔）---")
    for b in r['bis'][-12:]:
        m = b.get('metrics', {})
        sig = '/'.join(b.get('signals', [])) or '-'
        print(f"  {b['start']['dt']} {b['start']['type']:6s} {b['start']['price']:6.2f}"
              f"  →  {b['end']['dt']} {b['end']['type']:6s} {b['end']['price']:6.2f}"
              f"  [{b['dir']}] {b['chg_pct']:+.1f}%  面积={m.get('area', '-')} 柱峰={m.get('peak', '-')} 信号={sig}")
    print(f"\n--- 中枢（最近4个）---")
    for z in r['zss'][-4:]:
        print(f"  {z['start_dt']} ~ {z['end_dt']}  ZG={z['zg']}  ZD={z['zd']}  中轴={z['mid']}"
              f"  GG={z.get('gg', '-')}  DD={z.get('dd', '-')}")
    print(f"\n--- 买卖点（形态学，BSP）---")
    if r.get('bsp'):
        for p in r['bsp']:
            print(f"  {p['dt']} {p['label']}({p['dir']}) @ {p['price']}  [{'已确认' if p['confirmed'] else '待确认'}]  {p['detail']}")
    else:
        print("  无")
    print(f"\n--- MACD ---  DIF={r['macd']['dif']}  DEA={r['macd']['dea']}  柱={r['macd']['hist']}")
    print(f"  最近5根柱: {r['macd']['hist5']}")
    if r.get('last_div'):
        d = r['last_div']
        print(f"\n--- 最近下跌笔背驰对照 ---")
        print(f"  前跌笔 {d['prev_dt']} 低点={d['prev_low']} 面积={d['prev_area']} 柱峰={d['prev_peak']}")
        print(f"  末跌笔 {d['cur_dt']} 低点={d['cur_low']} 面积={d['cur_area']} 柱峰={d['cur_peak']}")
        print(f"  → 柱峰比 {d['peak_ratio']}  面积比 {d['area_ratio']}  "
              f"{'【底背驰成立】' if d['divergence'] else '底背驰不成立'}")
    if r.get('div'):
        d = r['div']
        print(f"\n--- 末笔背驰观察 [{d['dir']}] ---")
        print(f"  末段 {d['cur']['start']}→{d['cur']['end']}: "
              f"绿柱={d['cur']['green']} 红柱={d['cur']['red']} 峰值柱={d['cur']['min']}/{d['cur']['max']}")
        print(f"  前同向段 {d['prev']['start']}→{d['prev']['end']}: "
              f"绿柱={d['prev']['green']} 红柱={d['prev']['red']} 峰值柱={d['prev']['min']}/{d['prev']['max']}")
        print(f"  → 柱峰比 {d['peak_ratio']}  面积比 {d['area_ratio']}  创新极值={'是' if d['new_extreme'] else '否'}"
              f"  双指标背驰={'成立' if d['divergent'] else '不成立'}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('csv')
    ap.add_argument('--label', default='标的')
    ap.add_argument('--json', dest='json_path', default=None)
    args = ap.parse_args()
    r, _, _, _, _ = analyze(args.csv, args.label)
    print_summary(r)
    if args.json_path:
        with open(args.json_path, 'w', encoding='utf-8') as f:
            json.dump(r, f, ensure_ascii=False, indent=2, default=str)
        print(f"\n结构化结果已保存: {args.json_path}")
