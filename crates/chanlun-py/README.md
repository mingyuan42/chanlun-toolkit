# chanlun-rs

[chanlun-core](../chanlun-core) 的 Python 接口（PyO3 原生扩展，模块名 `chanlun_rs`）。算法、输出 schema 与仓库 README 一致（v3.2.0：新增 `segs/trend/rsi/signal_stats` 与 `bsp.checks|stop_price|status|invalidated_dt|mfe_pct|bars_after`）。

## 安装

```bash
# 从仓库源码构建安装（需要 Rust 工具链）
pip install ./crates/chanlun-py

# 或安装 Release 附件里的预编译 wheel（对应平台 / Python 版本）
pip install chanlun_rs-3.2.0-*.whl
```

## 使用

```python
import json
import chanlun_rs

print(chanlun_rs.version())                         # "v3.2.0"
r = json.loads(chanlun_rs.analyze_csv_json("examples/cxkj_daily.csv", "长鑫科技(688825) 日线"))
print(r["merged_bars"], r["fx_count"], len(r["bis"]), len(r["zss"]), len(r["bsp"]))
# v3.2.0 新增字段（schema 见根 README）
print(len(r["segs"]), r["segs"][0]["basis"], r["trend"]["kind"], r["rsi"])        # 1 'tail' 'downtrend' 55.26
print(r["bsp"][0]["status"], r["bsp"][0]["stop_price"], r["bsp"][0]["checks"])   # 'valid' 54.91 {...}
print(r["signal_stats"]["total"], r["signal_stats"]["horizons"][0]["win_rate"])   # 2 100.0

# 已持有 K 线数组时
klines = json.loads(chanlun_rs.parse_csv_json(open("examples/cxkj_daily.csv", encoding="utf-8-sig").read()))
r2 = json.loads(chanlun_rs.analyze_klines_json(json.dumps(klines), "日线"))

# 人类可读摘要
print(chanlun_rs.summary("examples/cxkj_daily.csv", "长鑫科技(688825) 日线"))
```

| 函数 | 返回 | 说明 |
|---|---|---|
| `version()` | `str` | 引擎版本 |
| `analyze_csv_json(path, label="标的")` | JSON `str` | 读 CSV 文件分析 |
| `analyze_csv_text_json(csv_text, label="标的")` | JSON `str` | 读 CSV 文本分析 |
| `analyze_klines_json(klines_json, label="标的")` | JSON `str` | 直接喂 K 线数组 |
| `parse_csv_json(csv_text)` | JSON `str` | CSV → K 线数组 |
| `summary(path, label="标的")` | `str` | 文本摘要 |

研报场景请直接用 Skill 封装：`skill/a-share-chan-report/scripts/chan_engine.py`（内部调用本模块，输出 dict 与 CLI 摘要）。
