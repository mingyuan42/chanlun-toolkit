#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Python 接口回归测试：chanlun_rs（PyO3 扩展）+ Skill 包装器 chan_engine.py。

运行：python3 tests/test_python_api.py
前置：pip install ./crates/chanlun-py（或安装 Release 里的 wheel）
"""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from compare_expected import assert_match  # noqa: E402

SKILL_SCRIPT = os.path.join(ROOT, 'skill', 'a-share-chan-report', 'scripts', 'chan_engine.py')


def load_skill_module():
    spec = importlib.util.spec_from_file_location('chan_engine', SKILL_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    import chanlun_rs  # 原生扩展：未安装时此处直接报 ImportError

    print(f'chanlun_rs {chanlun_rs.version()} -> {chanlun_rs.__file__}')
    ce = load_skill_module()
    assert ce.ENGINE_VERSION == chanlun_rs.version()

    cases = [
        ('examples/cxkj_daily.csv', '长鑫科技(688825) 日线', 'examples/cxkj_daily.expected.json'),
        ('examples/cxkj_30min.csv', '长鑫科技(688825) 30分钟', 'examples/cxkj_30min.expected.json'),
    ]
    for csv_rel, label, gold_rel in cases:
        csv_path = os.path.join(ROOT, csv_rel)
        with open(os.path.join(ROOT, gold_rel), encoding='utf-8') as f:
            golden = json.load(f)

        # 1) Skill 封装 analyze(path, label) -> dict
        r = ce.analyze(csv_path, label)
        assert_match(r, golden, what=f'chan_engine.analyze({csv_rel})')
        assert r['engine_version'] == 'v4.1.0'

        # 2) 原生扩展直接调用（JSON 字符串接口）
        r2 = json.loads(chanlun_rs.analyze_csv_json(csv_path, label))
        assert r2 == r, '原生扩展与 Skill 封装输出不一致'

        # 3) 直接喂 K 线数组
        klines = ce.analyze_klines  # 确认导出
        raw = chanlun_rs.parse_csv_json(open(csv_path, encoding='utf-8-sig').read())
        r3 = ce.analyze_klines(json.loads(raw), label)
        assert_match(r3, golden, what=f'chan_engine.analyze_klines({csv_rel})')

        # 4) 摘要为纯文本且含关键行
        txt = ce.summarize(csv_path, label)
        assert '引擎 v4.1.0' in txt and '买卖点' in txt and '线段' in txt and '失效位' in txt

        # 5) v2.1 唯一性约束
        tri = [p for p in r['bsp'] if p['type'] == '3']
        assert len(tri) <= len(r['zss']), '三类买卖点数量超过中枢数'
        keys = {f"{p['label']}@{p['price']}@{p['dt']}" for p in r['bsp']}
        assert len(keys) == len(r['bsp']), 'BSP 存在重复记录'

        # 6) v4.0.0 原文口径字段：线段（第67课两种情况）/ 走势类型（第17/18/20课）/ 失效位与状态
        assert len(r['segs']) >= 1 and all(g['bis'] >= 3 and g['bis'] % 2 == 1 for g in r['segs']), '线段笔数约束不满足'
        for g in r['segs']:
            assert g['basis'] in ('fx', 'fx_gap', 'tail')
            if g['basis'] == 'fx':
                assert g['confirmed'] is True
            if g['basis'] == 'tail':
                assert g['confirmed'] is False
        assert r['trend']['kind'] in ('uptrend', 'downtrend', 'consolidation')
        assert len(r['trend']['legs']) == max(0, len(r['zss']) - 1)
        if r['trend']['kind'] == 'uptrend':
            assert len(r['zss']) >= 2 and all(l['kind'] == 'up' for l in r['trend']['legs'])
        if r['trend']['kind'] == 'downtrend':
            assert len(r['zss']) >= 2 and all(l['kind'] == 'down' for l in r['trend']['legs'])
        for p in r['bsp']:
            assert p['stop_price'] > 0 and p['status'] in ('valid', 'invalidated')
            assert (p['status'] == 'invalidated') == (p['invalidated_dt'] is not None)
        # v4 移除无原文依据的字段
        for k in ('rsi', 'signal_stats'):
            assert k not in r
        assert 'rsi' not in r['bis'][0]['metrics'] and 'checks' not in r['bsp'][0]
        print(f'  PASS {label}: bis={len(r["bis"])} segs={len(r["segs"])} zss={len(r["zss"])} bsp={len(r["bsp"])} trend={r["trend"]["kind"]}')

    # 6) 错误输入给出明确异常
    try:
        ce.analyze(os.path.join(ROOT, 'examples', '__not_exists__.csv'), 'x')
        raise AssertionError('不存在的文件应报错')
    except ValueError:
        pass

    print('Python 接口测试全部通过')


if __name__ == '__main__':
    main()
