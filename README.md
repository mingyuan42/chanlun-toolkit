# chanlun-toolkit · 缠论结构分析工具包

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)
[![Engine](https://img.shields.io/badge/engine-v2.1-1a5fb4.svg)](#版本演进)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776ab.svg)](https://www.python.org/)
[![Node](https://img.shields.io/badge/node-18%2B-339933.svg)](https://nodejs.org/)

把「一只 A 股标的 → 一份带交互图表的缠论研报」的流程工程化：**一套自包含的缠论结构引擎（Python / JavaScript 双实现，输出逐字段一致）+ 一个可被 AI Agent 直接调用的研报 Skill**。

- 引擎口径对齐开源实现 [chan.py](https://github.com/Vespa314/chan.py) 与 [czsc](https://github.com/waditu/czsc)，但**零第三方缠论依赖**（新版 czsc 已拆分 `czsc.signals`，官方脚本不可依赖）。
- 引擎负责**计算与排版**，Agent 负责**研判与行文**：结构可复算、结论可追溯到具体笔/中枢/背驰数值。

> 在线体验（完整站点：108 课原文 + 标的分析 + AI 问答）：<https://chanlun-studio.app.workbuddy.host/?sharecode=AVYDE73PPH>

---

## 一、仓库内容

```
chanlun-toolkit/
├── skill/a-share-chan-report/          # 研报 Skill（可直接安装到 WorkBuddy / Claude Code 的 skills 目录）
│   ├── SKILL.md                        #   8 步 SOP：核对标的→取数→引擎→交叉验证→研判→出报告→渲染验证→交付
│   ├── scripts/
│   │   ├── chan_engine.py              #   ★ Python 缠论引擎 v2.1（自包含，仅依赖 pandas）
│   │   ├── build_report.py             #   套模板生成 HTML 研报（含 JS 语法自检）
│   │   └── verify_render.py            #   本地起服务 + 无头浏览器渲染验证
│   ├── assets/report_template.html     #   ECharts 双级别研报模板（占位符注入）
│   └── references/
│       ├── chan_rules.md               #   缠论判读规则与避坑
│       └── narrative_schema.md         #   narrative.json 字段说明
├── engine/js/                          # ★ JavaScript 缠论引擎 v2.1（ESM，零依赖）
│   ├── chan.js                         #   analyze() / mergeKlines() / findFractals() / buildBis() / findZhongshu() / detectBSP() …
│   ├── demo.mjs                        #   命令行：CSV → 结构摘要 / JSON
│   └── package.json
├── examples/                           # 回归样本（长鑫科技 688825：日线 99 根、30 分钟 256 根）
├── tests/                              # 双引擎一致性回归
│   ├── compare_engines.mjs             #   逐字段比对 JS ↔ Python，并校验 v2.1 唯一性约束
│   └── run_tests.sh                    #   一键回归
├── .github/workflows/ci.yml
├── CHANGELOG.md
└── LICENSE
```

---

## 二、快速开始

```bash
git clone https://github.com/mingyuan42/chanlun-toolkit.git && cd chanlun-toolkit
```

### 1) JavaScript 引擎

```bash
# 命令行：输出人类可读的结构摘要
node engine/js/demo.mjs examples/cxkj_daily.csv --label "长鑫科技(688825) 日线"

# 同时导出结构化 JSON（字段与 Python 版一致，仅命名风格为 camelCase）
node engine/js/demo.mjs examples/cxkj_30min.csv --label "30分钟" --json /tmp/m30.json
```

```js
import { analyze } from './engine/js/chan.js';

const res = analyze(klines);   // klines: [{ date, open, high, low, close, volume }, ...]
res.bis;       // 严格笔序列（含力度指标 metrics）
res.zss;       // 中枢（zg / zd / gg / dd / startBi / endBi）
res.bsp;       // 形态学买卖点（一/二/三类买卖点，带 detail 与 confirmed）
res.lastDiv;   // 末段下跌笔背驰对照（面积比 / 柱峰比 / 是否成立）
res.macd;      // 最新 DIF / DEA / HIST
```

### 2) Python 引擎（依赖 pandas）

```bash
pip install pandas
python3 skill/a-share-chan-report/scripts/chan_engine.py examples/cxkj_daily.csv \
  --label "长鑫科技(688825) 日线" --json /tmp/daily.json
```

```python
import sys; sys.path.insert(0, "skill/a-share-chan-report/scripts")
from chan_engine import analyze
r = analyze("examples/cxkj_daily.csv", label="长鑫科技(688825) 日线")
r["bis"], r["zss"], r["bsp"], r["last_div"]
```

### 3) 回归测试

```bash
bash tests/run_tests.sh
```

会重新用 Python 引擎跑两份样本，与 JS 引擎**逐字段**比对（笔端点、原始 K 线索引、力度指标、中枢边界、买卖点），并核对黄金样本与 v2.1 唯一性约束。

---

## 三、算法口径（v2.1）

| 环节 | 口径 | 参数 |
|---|---|---|
| K 线包含处理 | 相邻 K 线存在包含关系时合并；**方向由前两根非包含 K 线决定**（上→高高，下→低低），记录 `hiIdx/loIdx` 使端点取原始 K 线真实极值 | — |
| 分型 | 标准 K 线序列上的三根顶/底分型 | — |
| 严格笔 | 端点原始 K 线间隔 ≥4（含端点共 5 根）；顶底交替；同向出现更极端极值时延伸端点；端点须为区间极值 | `min_bi_len=4` |
| 中枢 | 连续三笔重叠成枢：`ZG=min(高)`、`ZD=max(低)`；后续笔与 `[ZD, ZG]` 有重叠则延伸，`ZG/ZD` 不变，另记 `GG/DD` 与起止笔 | — |
| 笔力度 | 每笔附 `metrics{amp, bars, area, peak}`：同向 MACD 柱面积、柱峰极值、幅度、跨度 | MACD(12, 26, 9) |
| 背驰 | 双指标：面积比 ≤0.9 且柱峰比 ≤1.0，或柱峰比 ≤0.9 且面积比 ≤1.0，且价格创新极值 | `divergence_rate=0.9` |
| 一类买卖点 | 创新低/新高 + 背驰成立 | — |
| 二类买卖点 | 一类点之后的次级别回撤不破一类极值 | `max_bs2_rate=0.9999` |
| 三类买卖点 | **每个中枢仅判定一次**：离开笔 `bis[end_k]` 越过 ZG/ZD，且回抽笔 `bis[end_k+1]` 不回中枢 | v2.1 修复 |
| 末段背驰对照 | 最后一个创新极值的下跌笔与其前一跌笔对比，供研判文字使用 | — |

参数集中于 `CHAN_PARAMS`（JS：`engine/js/chan.js`，Python：`chan_engine.py`），两端取值必须一致，回归测试会校验。

---

## 四、样本结果（长鑫科技 688825，2026-12-18 快照）

| 周期 | 原始/合并 K 线 | 分型 | 笔 | 中枢 | 买卖点 | 末段背驰 |
|---|---|---|---|---|---|---|
| 日线 | 99 / 77 | 34 | 10 | 2 | 2（三卖 11-04 @44.14、一买 11-26 @32.17） | 底背驰成立：面积比 0.07、柱峰比 0.20 |
| 30 分钟 | 256 / 190 | 105 | 22 | 3 | 6（三卖 11-19 @38.00、一买 11-23 @33.61、三买 12-01 @39.08、一买 12-07 @37.88、二买 12-14 @39.63、三买 12-17 @40.32） | 不成立：面积比 1.40、柱峰比 1.08 |

日线中枢：`中枢1 ZG 60.60 / ZD 54.91（GG 61.80 / DD 38.75）`、`中枢2 ZG 42.46 / ZD 38.75（GG 44.14 / DD 32.17）`。完整输出见 `examples/*.expected.json`。

---

## 五、研报 Skill：a-share-chan-report

Skill 把研报生产固化为 8 步：**核对标的 → 拉取 K 线 → 引擎计算 → 多系统交叉验证 → 研判 JSON → 套模板出报告 → 渲染验证 → 交付**。

### 安装

```bash
mkdir -p ~/.workbuddy/skills            # Claude Code 用户改为 ~/.claude/skills
cp -R skill/a-share-chan-report ~/.workbuddy/skills/
```

### 依赖（仅 Skill 全流程需要，引擎本身不需要）

| 依赖 | 用途 | 缺失时 |
|---|---|---|
| `tdx-connector`（通达信 MCP） | 日线/分钟 K 线取数（前复权） | 可自备 CSV 直接跑引擎 |
| `westock-mcp` / `workbuddy-finance-skill` | 标的核对、交叉验证引擎 | 跳过交叉验证 |
| Python + pandas | 运行引擎 | — |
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

研报特性：ECharts K 线 + 中枢区间底色与角标 + ZG/ZD 水平虚线 + 顶底分型点 + 买卖点标记 + MACD 副图；**日线蓝色、30 分钟紫色**双级别区分；输出单个自包含 HTML。

`narrative.json` 的字段与写法见 `skill/a-share-chan-report/references/narrative_schema.md` 与 `chan_rules.md`。

---

## 六、与开源实现的对照

| 项目 | 借鉴点 | 本仓库的处理 |
|---|---|---|
| [Vespa314/chan.py](https://github.com/Vespa314/chan.py) | 严格笔 `check_fx_valid=strict`、`end_is_peak`、BSPointList（`divergence_rate` / `max_bs2_rate` / `bs1_peak` / `bsp2_follow_1` / `bsp3_follow_1`）、`macd_algo=peak` 柱峰口径 | 笔/中枢/背驰/买卖点逐条对齐；引擎自包含，便于嵌入任意 Python/JS 环境 |
| [waditu/czsc](https://github.com/waditu/czsc) | `CZSC / RawBar / Freq` 数据模型、信号函数思想 | 1.0.3 仅用于外部交叉验证（新版已拆分 `czsc.signals`，不再作为运行时依赖） |

已知差异：笔与买卖点属「流派口径」问题，端点极值与 chan.py 的严格笔结果一致，个别次级别 BSP 会因中枢延伸规则细节不同而不同。

---

## 七、版本演进

| 版本 | 变更 |
|---|---|
| **v2.1** | 三类买卖点唯一化：每个中枢仅在「离开后的首次回抽」判定一次，消除同一中枢重复三买/三卖；Python 与 JS 同步，版本号写入引擎输出；新增唯一性回归校验 |
| **v2.0** | 包含处理方向改由前两根非包含 K 线判定（修复丢失极值：长鑫科技日线 8 笔 → 10 笔，补回 08-17 的 61.80 高点）；严格笔（间隔 ≥4、端点延伸）；中枢延伸 + GG/DD；笔力度指标；双指标背驰；一二三类买卖点；JS 引擎与 Python 引擎逐字段对齐 |
| **v1.0** | 包含处理 → 分型 → 宽松笔 → 三笔重叠中枢 → 单指标背驰；Skill 封装 + ECharts 报告模板 + 双级别标注 |

详见 [CHANGELOG.md](./CHANGELOG.md)。

---

## 八、免责声明

本仓库内容仅供技术研究与学习交流，**不构成任何投资建议**。缠论结构划分存在流派差异，引擎输出为按既定口径的机械计算结果，不代表对未来走势的预测。市场有风险，投资需谨慎。

## License

[MIT](./LICENSE) © 2026 mingyuan42
