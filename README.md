# chanlun-toolkit · 缠论结构分析工具包

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)
[![Engine](https://img.shields.io/badge/engine-v3.1.0-e43716.svg)](#八版本演进)
[![Rust](https://img.shields.io/badge/core-Rust-000000.svg?logo=rust)](./crates/chanlun-core)
[![Python](https://img.shields.io/badge/bindings-Python%20%7C%20PyO3-3776ab.svg?logo=python)](./crates/chanlun-py)
[![TypeScript](https://img.shields.io/badge/bindings-TypeScript%20%7C%20napi--rs-3178c6.svg?logo=typescript)](./packages/chanlun-node)
[![WASM](https://img.shields.io/badge/target-WebAssembly-654ff0.svg?logo=webassembly)](./crates/chanlun-wasm)

把「一只 A 股标的 → 一份带交互图表的缠论研报」的流程工程化：**一个 Rust 引擎核心 `chanlun-core`，三套语言接口（Python / TypeScript / WebAssembly），外加一个可被 AI Agent 直接调用的研报 Skill**。

- 引擎口径对齐开源实现 [chan.py](https://github.com/Vespa314/chan.py) 与 [czsc](https://github.com/waditu/czsc)，但**零第三方缠论依赖**。算法只写一遍（Rust），Python、TypeScript、浏览器三端共享同一份实现与同一份输出 schema，不再有双实现漂移问题。
- Python 接口：**PyO3** 扩展模块 `chanlun_rs`（maturin 构建 wheel / pip 安装）；TypeScript 接口：**napi-rs** 原生插件 `@chanlun/engine`（6 平台预编译子包 + `index.d.ts` 全量类型）；WebAssembly 接口：**wasm-bindgen** 产物 `chanlun_wasm`（`--target web`，在线站点即用此接口实时计算）。
- 引擎负责**计算与排版**，Agent 负责**研判与行文**：结构可复算、结论可追溯到具体笔/中枢/背驰数值。

> 在线体验（完整站点：108 课原文 + 标的分析（Rust/WASM 实时运行）+ AI 问答）：<https://chanlun-studio.app.workbuddy.host/?sharecode=AVYDE73PPH>
>
> 预编译产物（研报 Skill 包、Python wheel、WASM 包、`@chanlun/engine` 主包 + 6 平台子包 tgz）：[GitHub Releases · v3.1.0](https://github.com/mingyuan42/chanlun-toolkit/releases/tag/v3.1.0)

---

## 一、架构

```
                         ┌──────────────────────────────────────┐
                         │        chanlun-core（Rust）           │
                         │  包含处理 → 分型 → 严格笔 → 中枢      │
                         │  → 笔力度 → 背驰 → 形态学买卖点       │
                         │  analyze_csv / analyze_klines        │
                         └───┬──────────────┬──────────────┬────┘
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
├── crates/
│   ├── chanlun-core/                  # ★ 引擎核心（库 + CLI `chanlun`）
│   │   ├── src/lib.rs                 #   算法实现、数据结构、serde schema
│   │   ├── src/bin/chanlun.rs         #   CLI：CSV → 摘要 / JSON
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
│   ├── scripts/{chan_engine.py, build_report.py, verify_render.py}
│   ├── assets/report_template.html
│   └── references/{chan_rules.md, narrative_schema.md}
├── examples/                          # 回归样本（长鑫科技 688825：日线 99 根、30 分钟 256 根）+ 黄金输出
├── scripts/
│   ├── build-bindings.sh              # 一键构建 Python wheel + Node 原生插件
│   ├── build-wasm.sh                  # 构建 WASM 包（--sync-site 同步到站点）
│   └── pack-npm.mjs                   # 组装 6 个平台子包 + 主包 → dist/npm/*.tgz
├── tests/                             # compare_expected.py / test_python_api.py / test_node_api.mjs / test_wasm.mjs / ts/ / run_tests.sh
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
chanlun-core = { git = "https://github.com/mingyuan42/chanlun-toolkit", package = "chanlun-core", tag = "v3.1.0" }
```

### 2) Python（PyO3 扩展 `chanlun_rs`）

```bash
bash scripts/build-bindings.sh --install-py   # 或：pip install ./crates/chanlun-py；或 pip install chanlun_rs-3.1.0-*.whl
```

```python
import json, chanlun_rs

chanlun_rs.version()   # 'v3.1.0'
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

> **发布状态**：v3.1.0 的主包与 6 个平台子包已由 CI 打好 tgz（见 Release 附件），**尚未发布到 npm 公共源**。在仓库 Secrets 配置 `NPM_TOKEN` 后推送 `v*` tag，`pack-npm` job 会先发布 6 个子包、再发布主包；也可用 Release 附件本地安装：
>
> ```bash
> npm install ./chanlun-engine-3.1.0.tgz ./chanlun-engine-<abi>-3.1.0.tgz   # 或分别解压到 node_modules/@chanlun/{engine,engine-<abi>}
> ```

```ts
import { analyze, analyzeCsv, parseCsvFile, version, type Analysis, type Kline } from '@chanlun/engine';

version();                                          // 'v3.1.0'
const klines: Kline[] = parseCsvFile('examples/cxkj_daily.csv');
const a: Analysis = analyze(klines, '长鑫科技(688825) 日线');   // 或 analyzeCsv(path, label)
a.bis[0].metrics.area; a.zss[0].zg; a.bsp[0].label; a.last_div?.divergence;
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

WASM 导出：`engine_version()`、`analyze_klines_json(klines_json, label)`。返回值为标准 `Analysis` JSON 全部字段 + `macd_series{dif,dea,hist}`、`dates`、`closes`、`raw_count`（核心 schema 与黄金样本不变）。WASM 无文件系统，不提供 CSV 路径入口。

### 5) 回归测试

```bash
bash tests/run_tests.sh                 # 1/5 Rust 单测 → 2/5 CLI → 3/5 Python → 4/5 Node → 5/5 WASM（缺产物自动跳过）
node tests/test_wasm.mjs                # 单独跑 WASM（需先 bash scripts/build-wasm.sh）
```

| 阶段 | 内容 |
|---|---|
| `cargo test -p chanlun-core` | 舍入 / EMA / 日期归一化单测 + `tests/golden.rs` 两份黄金样本逐字段回归 + 非法输入报错 |
| Rust CLI | 输出 JSON 与 `examples/*.expected.json` 逐字段比对 |
| `tests/test_python_api.py` | `chanlun_rs` 原生接口、`chan_engine.py` 封装、K 线数组入口、摘要、唯一性约束、错误输入 |
| `tests/test_node_api.mjs` | 平台感知加载器、`analyzeCsv`、`parseCsvFile → analyze`、乱序输入、空输入报错、版本号 |
| `tests/test_wasm.mjs` | WASM 输出与黄金样本逐字段一致、`macd_series` 与 `macd.hist/hist5` 对齐、乱序与错误输入 |
| `tsc --noEmit`（CI） | `tests/ts/types_check.ts` 严格类型检查（含 `@ts-expect-error` 反向校验） |

---

## 三、输出 schema

三种接口返回同一份结构（snake_case，与 `examples/*.expected.json` 完全一致）：

| 字段 | 说明 |
|---|---|
| `engine_version` / `params` / `label` / `bars` / `start` / `end` | 引擎版本、参数口径、标的、K 线数与区间 |
| `last_close` / `max_high` / `min_low` | 区间统计 |
| `merged_bars` / `fx_count` | 合并后标准 K 线数、分型数 |
| `bis[]` | 严格笔：`idx, start/end{dt,price,type,raw_index,k_idx}, dir, high, low, chg_pct, signals[], metrics{amp,bars,area,peak,area_all{red,green}}` |
| `zss[]` | 中枢：`zg, zd, gg, dd, mid, start_k, end_k, start_dt, end_dt, dir` |
| `bsp[]` | 买卖点：`bi_idx, dir, type, label, dt, price, raw_index, detail, confirmed` |
| `last_div` | 末段创新极值下跌笔 vs 前一跌笔：`prev_*/cur_*`、`area_ratio`、`peak_ratio`、`divergence` |
| `macd` | `dif, dea, hist, hist5[]` |
| `div` | 末笔 vs 前一同向笔：`cur/prev{start,end,start_px,end_px,green,red,min,max,bars}`、`area_ratio`、`peak_ratio`、`new_extreme`、`divergent` |
| `macd_series` / `dates` / `closes` / `raw_count` | **仅 WASM 接口附加**：逐 bar 的 DIF/DEA/HIST（4 位小数）、规范化日期轴、收盘价序列、输入 K 线数 |

---

## 四、算法口径（v3.1.0）

| 环节 | 口径 | 参数 |
|---|---|---|
| K 线包含处理 | 相邻 K 线存在包含关系时合并；**方向由前两根非包含 K 线决定**（上→高高，下→低低），记录 `hi_idx/lo_idx` 使端点取原始 K 线真实极值 | — |
| 分型 | 标准 K 线序列上的三根顶/底分型 | — |
| 严格笔 | 端点原始 K 线间隔 ≥4（含端点共 5 根）；顶底交替；同向出现更极端极值时延伸端点；端点须为区间极值 | `min_bi_len=4` |
| 中枢 | 连续三笔重叠成枢：`ZG=min(高)`、`ZD=max(低)`；后续笔与 `[ZD, ZG]` 有重叠则延伸，`ZG/ZD` 不变，另记 `GG/DD` 与起止笔 | — |
| 笔力度 | `metrics{amp, bars, area, peak}`：同向 MACD 柱面积、柱峰极值、幅度、跨度 | MACD(12, 26, 9)，EMA `adjust=False` |
| 背驰 | 双指标：面积比 ≤0.9 且柱峰比 ≤1.0，或柱峰比 ≤0.9 且面积比 ≤1.0，且价格创新极值 | `divergence_rate=0.9` |
| 一类买卖点 | 创新低/新高 + 背驰成立 | — |
| 二类买卖点 | 一类点之后的次级别回撤不破一类极值 | `max_bs2_rate=0.9999` |
| 三类买卖点 | **每个中枢仅判定一次**：离开笔 `bis[end_k]` 越过 ZG/ZD，且回抽笔 `bis[end_k+1]` 不回中枢 | v2.1 修复，v3 继承 |
| 末段背驰对照 | 最后一个创新极值的下跌笔与其前一跌笔对比，供研判文字使用 | — |

数值细节：所有价格/比率按「定点十进制格式化再解析」做 round-half-even，与 CPython `round(x, n)` 一致（例如 `(60.6+54.91)/2 = 57.755` 二进制真值略小于 .755 → `57.75`，而不是先乘后舍入得到的 `57.76`）；测试 `round_matches_python` 用 CPython 实测值标定。v3.1.0 算法与 v3.0.0 逐字段一致，仅 `engine_version` 与新增的 WASM 附加字段不同。

---

## 五、样本结果（长鑫科技 688825，2026-12-18 快照，引擎 v3.1.0）

| 周期 | 原始/合并 K 线 | 分型 | 笔 | 中枢 | 买卖点 | 末段背驰 |
|---|---|---|---|---|---|---|
| 日线 | 99 / 77 | 34 | 10 | 2 | 2（三卖 11-04 @44.14、一买 11-26 @32.17） | 底背驰成立：面积比 0.07、柱峰比 0.20 |
| 30 分钟 | 256 / 190 | 105 | 22 | 3 | 6（三卖 11-19 @38.00、一买 11-23 @33.61、三买 12-01 @39.08、一买 12-07 @37.88、二买 12-14 @39.63、三买 12-17 @40.32） | 不成立：面积比 1.40、柱峰比 1.08 |

日线中枢：`中枢1 ZG 60.60 / ZD 54.91（GG 61.80 / DD 38.75）`、`中枢2 ZG 42.46 / ZD 38.75（GG 44.14 / DD 32.17）`。与 v2.1（Python/JS 双引擎）结果逐字段相同，仅 `engine_version` 变化。完整输出见 `examples/*.expected.json`。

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
| `tdx-connector`（通达信 MCP） | 日线/分钟 K 线取数（前复权） | 可自备 CSV 直接跑引擎 |
| `westock-mcp` / `workbuddy-finance-skill` | 标的核对、交叉验证引擎 | 跳过交叉验证 |
| pandas | `build_report.py` 生成报告 | 无法出报告 |
| node | 报告 JS 语法自检 | 跳过 |
| playwright-cli | 浏览器渲染验证 | 人工截图核对 |

### 使用

在 WorkBuddy / Claude Code 中直接说：「用缠论分析下 XX 股票走势」「给 XX 加上 30 分钟级别」即可触发；也可手工走脚本链路：

```bash
S=skill/a-share-chan-report
python3 $S/scripts/chan_engine.py  data/daily.csv --label "标的(代码) 日线" --json /tmp/daily.json
python3 $S/scripts/chan_engine.py  data/m30.csv   --label "标的(代码) 30分钟" --json /tmp/m30.json
python3 $S/scripts/build_report.py --csv data/daily.csv --analysis /tmp/daily.json \
        --csv30 data/m30.csv --analysis30 /tmp/m30.json \
        --narrative narrative.json --template $S/assets/report_template.html --out report.html
python3 $S/scripts/verify_render.py report.html --screenshot check.png
```

研报特性：ECharts K 线 + 中枢区间底色与角标 + ZG/ZD 水平虚线 + 顶底分型点 + 买卖点标记 + MACD 副图；**日线蓝色、30 分钟紫色**双级别区分；输出单个自包含 HTML。`narrative.json` 字段与写法见 `skill/a-share-chan-report/references/narrative_schema.md` 与 `chan_rules.md`。

---

## 七、与开源实现的对照

| 项目 | 借鉴点 | 本仓库的处理 |
|---|---|---|
| [Vespa314/chan.py](https://github.com/Vespa314/chan.py) | 严格笔 `check_fx_valid=strict`、`end_is_peak`、BSPointList（`divergence_rate` / `max_bs2_rate` / `bs1_peak` / `bsp2_follow_1` / `bsp3_follow_1`）、`macd_algo=peak` 柱峰口径 | 笔/中枢/背驰/买卖点逐条对齐；引擎自包含，便于嵌入任意 Rust / Python / Node / 浏览器环境 |
| [waditu/czsc](https://github.com/waditu/czsc) | `CZSC / RawBar / Freq` 数据模型、信号函数思想 | 1.0.3 仅用于外部交叉验证（新版已拆分 `czsc.signals`，不再作为运行时依赖） |

已知差异：笔与买卖点属「流派口径」问题，端点极值与 chan.py 的严格笔结果一致，个别次级别 BSP 会因中枢延伸规则细节不同而不同。

---

## 八、版本演进

| 版本 | 变更 |
|---|---|
| **v3.1.0** | **三端同源 + 站点迁移 WASM + npm 多平台**：新增 `crates/chanlun-wasm`（wasm-bindgen，`--target web`）与 `scripts/build-wasm.sh`，在线站点 `chanlun-studio` 由内置 JS 引擎切换为 Rust/WASM 实时计算；npm 包更名为 `@chanlun/engine` 并拆分 6 个平台子包（`@chanlun/engine-<abi>`，`napi` CLI 构建 + `scripts/pack-npm.mjs` 打包 + CI 矩阵）；`chanlun-core` 算法不变，与 v3.0.0 逐字段一致 |
| **v3.0.0** | **双引擎合并为单一 Rust 核心**：`chanlun-core` 实现全部算法，PyO3 提供 Python 接口 `chanlun_rs`、napi-rs 提供 TypeScript/Node 接口；移除 Python/JS 两套重复实现；新增 Rust CLI、`scripts/build-bindings.sh`、三语言回归与类型检查；算法与 v2.1 逐字段一致 |
| **v2.1** | 三类买卖点唯一化：每个中枢仅在「离开后的首次回抽」判定一次，消除同一中枢重复三买/三卖；Python 与 JS 同步，新增唯一性回归校验 |
| **v2.0** | 包含处理方向改由前两根非包含 K 线判定（修复丢失极值：长鑫科技日线 8 笔 → 10 笔，补回 08-17 的 61.80 高点）；严格笔（间隔 ≥4、端点延伸）；中枢延伸 + GG/DD；笔力度指标；双指标背驰；一二三类买卖点；JS 引擎与 Python 引擎逐字段对齐 |
| **v1.0** | 包含处理 → 分型 → 宽松笔 → 三笔重叠中枢 → 单指标背驰；Skill 封装 + ECharts 报告模板 + 双级别标注 |

v2.1 及更早的 Python（`chan_engine.py` 纯 Python 版）与 JavaScript（`chan.js`）实现已从主分支移除，可在 git 历史 / tag `v2.1.0` 查看。详见 [CHANGELOG.md](./CHANGELOG.md)。

**平台与发布说明**：`@chanlun/engine` 的 6 个平台子包（`darwin-arm64` / `darwin-x64` / `linux-x64-gnu` / `linux-x64-musl` / `linux-arm64-gnu` / `win32-x64-msvc`）由 CI 矩阵构建，随 Release v3.1.0 以 tgz 提供；配置 `NPM_TOKEN` 后由 CI 自动发布到 npm（先子包后主包）。WASM 产物与平台无关，浏览器与 Node 22 通用（`chanlun-wasm-3.1.0.tar.gz`）；Python wheel 的 Release 附件预编译为 `macOS arm64 / CPython 3.13`，其他平台用源码构建（`pip install ./crates/chanlun-py`，需 Rust 工具链 + maturin）。

---

## 九、免责声明

本仓库内容仅供技术研究与学习交流，**不构成任何投资建议**。缠论结构划分存在流派差异，引擎输出为按既定口径的机械计算结果，不代表对未来走势的预测。市场有风险，投资需谨慎。

## License

[MIT](./LICENSE) © 2026 mingyuan42
