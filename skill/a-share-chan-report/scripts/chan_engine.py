#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""缠论结构分析引擎 v3 —— Rust 核心（chanlun-core）的 Python 接口封装。

算法全部在 Rust 中实现（仓库 crates/chanlun-core），本文件通过 PyO3 原生扩展 `chanlun_rs`
调用，只保留 Skill 既有接口：

    analyze(path, label='标的') -> dict     结构化结果（字段与 examples/*.expected.json 一致）
    summarize(path, label)     -> str      人类可读摘要
    CLI: python3 chan_engine.py <csv> [--label 名称] [--json out.json]

口径（v3.2.0）：
  1. K线包含处理：方向由「前两根非包含K线」决定，端点取原始K线真实极值；
  2. 严格笔：端点原始K线间隔 ≥4（含端点共 5 根）、顶底交替、同向更极端则延伸端点；
  3. 中枢：三笔重叠成枢（ZG=min(高)、ZD=max(低)），后续笔与 [ZD,ZG] 有重叠则延伸，记录 GG/DD；
  4. 笔力度：MACD 同向柱面积 + 柱峰极值 + 幅度 + 跨度；
  5. 背驰：双指标（面积比 / 柱峰比，阈值 0.9）；
  6. 形态学买卖点：一类=创新极值+背驰；二类=一类后回撤不破前极值；
     三类=离开中枢后的首次回抽不回中枢（低点>ZG / 高点<ZD；每个中枢仅判定一次）；
  7. 线段（v3.2.0）：特征序列分型法（参考 chan.py SegListChan/EigenFX，exclude_included=True）：
     与线段反向的笔为特征元素，仅「当前元素包含新笔」才合并；up 找顶分型 / down 找底分型，
     不成立丢首元素重放；终点取分型极值笔的前一笔；basis=fx / fx_gap / tail；
     成段 >=3 笔（奇数），方向交替；
  8. 走势定位（v3.2.0）：相邻中枢 ZD>前 ZG 记 up、ZG<前 ZD 记 down、否则 overlap；
     kind=up->uptrend / down->downtrend / 否则 consolidation；另给 last_zs_pos / last_zs_pct；
  9. 笔力度补充（v3.2.0）：metrics.rsi（区间 RSI14 极值）、vol / vol_avg（原始 K 线量合计/均值）；
 10. 买卖点确认（v3.2.0）：checks{macd,rsi,vol,score} 相对前一同向笔；
 11. 买卖点失效位与状态（v3.2.0）：stop_price（一/二类=信号价，三类买=ZG、三类卖=ZD），
     raw_index+1 起买 low<stop / 卖 high>stop 即 invalidated 并记 invalidated_dt；
     mfe_pct = 至失效或末尾的最大有利变动(%)，bars_after = 信号后根数；
 12. 信号历史统计（v3.2.0）：signal_stats（total/buy/sell/invalidated/valid +
     持有 3/5/10/20 根的 samples/wins/win_rate/avg|max|min_return，不计成本）。

依赖：`chanlun_rs` 原生扩展。安装方式（二选一）：
  pip install ./crates/chanlun-py          # 从仓库源码构建（需 Rust 工具链）
  pip install chanlun_rs-3.2.0-*.whl       # Release 附件中的预编译 wheel
"""
import argparse
import json

try:
    import chanlun_rs
except ImportError as exc:  # pragma: no cover - 仅在扩展未安装时触发
    raise SystemExit(
        "未找到 Rust 引擎扩展 chanlun_rs（缠论引擎 v3 的 Python 接口）。\n"
        "请先安装：\n"
        "  pip install ./crates/chanlun-py      # 在 chanlun-toolkit 仓库根目录执行（需 Rust 工具链）\n"
        "  pip install chanlun_rs-*-*.whl        # 或使用 Release 附件里的预编译 wheel\n"
        f"原始错误: {exc}"
    )

ENGINE_VERSION = chanlun_rs.version()

# 参数口径（与 Rust 核心默认值一致；如需自定义请直接调用 chanlun_rs 或 Rust API）
CHAN_PARAMS = {
    'divergence_rate': 0.9,   # 背驰比例阈值
    'max_bs2_rate': 0.9999,   # 二类买卖点回撤比上限
    'min_bi_len': 4,          # 严格笔：端点原始K线间隔 ≥4（含端点共5根）
}


def analyze(path, label='标的'):
    """分析 CSV 文件（列：date,open,high,low,close,volume），返回结构化 dict。"""
    return json.loads(chanlun_rs.analyze_csv_json(str(path), str(label)))


def analyze_klines(klines, label='标的'):
    """直接分析 K 线数组：[{date, open, high, low, close, volume}, ...]"""
    return json.loads(chanlun_rs.analyze_klines_json(json.dumps(klines, ensure_ascii=False), str(label)))


def summarize(path, label='标的'):
    """人类可读的结构摘要（与 Rust CLI 输出一致）。"""
    return chanlun_rs.summary(str(path), str(label))


def main():
    ap = argparse.ArgumentParser(description='缠论结构分析引擎 v3（Rust 核心 Python 接口）')
    ap.add_argument('csv')
    ap.add_argument('--label', default='标的')
    ap.add_argument('--json', dest='json_path', default=None)
    args = ap.parse_args()
    try:
        summary_text = summarize(args.csv, args.label)
        r = analyze(args.csv, args.label)
    except ValueError as e:
        raise SystemExit(f'错误: {e}')
    print(summary_text)
    if args.json_path:
        with open(args.json_path, 'w', encoding='utf-8') as f:
            json.dump(r, f, ensure_ascii=False, indent=2)
        print(f'\n结构化结果已保存: {args.json_path}')


if __name__ == '__main__':
    main()
