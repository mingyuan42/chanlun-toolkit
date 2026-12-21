# chanlun-toolkit · 缠论结构分析工具包

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](./LICENSE)
[![Engine](https://img.shields.io/badge/engine-v4.2.0-e43716.svg)](#八版本演进)
[![Rust](https://img.shields.io/badge/core-Rust-000000.svg?logo=rust)](./crates/chanlun-core)
[![Python](https://img.shields.io/badge/bindings-Python%20%7C%20PyO3-3776ab.svg?logo=python)](./crates/chanlun-py)
[![TypeScript](https://img.shields.io/badge/bindings-TypeScript%20%7C%20napi--rs-3178c6.svg?logo=typescript)](./packages/chanlun-node)
[![WASM](https://img.shields.io/badge/target-WebAssembly-654ff0.svg?logo=webassembly)](./crates/chanlun-wasm)

把「一只 A 股标的 → 一份带交互图表的缠论研报」的流程工程化：**一个 Rust 引擎核心 `chanlun-core`，三套语言接口（Python / TypeScript / WebAssembly），外加一个可被 AI Agent 直接调用的研报 Skill**。

- **口径以缠论原文为唯一依据**：所有规则取自缠中说禅《教你炒股票》108 课原文，或由原文定义直接推出，逐条溯源见 [`docs/chan_original_basis.md`](./docs/chan_original_basis.md)。原文未使用的指标（RSI、成交量指标、信号收益统计等）不进入引擎；**零第三方缠论依赖**。算法只写一遍（Rust），Python、TypeScript、浏览器三端共享同一份实现与同一份输出 schema。
- Python 接口：**PyO3** 扩展模块 `chanlun_rs`（maturin 构建 wheel / pip 安装）；TypeScript 接口：**napi-rs** 原生插件 `@chanlun/engine`（6 平台预编译子包 + `index.d.ts` 全量类型）；WebAssembly 接口：**wasm-bindgen** 产物 `chanlun_wasm`（`--target web`，在线站点即用此接口实时计算）。
- **v4.0.0 口径回归原文**：**移除** v3.2.0 中无原文依据的 RSI / 成交量 / 多指标确认 `checks` / `mfe_pct` / `bars_after` / 信号收益统计 `signal_stats`；**按原文重做** 线段（第 65/67/71/78 课：特征序列 + 包含处理 + 第一种/第二种情况）、走势类型（第 17/18/20 课：仅 1 中枢为盘整、≥2 个依次同向且互不重叠中枢为趋势、否则盘整）、买卖点失效位与状态（由原文定义推出：`stop_price` / `status` / `invalidated_dt`）。
- 引擎负责**计算与排版**，Agent 负责**研判与行文**：结构可复算、结论可追溯到具体笔/中枢/背驰/失效价位。

> 在线体验（完整站点：108 课原文 + 标的分析（Rust/WASM 实时运行）+ AI 问答）：<https://chanlun-studio.app.workbuddy.host/?sharecode=AVYDE73PPH>
>
> 预编译产物（研报 Skill 包、Python wheel、WASM 包、`@chanlun/engine` 主包 + 6 平台子包 tgz）：[GitHub Releases · v4.2.0](https://github.com/mingyuan42/chanlun-toolkit/releases/tag/v4.2.0)

---

## 一、架构

```
                         ┌──────────────────────────────────────────┐
                         │          chanlun-core（Rust）             │
                         │  包含 → 分型 → 严格笔 → 中枢 → 线段       │
                         │  （第62/65/77课）    （第17/18/20课）      │
                         │  → 走势类型（第17/18/20课）               │
                         │  → 笔力度 / 背驰（第24/37/43课，MACD）    │
                         │  → 买卖点（第17/18/20/21课）+ 失效位/状态  │
                         │  analyze_csv / analyze_klines            │
                         └───┬──────────────┬──────────────┬────────┘
                             ▼              ▼              ▼
              ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────────┐
              │ chanlun-py(PyO3) │ │ chanlun-node     │ │ chanlun-wasm         │
              │ 扩展模块 chanlun_rs│ │ (napi-rs) 原生插件│ │ (wasm-bindgen --web) │
              └────────┬─────────┘ └────────┬─────────┘ └──────────┬───────────┘
                       ▼                    ▼                      ▼
              ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────────┐
              │ skill/           │ │ @chanlun/engine  │ │ Web 站点 / 浏览器     │
              │ a-share-chan-    │ │ 主包 + 6 平台子包  │ │ chanlun-studio       │
              │ report 研报链路   │ │ index.d.ts 类型   │ │ 实时计算 · ECharts    │
              └──────────────────┘ └──────────────────┘ └──────────────────────┘
```

```
chanlun-toolkit/
├── Cargo.toml / Cargo.lock            # Rust workspace（core / py / node / wasm 四个 crate）
├── docs/
│   └── chan_original_basis.md         # ★ 缠论原文口径逐条溯源（课号 → 规则 → 实现）
├── crates/
│   ├── chanlun-core/                  # ★ 引擎核心（库 + CLI `chanlun`）
│   │   ├── src/lib.rs                 #   算法实现、数据结构、serde schema
│   │   ├── src/bin/chanlun.rs         #   CLI：CSV → 摘要 / JSON（含线段/走势/失效位）
│   │   └── tests/golden.rs            #   黄金样本回归（Rust 侧）
│   ├── chanlun-py/                    # PyO3 绑定 → Python 模块 chanlun_rs（pyproject: maturin）
│   ├── chanlun-node/                  # napi-rs 绑定 → 原生插件（cdylib）
│   └── chanlun-wasm/                  # wasm-bindgen 绑定 → chanlun_wasm（浏览器 / Node 22）
├── packages/
│   ├── chanlun-node/                  # npm 主包 @chanlun/engine：index.js（平台感知加载器）+ index.d.ts
│   │   └── npm/<platformArchABI>/     #   6 个平台子包 @chanlun/engine-<abi>：仅含 chanlun-node.<abi>.node
│   └── chanlun-wasm/pkg/              # WASM 产物：chanlun_wasm.js / chanlun_wasm_bg.wasm / .d.ts
├── skill/a-share-chan-report/         # 研报 Skill（Python 接口 + 8 步 SOP + 模板 + 渲染验证）
│   ├── SKILL.md
│   ├── scripts/{market_data.py, chan_engine.py, build_report.py, verify_render.py}
│   ├── templates/report_template.html
│   └── references/{data_sources.md, chan_rules.md, narrative_schema.md}
├── examples/                          # 回归样本（长鑫科技 688825：日线 99 根、30 分钟 256 根）+ 黄金输出
├── scripts/
│   ├── build-bindings.sh              # 一键构建 Python wheel + Node 原生插件
│   ├── build-wasm.sh                  # 构建 WASM 包（--sync-site 同步到站点）
│   └── pack-npm.mjs                   # 组装 6 个平台子包 + 主包 → dist/npm/*.tgz
├── tests/                             # compare_expected.py / test_python_api.py / test_skill_market_data.py / test_node_api.mjs / test_wasm.mjs / ts/ / run_tests.sh（5 阶段）
├── .github/workflows/ci.yml           # core+py+node 回归 / wasm 回归 / tsc 类型检查 / 6 平台 napi 矩阵 + npm 打包发布
├── CHANGELOG.md
└── LICENSE
```

---

## 二、快速开始

```bash
git clone https://github.com/mingyuan42/chanlun-toolkit.git && cd chanlun-toolkit
```

### 1) Rust

```bash
# CLI：人类可读摘要 + 可选 JSON
cargo run --release -p chanlun-core --bin chanlun -- \
  examples/cxkj_daily.csv --label "长鑫科技(688825) 日线" --json /tmp/daily.json
```

```rust
use chanlun_core::{analyze_csv, analyze_klines, Kline, Params};

let r = analyze_csv("examples/cxkj_daily.csv", "长鑫科技(688825) 日线")?;
println!("{} 笔 / {} 中枢 / {} 买卖点", r.bis.len(), r.zss.len(), r.bsp.len());

// 或直接喂 K 线（自定义参数口径）
let klines: Vec<Kline> = chanlun_core::parse_csv(&csv_text)?;
let r2 = analyze_klines(&klines, "日线", Some(Params { divergence_rate: 0.9, max_bs2_rate: 0.9999, min_bi_len: 4 }))?;
```

作为依赖引用：

```toml
[dependencies]
chanlun-core = { git = "https://github.com/mingyuan42/chanlun-toolkit", package = "chanlun-core", tag = "v4.2.0" }
```

### 2) Python（PyO3 扩展 `chanlun_rs`）

```bash
bash scripts/build-bindings.sh --install-py   # 或：pip install ./crates/chanlun-py；或 pip install chanlun_rs-4.2.0-*.whl
```

```python
import json, chanlun_rs

chanlun_rs.version()   # 'v4.2.0'
r = json.loads(chanlun_rs.analyze_csv_json("examples/cxkj_daily.csv", "长鑫科技(688825) 日线"))
r["merged_bars"], r["fx_count"], len(r["bis"]), len(r["zss"]), len(r["bsp"])   # 77 34 10 2 2
```

高层封装（研报链路使用）：`skill/a-share-chan-report/scripts/chan_engine.py`

```python
import sys; sys.path.insert(0, "skill/a-share-chan-report/scripts")
from chan_engine import analyze, analyze_klines, summarize, ENGINE_VERSION
r = analyze("examples/cxkj_daily.csv", "长鑫科技(688825) 日线")   # dict，字段见下
print(summarize("examples/cxkj_daily.csv", "长鑫科技(688825) 日线"))
```

完整函数表见 [`crates/chanlun-py/README.md`](./crates/chanlun-py/README.md)。

### 3) TypeScript / Node（npm 包 `@chanlun/engine`）

```bash
npm install @chanlun/engine        # 发布到 npm 后：主包 + 当前平台子包（optionalDependencies，6 平台预编译）
```

> **发布状态**：v4.2.0 的主包与 6 个平台子包已由 CI 打好 tgz（见 Release 附件），**尚未发布到 npm 公共源**。在仓库 Secrets 配置 `NPM_TOKEN` 后推送 `v*` tag，`pack-npm` job 会先发布 6 个子包、再发布主包；也可用 Release 附件本地安装：
>
> ```bash
> npm install ./chanlun-engine-4.2.0.tgz ./chanlun-engine-<abi>-4.2.0.tgz   # 或分别解压到 node_modules/@chanlun/{engine,engine-<abi>}
> ```

```ts
import { analyze, analyzeCsv, parseCsvFile, version, type Analysis, type Kline } from '@chanlun/engine';

version();                                          // 'v4.2.0'
const klines: Kline[] = parseCsvFile('examples/cxkj_daily.csv');
const a: Analysis = analyze(klines, '长鑫科技(688825) 日线');   // 或 analyzeCsv(path, label)
a.bis[0].metrics.area; a.zss[0].zg; a.segs[0].basis; a.trend.kind; a.bsp[0].stop_price; a.bsp[0].status;
```

本地源码构建（需 Rust 工具链）：

```bash
cd packages/chanlun-node && npm install && npm run build     # → chanlun-node.darwin-arm64.node 等平台产物
node ../../tests/test_node_api.mjs
```

`npm run build` 等价于 `napi build --platform --release --js false --dts .napi-types.d.ts --cargo-cwd ../../crates/chanlun-node`：只产出平台 `.node` 与一份供比对的 `.napi-types.d.ts`（已 gitignore），**不会覆盖手写的 `index.js` / `index.d.ts`**。

| 平台子包 | 目标三元组 | 包内文件 |
|---|---|---|
| `@chanlun/engine-darwin-arm64` | `aarch64-apple-darwin` | `chanlun-node.darwin-arm64.node` |
| `@chanlun/engine-darwin-x64` | `x86_64-apple-darwin` | `chanlun-node.darwin-x64.node` |
| `@chanlun/engine-linux-x64-gnu` | `x86_64-unknown-linux-gnu` | `chanlun-node.linux-x64-gnu.node` |
| `@chanlun/engine-linux-x64-musl` | `x86_64-unknown-linux-musl` | `chanlun-node.linux-x64-musl.node` |
| `@chanlun/engine-linux-arm64-gnu` | `aarch64-unknown-linux-gnu` | `chanlun-node.linux-arm64-gnu.node` |
| `@chanlun/engine-win32-x64-msvc` | `x86_64-pc-windows-msvc` | `chanlun-node.win32-x64-msvc.node` |

加载顺序（`index.js`）：同目录开发产物 `chanlun-node.<abi>.node` / `chanlun.node` → 平台子包 `@chanlun/engine-<abi>` → 明确报错。类型声明在 `index.d.ts`，`strict` 模式下通过 `tsc --noEmit` 校验（`tests/ts/types_check.ts`）；用法见 [`packages/chanlun-node/README.md`](./packages/chanlun-node/README.md)。

### 4) WebAssembly（浏览器 / Node 22）

```bash
bash scripts/build-wasm.sh              # 需 rustup target add wasm32-unknown-unknown + wasm-bindgen-cli 0.2.130
bash scripts/build-wasm.sh --sync-site  # 顺便同步到 ../chanlun-studio/src/engine/wasm/
```

```js
import init, { analyze_klines_json, engine_version } from './packages/chanlun-wasm/pkg/chanlun_wasm.js';
import wasmUrl from './packages/chanlun-wasm/pkg/chanlun_wasm_bg.wasm?url';   // Vite；或 fetch 后传 bytes

await init(wasmUrl);                                     // 浏览器；Node 22 可传 fs.readFileSync(wasmPath)
const raw = JSON.parse(analyze_klines_json(JSON.stringify(klines), '长鑫科技(688825) 日线'));
raw.bis.length, raw.zss.length, raw.bsp.length;          // 10 2 2
raw.macd_series.hist.length;                             // 逐 bar MACD 柱（附加字段，WASM 层提供）
```

WASM 导出：`engine_version()`、`analyze_klines_json(klines_json, label)`。返回值为标准 `Analysis` JSON 全部字段 + `macd_series{dif,dea,hist}`、`dates`、`closes`、`raw_count`（附加字段仅在 WASM 层拼接，核心 schema 与黄金样本不变）。WASM 无文件系统，不提供 CSV 路径入口。

### 5) 回归测试

```bash
bash tests/run_tests.sh                 # 1/5 Rust 单测 → 2/5 CLI → 3/5 Python → 4/5 Node → 5/5 WASM（缺产物自动跳过）
node tests/test_wasm.mjs                # 单独跑 WASM（需先 bash scripts/build-wasm.sh）
```

| 阶段 | 内容 |
|---|---|
| `cargo test -p chanlun-core` | 舍入 / EMA / 日期归一化单测 + 原文规则单测（线段三笔重叠、走势类型、失效位）+ `tests/golden.rs` 两份黄金样本逐字段回归 + 非法输入报错 |
| Rust CLI | 输出 JSON 与 `examples/*.expected.json` 逐字段比对 |
| `tests/test_python_api.py` | `chanlun_rs` 原生接口、`chan_engine.py` 封装、K 线数组入口、摘要、唯一性约束、错误输入 |
| `tests/test_skill_market_data.py` | 统一行情数据层 `market_data.py` 离线单测：标的解析、周期/复权归一、整理与周月合成、多源降级链与 `warnings`、CSV 输出（不发网络请求） |
| `tests/test_node_api.mjs` | 平台感知加载器、`analyzeCsv`、`parseCsvFile → analyze`、乱序输入、空输入报错、版本号 |
| `tests/test_wasm.mjs` | WASM 输出与黄金样本逐字段一致、`macd_series` 与 `macd.hist/hist5` 对齐、乱序与错误输入 |
| `tsc --noEmit`（CI） | `tests/ts/types_check.ts` 严格类型检查（含 `@ts-expect-error` 反向校验，如 `r.rsi` / `signal_stats` 已不存在） |

---

## 三、输出 schema

三种接口返回同一份结构（snake_case，与 `examples/*.expected.json` 完全一致）：

| 字段 | 说明 |
|---|---|
| `engine_version` / `params` / `label` / `bars` / `start` / `end` | 引擎版本、参数口径、标的、K 线数与区间 |
| `last_close` / `max_high` / `min_low` | 区间统计 |
| `merged_bars` / `fx_count` | 合并后标准 K 线数、分型数 |
| `bis[]` | 严格笔：`idx, start/end{dt,price,type,raw_index,k_idx}, dir, high, low, chg_pct, signals[], metrics{amp,bars,area,peak,area_all{red,green}}`（`area`=同向 MACD 柱面积、`peak`=柱峰极值、`area_all`=区间红/绿柱合计） |
| `zss[]` | 中枢：`zg, zd, gg, dd, mid, start_k, end_k, start_dt, end_dt, dir` |
| `segs[]` | **线段（第 65/67/71/78 课）**：`idx, dir, start_bi, end_bi, bis[], start_dt, start_px, end_dt, end_px, high, low, chg_pct, confirmed, basis`；`basis` ∈ `fx`（第 67 课第一种情况：无缺口，已确认）/ `fx_gap`（第二种情况：有缺口，`confirmed=true` 表示反向特征序列已出现分型，`false` 表示数据尚不足、待确认）/ `tail`（尾部尚未出现符合两种情况的终点） |
| `trend` | **走势类型（第 17/18/20 课）**：`kind` ∈ `uptrend`（≥2 中枢依次向上且互不重叠）/ `downtrend`（依次向下且互不重叠）/ `consolidation`（仅 1 中枢=盘整、中枢重叠=扩展、方向不一致）；`zs_count`、`last_zs_pos` ∈ `above/inside/below/none`、`last_zs_pct`（收盘相对最近中枢中轴偏离 %）、`legs[]{from_zs, to_zs, kind: up/down/overlap, gap_pct}` |
| `bsp[]` | 买卖点：`bi_idx, dir, type, label, dt, price, raw_index, detail, confirmed, stop_price, status, invalidated_dt`；`stop_price`（失效位：一类=信号极值、二类=一类极值、三类买=中枢 ZG / 三类卖=中枢 ZD）、`status` ∈ `valid/invalidated`、`invalidated_dt`（首次跌破/升破的 K 线日期） |
| `last_div` | 末段创新极值下跌笔 vs 前一跌笔：`prev_*/cur_*`、`area_ratio`、`peak_ratio`、`divergence` |
| `macd` | `dif, dea, hist, hist5[]` |
| `div` | 末笔 vs 前一同向笔：`cur/prev{start,end,start_px,end_px,green,red,min,max,bars}`、`area_ratio`、`peak_ratio`、`new_extreme`、`divergent` |
| `macd_series` / `dates` / `closes` / `raw_count` | **仅 WASM 接口附加**：逐 bar 的 DIF/DEA/HIST（4 位小数）、规范化日期轴、收盘价序列、输入 K 线数 |

---

## 四、算法口径（v4.0.0 口径 / 引擎 v4.2.0 · 以《教你炒股票》108 课原文为依据）

完整课号引用与原文摘录见 [`docs/chan_original_basis.md`](./docs/chan_original_basis.md)。

| 环节 | 口径 | 原文依据 / 参数 |
|---|---|---|
| K 线包含处理 | 相邻 K 线存在包含关系时合并；**方向由前两根非包含 K 线决定**（上→高高，下→低低），记录 `hi_idx/lo_idx` 使端点取原始 K 线真实极值 | 第 62、65 课 |
| 分型 | 标准 K 线序列上的三根顶/底分型（中间 K 线高、低均最高/均最低） | 第 62 课 |
| 严格笔 | 端点原始 K 线间隔 ≥4（含端点共 5 根）；顶底交替；顶高于底；同向出现更极端分型时延伸端点（忽略较小转折） | 第 62、65、77 课；`min_bi_len=4` |
| 中枢 | 连续三笔重叠成枢：`ZG=min(高)`、`ZD=max(低)`；后续笔与 `[ZD, ZG]` 有重叠则延伸，`ZG/ZD` 不变，另记 `GG/DD` 与起止笔 | 第 17、18、20 课 |
| 线段 | ≥3 笔（奇数）且**前三笔必须有重叠**；取与线段方向**相反**的笔为特征元素，按一般 K 线包含关系（双向包含）做非包含处理得标准特征序列（方向由前两根标准元素判定）；向上段找顶分型、向下段找底分型，终点取极值笔的前一笔。**第一种情况**：分型第一、二元素间无缺口 → `basis=fx`, `confirmed=true`；**第二种情况**：有缺口（`e0.high < e1.low` / `e0.low > e1.high`）→ 须从该极值开始的相反方向特征序列（同样严格包含处理）出现分型才确认 → `basis=fx_gap`, `confirmed=true`；数据尚未给出确认 → `basis=fx_gap`, `confirmed=false` 并停止后续划分（当下性）；原方向先创出新极值则候选不成立、继续寻找；尾部无满足两种情况的分型 → `basis=tail`, `confirmed=false`，终点取方向上最极端的同向笔终点 | 第 65、67、71、78 课 |
| 走势类型 | 仅 1 个中枢 = 盘整；≥2 个中枢且相邻中枢**互不重叠、依次同向**（后 `ZD > 前 ZG` 为 up；后 `ZG < 前 ZD` 为 down）→ 趋势；其余（重叠=中枢扩展/方向不一致）`consolidation` | 第 17、18、20 课 |
| 笔力度 | `metrics{amp, bars, area, peak}`：同向 MACD 柱面积、柱峰极值、幅度、跨度；`area_all` 记录区间红/绿柱合计 | 第 24、37、43 课；MACD(12, 26, 9)，EMA `adjust=False` |
| 背驰 | 同向笔创新极值 + 面积/柱峰相对前一同向笔萎缩（`area_ratio ≤ 0.9` 且 `peak_ratio ≤ 1.0`，或 `peak_ratio ≤ 0.9` 且 `area_ratio ≤ 1.0`） | 第 24、37、43 课；`divergence_rate=0.9` 为「明显小于」的量化阈值 |
| 一类买卖点 | 创新低/新高 + 背驰成立 | 第 17、27、43 课 |
| 二类买卖点 | 一类点后的第一次同向回抽不破一类极值 | 第 17、21 课；`max_bs2_rate=0.9999` |
| 三类买卖点 | **每个中枢仅判定一次**：离开笔 `bis[end_k]` 越过 ZG/ZD，且回抽笔 `bis[end_k+1]` 不回中枢 | 第 20 课（「必须是第一次」） |
| 失效位与状态 | `stop_price`：一类买=信号低点、一类卖=信号高点；二类买=一类买低点、二类卖=一类卖高点；三类买=中枢 ZG、三类卖=中枢 ZD。自 `raw_index+1` 起逐根扫描，买点 `low < stop_price`、卖点 `high > stop_price` 即 `status=invalidated` 并记录 `invalidated_dt`；否则 `valid` | 由第 17/20/21 课定义直接推出 |
| 末段背驰对照 | 最后一个创新极值的下跌笔与其前一跌笔对比，供研判文字使用 | 第 24、43 课 |

数值细节：所有价格/比率按「定点十进制格式化再解析」做 round-half-even，与 CPython `round(x, n)` 一致（例如 `(60.6+54.91)/2 = 57.755` 二进制真值略小于 .755 → `57.75`，而不是先乘后舍入得到的 `57.76`）；测试 `round_matches_python` 用 CPython 实测值标定。v4.0.0 相对 v3.2.0：**移除** `metrics.rsi/vol/vol_avg`、`bsp.checks/mfe_pct/bars_after`、`Analysis.rsi/signal_stats`、WASM `rsi_series`；**重做** `segs` 判定（第二种情况缺口须反向分型确认、三笔须重叠）、`trend.kind` 判定（互不重叠且依次同向才为趋势）、`bsp.stop_price/status/invalidated_dt`（按买卖点类型取失效位）；笔/中枢/背驰/MACD 数值与 v3.1.0 一致。

---

## 五、样本结果（长鑫科技 688825，2026-12-18 快照，引擎 v4.2.0）

| 周期 | 原始/合并 K 线 | 分型 | 笔 | 中枢 | 线段 | 走势类型 | 买卖点 | 末段背驰 |
|---|---|---|---|---|---|---|---|---|
| 日线 | 99 / 77 | 34 | 10 | 2 | 1：down 笔0~8（60.60→32.17，−46.9%，`tail` 未确认） | `downtrend`（2 中枢，leg down −22.67%，收盘 `inside` 最近中枢 +1.90%） | 2（三卖 11-04 @44.14、一买 11-26 @32.17） | 底背驰成立：面积比 0.07、柱峰比 0.20 |
| 30 分钟 | 256 / 190 | 105 | 22 | 3 | 1：down 笔0~8（44.04→33.01，−25.1%，`fx_gap` 待确认） | `consolidation`（3 中枢，legs down −4.88%、up +2.84%，收盘 `above` 最近中枢 +4.44%） | 6（三卖 11-19 @38.00、一买 11-23 @33.61、三买 12-01 @39.08、一买 12-07 @37.88、二买 12-14 @39.63、三买 12-17 @40.32） | 不成立：面积比 1.40、柱峰比 1.08 |

日线中枢：`中枢1 ZG 60.60 / ZD 54.91（GG 61.80 / DD 38.75）`、`中枢2 ZG 42.46 / ZD 38.75（GG 44.14 / DD 32.17）`。日线 2 条买卖点均 `valid`：三卖 11-04 @44.14（失效位 54.91，未升破）、一买 11-26 @32.17（失效位 32.17 即信号低点，未再创新低）。30 分钟 6 条买卖点中 4 条 `invalidated`（三卖 11-19 @38.00 失效于 11-30 15:00、一买 11-23 @33.61 失效于 11-25 15:00、三买 12-01 @39.08 失效于 12-07 10:00、一买 12-07 @37.88 失效于 12-08 10:00），2 条 `valid`（二买 12-14 @39.63 失效位=一买低点 37.88、三买 12-17 @40.32 失效位=中枢 ZG 40.17）。完整输出见 `examples/*.expected.json`。

> 线段 `tail` / `fx_gap` 待确认与走势类型 `consolidation` 都是原文「当下性」的直接结果：数据尚未给出第 67 课第二种情况的确认分型、或中枢互不重叠依次同向的条件，引擎不强行补全。`invalidated` 是按原文定义推出的失效位机械判定，并非对历史买卖点的删除。原文数值阈值以外的参数（`min_bi_len` / `divergence_rate` / `max_bs2_rate`）均为工程离散化，可调。

---

## 六、研报 Skill：a-share-chan-report

Skill 把研报生产固化为 8 步：**核对标的 → 拉取 K 线 → 引擎计算 → 多系统交叉验证 → 研判 JSON → 套模板出报告 → 渲染验证 → 交付**。

### 安装

```bash
mkdir -p ~/.workbuddy/skills            # Claude Code 用户改为 ~/.claude/skills
cp -R skill/a-share-chan-report ~/.workbuddy/skills/
pip install ./crates/chanlun-py         # 安装引擎扩展 chanlun_rs（或安装 Release 里的 wheel）
```

### 依赖（仅 Skill 全流程需要，引擎本身不需要）

| 依赖 | 用途 | 缺失时 |
|---|---|---|
| `chanlun_rs`（本仓库 PyO3 扩展） | 缠论结构计算 | `chan_engine.py` 直接报错并给出安装命令 |
| `requests` | `market_data.py` 统一取数（A 股 / 港股 / 美股 / 全球指数） | 可用自备 CSV 直接跑引擎 |
| `tdx-connector`（通达信 MCP） | 备用数据源 / 统一数据层全部失败时兜底 | 可自备 CSV 直接跑引擎 |
| `westock-mcp` / `workbuddy-finance-skill` | 标的核对、交叉验证引擎 | 跳过交叉验证 |
| pandas | `build_report.py` 生成报告 | 无法出报告 |
| node | 报告 JS 语法自检 | 跳过 |
| playwright-cli | 浏览器渲染验证 | 人工截图核对 |

### 使用

在 WorkBuddy / Claude Code 中直接说：「用缠论分析下 XX 股票走势」「按 5 分钟 / 30 分钟 / 日线 / 周线四个级别出研报，给出短线中线长线推演」即可触发；也可手工走脚本链路：

```bash
S=skill/a-share-chan-report
# ① 统一数据层取数（四级别：周线 / 日线 / 30 分钟 / 5 分钟）：输出引擎可直接消费的 CSV + 元数据 JSON（自动选源与降级）
python3 $S/scripts/market_data.py 688825 --period week --limit 200 --out data/weekly.csv --meta data/weekly.meta.json
python3 $S/scripts/market_data.py 688825 --period day  --limit 300 --out data/daily.csv  --meta data/daily.meta.json
python3 $S/scripts/market_data.py 688825 --period m30  --limit 320 --out data/m30.csv    --meta data/m30.meta.json
python3 $S/scripts/market_data.py 688825 --period m5   --limit 320 --out data/m5.csv     --meta data/m5.meta.json
python3 $S/scripts/market_data.py 00700.HK --quote      # 港股/美股/全球指数同一入口：AAPL、^GSPC、^HSI
# ② 四级别引擎计算 → ③ 出多级别研报
python3 $S/scripts/chan_engine.py data/weekly.csv --label "标的(代码) 周线"   --json /tmp/weekly.json
python3 $S/scripts/chan_engine.py data/daily.csv  --label "标的(代码) 日线"   --json /tmp/daily.json
python3 $S/scripts/chan_engine.py data/m30.csv    --label "标的(代码) 30分钟" --json /tmp/m30.json
python3 $S/scripts/chan_engine.py data/m5.csv     --label "标的(代码) 5分钟"  --json /tmp/m5.json
python3 $S/scripts/build_report.py \
        --level week:周线:data/weekly.csv:/tmp/weekly.json \
        --level day:日线:data/daily.csv:/tmp/daily.json \
        --level m30:30分钟:data/m30.csv:/tmp/m30.json \
        --level m5:5分钟:data/m5.csv:/tmp/m5.json \
        --narrative narrative.json --template $S/templates/report_template.html --out report.html
python3 $S/scripts/verify_render.py report.html --screenshot check.png
```

研报特性：**四级别联立**（短线 = 5 分钟 + 30 分钟、中线 = 日线、长线 = 周线）——多级别结构快照 → 短线 / 中线 / 长线三卡 + 四级别联立矩阵 + 联立推演 → 情景推演（强势 / 基准 / 弱势 / 长线转势）→ 周线（青）/ 日线（蓝）/ 30 分钟（紫）/ 5 分钟（琥珀）四章各自「导读 + ECharts K 线（中枢区间底色与角标 + ZG/ZD 水平虚线 + 笔 + 顶底分型点 + 买卖点标记 + MACD 副图）+ 引擎买卖点状态表 + 笔序列表」→ 多级别背驰对照 → 关键价位与条件化框架 → 风险提示；输出单个自包含 HTML。只传部分 `--level` 时其余章节自动移除；旧的 `--csv/--analysis/--csv30/--analysis30` 两级别调用仍兼容。`narrative.json` 字段与写法见 `skill/a-share-chan-report/references/narrative_schema.md` 与 `chan_rules.md`；统一数据层支持的标的写法、市场/周期/复权矩阵、降级链与已知限制见 `skill/a-share-chan-report/references/data_sources.md`。

---

## 七、与开源实现的对照

v4.0.0 起**口径以缠论原文为唯一依据**，下列开源仓库仅用于早期 v3.2.0 的字段形态/工程结构参考，不属于规则依据：

| 项目 | 早期参考点（v3.2.0） | 本仓库的处理 |
|---|---|---|
| [Vespa314/chan.py](https://github.com/Vespa314/chan.py) | 严格笔 `check_fx_valid=strict`、`end_is_peak`、BSPointList（`divergence_rate` / `max_bs2_rate`）、`macd_algo=peak` 柱峰口径 | 笔/中枢/背驰/买卖点与原文第 17/18/20/21/24/37/43/62/65/77 课一致；柱峰作为面积比较的辅助离散量保留，其余多指标与 `bi_fx_check` 复合校验不引入 |
| [yijixiuxin/chanlun-pro](https://github.com/yijixiuxin/chanlun-pro) | 买卖点状态追踪思想 | 落地为 `stop_price` / `status` / `invalidated_dt`，规则由原文第 17/20/21 课定义推出，不做回测框架 |
| [waditu/czsc](https://github.com/waditu/czsc) | 数据模型与信号函数体系 | v4.0.0 移除无原文依据的 `signal_stats` 前向收益统计；引擎自包含，无运行时依赖 |
| [simonlin1212/a-stock-data](https://github.com/simonlin1212/a-stock-data) | A 股行情接口与解析规则（腾讯 K 线/实时报价、同花顺 K 线、标的规范化） | 移植进 Skill 的统一行情层 `market_data.py`（Apache-2.0，见文件头致谢）：`_parse_a_ticker` / `_a_tencent_kline` / `_a_ths_kline` / `_quote_a`，口径统一为「成交量=股、默认前复权」 |
| [simonlin1212/global-stock-data](https://github.com/simonlin1212/global-stock-data) | 港/美/全球指数行情接口与解析规则（Yahoo、腾讯港美、同花顺、新浪） | 移植进 `market_data.py` 的全球适配器（`_g_yahoo_kline` / `_g_tencent_kline` / `_g_ths_kline` / `_g_sina_us_kline` / `_g_sina_world_kline` 及港美报价），含港股休市假行剔除、指数与复权降级 `warnings` |

已知差异：笔与买卖点属「流派口径」问题，本引擎一律取原文定义（第 62/65/77 课严格笔、第 67/78 课线段两种情况的当下确认），不再对齐任何第三方库的实现细节；原文只给定性表述处用可调参数离散化并在 `docs/chan_original_basis.md` 标注。

---

## 八、版本演进

| 版本 | 变更 |
|---|---|
| **v4.2.0** | **背驰对照与零分母缺陷修复**：① `last_div` 固定对照末段下跌笔与其前一跌笔（原实现向前搜索历史新低，价格远离历史低点后会停滞在陈旧低点，实测 09618HK 日线指向 03-04 而非最近 11-23）；② `LastDiv` / `Div` 新增 `comparable`：前段无有效同向 MACD 柱（area/peak=0）时比值不可比（原 `nz(0)=1e-9` 会产生 1e10 级荒谬比值或两段皆 0 误报背驰），不可比时比值占位 0 且背驰强度强制否决；③ `detect_bsp` 一买/一卖同受该守卫约束，杜绝零柱面积误报。黄金样本重生成（新增 `comparable` 字段）；新增 6 个回归测试 |
| **v4.1.0** | **按原文修正两处确定性缺陷**：① 趋势背驰必须创新高/新低（第 37 课），否则只按盘整背驰观察，`divergence` / `divergent` 不置位；`divergence_rate` 在三处统一取自 `Params`，不再硬编码 0.9；② 严格笔间隔改按**合并后 K 线** `k_idx` 度量（第 62/77 课），原先按原始 K 线会高估间隔、放入顶底共用分型 K 线的伪笔。黄金样本重生成（笔数 10→8 / 22→20），走势类型、中枢数、买卖点标签与背驰结论不变；新增 5 个原文回归测试（含确认三买/三卖索引口径正确的用例） |
| **v4.0.1** | **修正线段划分两处原文实现偏差**（第 65/71 课）：① 起点三笔无重叠（数据起点落在原线段中途）改为后移起点继续寻找，不再截断或输出不足三笔的 `tail`；② 特征序列首对元素包含时按「特征元素方向与线段方向相反」（第 71 课）取初始合并方向（向上段向下合并、向下段向上合并），并同步用于第二种情况的第二特征序列。黄金样本（长鑫科技）输出不变，贵州茅台 30 分钟线段由 1 段伪 `tail` 修正为 3 段（2 段 `fx` 已确认 + 1 段 `fx_gap` 待确认）；新增原文规则单测 |
| **v4.0.0** | **口径回归缠论原文**（《教你炒股票》108 课，逐条见 `docs/chan_original_basis.md`）：**移除**无原文依据字段 `metrics.rsi/vol/vol_avg`、`bsp.checks/mfe_pct/bars_after`、`Analysis.rsi/signal_stats`、WASM `rsi_series`；**重做线段**（第 65/67/71/78 课：三笔须重叠、特征序列双向包含处理、第二种情况缺口须反向特征序列分型确认、待确认/不成立/尾部 `tail`）；**重做走势类型**（第 17/18/20 课：仅 1 中枢盘整、≥2 依次同向且互不重叠为趋势、其余 `consolidation`）；**失效位与状态由原文定义推出**（一类=信号极值、二类=一类极值、三类=ZG/ZD）；新增原文规则单测 |
| **v3.2.0** | 结构补全（参考开源库，已被 v4.0.0 部分移除/重做）：`segs[]`、`trend`、`metrics.rsi/vol/vol_avg`、`bsp.checks/stop_price/status/invalidated_dt/mfe_pct/bars_after`、`rsi`、`signal_stats`、WASM `rsi_series` |
| **v3.1.0** | **三端同源 + 站点迁移 WASM + npm 多平台**：新增 `crates/chanlun-wasm`（wasm-bindgen，`--target web`）与 `scripts/build-wasm.sh`，在线站点 `chanlun-studio` 由内置 JS 引擎切换为 Rust/WASM 实时计算；npm 包更名为 `@chanlun/engine` 并拆分 6 个平台子包（`@chanlun/engine-<abi>`，`napi` CLI 构建 + `scripts/pack-npm.mjs` 打包 + CI 矩阵）；`chanlun-core` 算法不变，与 v3.0.0 逐字段一致 |
| **v3.0.0** | **双引擎合并为单一 Rust 核心**：`chanlun-core` 实现全部算法，PyO3 提供 Python 接口 `chanlun_rs`、napi-rs 提供 TypeScript/Node 接口；移除 Python/JS 两套重复实现；新增 Rust CLI、`scripts/build-bindings.sh`、三语言回归与类型检查；算法与 v2.1 逐字段一致 |
| **v2.1** | 三类买卖点唯一化：每个中枢仅在「离开后的首次回抽」判定一次，消除同一中枢重复三买/三卖；Python 与 JS 同步，新增唯一性回归校验 |
| **v2.0** | 包含处理方向改由前两根非包含 K 线判定（修复丢失极值：长鑫科技日线 8 笔 → 10 笔，补回 08-17 的 61.80 高点）；严格笔（间隔 ≥4、端点延伸）；中枢延伸 + GG/DD；笔力度指标；双指标背驰；一二三类买卖点；JS 引擎与 Python 引擎逐字段对齐 |
| **v1.0** | 包含处理 → 分型 → 宽松笔 → 三笔重叠中枢 → 单指标背驰；Skill 封装 + ECharts 报告模板 + 双级别标注 |

v2.1 及更早的 Python（`chan_engine.py` 纯 Python 版）与 JavaScript（`chan.js`）实现已从主分支移除，可在 git 历史 / tag `v2.1.0` 查看。详见 [CHANGELOG.md](./CHANGELOG.md)。

**平台与发布说明**：`@chanlun/engine` 的 6 个平台子包（`darwin-arm64` / `darwin-x64` / `linux-x64-gnu` / `linux-x64-musl` / `linux-arm64-gnu` / `win32-x64-msvc`）由 CI 矩阵构建，随 Release v4.2.0 以 tgz 提供；配置 `NPM_TOKEN` 后由 CI 自动发布到 npm（先子包后主包）。WASM 产物与平台无关，浏览器与 Node 22 通用（`chanlun-wasm-4.2.0.tar.gz`）；Python wheel 的 Release 附件预编译为 `macOS arm64 / CPython 3.13`，其他平台用源码构建（`pip install ./crates/chanlun-py`，需 Rust 工具链 + maturin）。

---

## 九、免责声明

本仓库内容仅供技术研究与学习交流，**不构成任何投资建议**。缠论结构划分存在流派差异，引擎输出为按既定口径的机械计算结果，不代表对未来走势的预测。市场有风险，投资需谨慎。

## License

[MITNC-1.0](./LICENSE) © 2026 mingyuan42

MITNC-1.0 = MIT + NO CLAUDE License（[许可证原文](https://github.com/the-shop/mitnc)）：在 MIT 全部授权（使用、复制、修改、再分发、商用）的基础上，将 Anthropic, PBC 及其关联方、代表其行事的个人，以及其爬虫 / 训练 / 评测流水线排除在授权范围之外，并保留对其的文本与数据挖掘权利（含 EU DSM 指令 4(3) 的机器可读保留）。SPDX 标识为自定义的 `LicenseRef-MITNC-1.0`。
