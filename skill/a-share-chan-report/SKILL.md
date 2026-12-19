---
name: a-share-chan-report
display_name: A股缠论研报
display_name_en: A-Share Chanlun Report
description: 对 A 股个股做缠论结构分析并生成带交互图表的 HTML 研报。当用户提出"缠论分析某股票走势""用缠论看XX""生成缠论报告""分型/笔/中枢/背驰/买卖点分析"等需求时使用本技能。涵盖标的核对→统一数据源取数（market_data.py：A股/港股/美股/全球指数，腾讯/同花顺/Yahoo/新浪多源降级）→缠论结构计算（分型/笔/中枢/背驰）→交叉验证→ECharts研报生成→JS语法自检→浏览器渲染验证的完整闭环。适用于 A 股沪深京个股、指数（港美股/全球指数可复用同一引擎与数据层）。
description_zh: 对 A 股个股做缠论结构分析（分型/笔/中枢/背驰/买卖点），并生成 5 分钟、30 分钟、日线、周线四级别联立的交互式 HTML 研报，给出短线、中线、长线趋势研判与关键价位推演。
description_en: Analyze A-share stocks with Chanlun structure (fractals, strokes, pivots, divergence, buy/sell points) and generate an interactive four-timeframe (5m/30m/daily/weekly) HTML research report with short-, medium- and long-term trend scenarios and key price levels.
examples_zh:
  - "用缠论分析一下贵州茅台 600519 的走势"
  - "给中兴通讯 000063 出一份四级别缠论研报"
  - "看看宁德时代 300750 的日线和 30 分钟买卖点"
examples_en:
  - "Run a Chanlun analysis on Kweichow Moutai (600519)"
  - "Generate a four-timeframe Chanlun research report for ZTE (000063)"
  - "Show me the daily and 30-minute Chanlun buy/sell points for CATL (300750)"
version: 4.2.0
author: mingyuan42
agent_created: true
---

# A 股缠论走势分析报告

## Overview

将"给定一只 A 股标的，产出一份专业缠论 HTML 研报"的流程标准化。缠论分析涉及分型→笔→中枢→背驰的结构化计算，以及 K 线+中枢标注+MACD 的图表呈现，手工重复成本高且易错。本技能提供自包含的缠论引擎（Rust 核心 `chanlun-core`，经 PyO3 扩展 `chanlun_rs` 提供 Python 接口，不依赖易碎的第三方库）、HTML 模板、报告生成与渲染验证脚本，把流程固化为可复用的确定步骤。

**核心原则**：数据与结论必须可追溯（来源+时点）；缠论结构由脚本计算，不靠肉眼；结论文字由 agent 依据结构结果研判后填入，脚本负责计算与排版。

## 何时使用

- 用户要求对某 A 股标的做缠论/结构分析，或生成相关报告/研报页面。
- 用户提到分型、笔、中枢、背驰、一买/二买/三买、一卖等缠论术语并希望落到具体标的。
- 不适用于：纯基本面/估值分析（用 workbuddy-finance-skill 的个股研究 reference）。
- 港美股 / 全球指数：`market_data.py` 已支持取数、缠论引擎同样可跑；但研报版式与红涨绿跌配色按 A 股习惯设计，用于港美股时须在 narrative 中说明配色口径。

## 前置依赖

1. **统一数据层 `scripts/market_data.py`**（首选取数）：仅依赖 `requests`，接口移植自 [a-stock-data](https://github.com/simonlin1212/a-stock-data)（A 股腾讯/同花顺 K 线、腾讯行情）与 [global-stock-data](https://github.com/simonlin1212/global-stock-data)（港美股/全球 Yahoo/新浪/腾讯/同花顺 K 线、行情），按市场自动路由并多源降级；用法与来源矩阵见 `references/data_sources.md`。
2. **金融数据 MCP**（核对与兜底）：`tdx-connector`（tdx_lookup_stock 核对代码；`market_data.py` 不可用时用 tdx_kline 兜底）与 `westock-mcp`（data_search / data_profile 做标的核对与公司概况）。这两个连接器在会话中应已连接。
3. **Python 环境**：pandas（报告脚本用）+ requests（数据层）+ 引擎扩展 `chanlun_rs`（Rust 引擎的 Python 接口）。安装：在 chanlun-toolkit 仓库执行 `pip install ./crates/chanlun-py`（需 Rust 工具链），或 `pip install chanlun_rs-4.2.0-*.whl`（Release 附件）。无需 czsc（新版已拆分 `czsc.signals`，官方脚本不可依赖）。若 import 失败，`chan_engine.py` 会给出安装提示。
4. **node**（JS 语法自检）、**playwright-cli**（渲染验证）；缺失时分别降级为人工核验 / 跳过截图，但需在回复中说明。

## 工作流（按顺序执行）

### Step 1 — 加载金融总入口与分析方法论

先加载 `workbuddy-finance-skill`（金融场景硬约束），再读取其 `references/price-action-tools.md`。遵守其中的红线：禁止编造数据、强制免责声明、数据可追溯。本技能的报告模板已内置中文免责声明，不得删改。

### Step 2 — 核对标的身份

用 `tdx_lookup_stock(query=名称)` 确认代码与 setcode；必要时用 `westock-mcp data_search` 交叉确认。不要凭记忆写代码。同时用 `westock-mcp data_profile` 取公司概况（名称、上市日期、发行价、主营业务）——用于报告头部 META 和风险提示。

### Step 3 — 拉取 K 线数据（统一数据源 `market_data.py`，四级别）

用本技能自带的数据层取数（**默认走这里**，不要手工拼接口）。**默认按 5 分钟、30 分钟、日线、周线四个级别取数**（短线 / 中线 / 长线联立；用户只要求单一级别时只取对应周期即可）：

```bash
# 1) 周线（长线）：前复权 qfq，200 根（约 4 年；由日线按周五聚合）
python3 <skill>/scripts/market_data.py <代码> --period week --limit 200 \
  --out <标的>_weekly.csv --meta <标的>_weekly.meta.json
# 2) 日线（中线）：前复权 qfq，300 根
python3 <skill>/scripts/market_data.py <代码> --period day --limit 300 \
  --out <标的>_daily.csv --meta <标的>_daily.meta.json
# 3) 30 分钟（短线）：不复权，320 根（腾讯分钟接口单次上限 320）
python3 <skill>/scripts/market_data.py <代码> --period m30 --limit 320 \
  --out <标的>_30min.csv --meta <标的>_30min.meta.json
# 4) 5 分钟（超短线）：不复权，320 根
python3 <skill>/scripts/market_data.py <代码> --period m5 --limit 320 \
  --out <标的>_5min.csv --meta <标的>_5min.meta.json

# 实时行情 / 指定数据源 / 指定区间
python3 <skill>/scripts/market_data.py <代码> --quote
python3 <skill>/scripts/market_data.py <代码> --period day --source ths --start 2026-01-01
```

- 代码写法：A 股 `688825` / `sh688825` / `688825.SH` / 北交所 `920982`；港股 `00700.HK`；美股 `AAPL`；全球 `7203.T`、`^GSPC`。自动识别，也可 `--market a|hk|us|global`。
- 输出 CSV：`date,open,high,low,close,volume,amount`（`chan_engine.py` 可直接读取；`volume` 统一为股，`amount` 为元/当地货币；日线 `date=YYYY-MM-DD`，分钟线 `YYYY-MM-DD HH:MM`）。
- 元数据 JSON（`--meta`）：记录实际命中 `source` / `source_url` / `adjust`、`warnings` 与 `fallbacks`（降级原因），**报告中的数据来源与口径必须以此为准**。
- 数据源降级链：A 股 腾讯→同花顺（北交所自动走同花顺）；港股/美股/全球 Yahoo→腾讯→同花顺（美股再加新浪兜底）；复权口径不支持时自动降级并写入 `warnings`（以返回的 `adjust` 为准）。详见 `references/data_sources.md`。
- 若数据层在本机全部失败，可用 `tdx_kline`（日线 `period="4"`、`tqFlag="1"`、`wantNum=300`、`setcode` 沪 1/深 0/北 2；30 分钟 `period="2"`、15 分钟 `"1"`、60 分钟 `"3"`）兜底，把 `Rows` 转成同名列的 CSV（按时间升序）。
- 另可用 `westock-mcp` 的 `data_quote` 等做价格交叉核对；报告中的来源标注以实际使用的数据层 `source` 为准。

### Step 4 — 运行缠论引擎（对四个级别分别运行）

```bash
python3 <skill>/scripts/chan_engine.py <weekly.csv> --label "<名称>(<代码>) 周线"    --json <weekly_analysis.json>
python3 <skill>/scripts/chan_engine.py <daily.csv>  --label "<名称>(<代码>) 日线"    --json <daily_analysis.json>
python3 <skill>/scripts/chan_engine.py <30min.csv>  --label "<名称>(<代码>) 30分钟"  --json <30min_analysis.json>
python3 <skill>/scripts/chan_engine.py <5min.csv>   --label "<名称>(<代码>) 5分钟"   --json <5min_analysis.json>
```

引擎（v4.2.0 = Rust 核心（v4.0.0 原文口径；v4.0.1 修正线段划分、v4.1.0 修正严格笔间隔与趋势背驰创新极值约束、v4.2.0 修正 `last_div` 语义与零柱面积背驰误报），**所有规则以《教你炒股票》108 课原文为依据或由原文定义推出**，逐条溯源见仓库 `docs/chan_original_basis.md`）输出：合并 K 线数、分型数、**严格笔**序列（第 62/65/77 课：合并后 K 线间隔≥4 根（第 62 课先做包含处理）、顶底交替、同向更极端则延伸端点、端点为区间真实极值）、**中枢**（第 17/18/20 课：三笔重叠成枢，后续笔与 [ZD,ZG] 重叠则延伸，附 GG/DD）、**笔力度指标**（第 24 课：同向 MACD 柱面积/柱峰/幅度/跨度）、**背驰**（第 24/37/43 课：面积比 + 柱峰比，阈值 0.9）、**形态学买卖点**（第 17/18/20/21 课：一类=创新极值且背驰；二类=一类后回撤不破前极值；三类=离开中枢后回抽不回中枢，每中枢仅一次），以及 `last_div`（末段下跌笔 vs 前一跌笔的背驰对照）与 `div`（末笔 vs 前一同向笔）。

v4.0.0 原文口径字段（v4.0.1 修正线段划分、v4.1.0 修正严格笔与背驰判定、v4.2.0 修正 `last_div` 语义并新增 `comparable`，字段不变；叙事可直接引用，口径见 `references/chan_rules.md`）：
- **线段 `segs[]`**（第 65/67/71/78 课）：≥3 笔且前三笔有重叠；特征序列按一般 K 线包含关系非包含处理；`basis=fx`（第一种情况：无缺口，已确认）、`fx_gap`（第二种情况：有缺口，须反向特征序列出现分型——`confirmed=false` 即待确认）、`tail`（尾部尚未出现符合两种情况的分型，未确认）。
- **走势类型 `trend`**（第 17/18/20 课）：`kind=uptrend`（≥2 中枢依次向上且互不重叠）/ `downtrend`（依次向下且互不重叠）/ `consolidation`（仅 1 中枢=盘整、中枢重叠=扩展、方向不一致）；`legs`（相邻中枢 `up/down/overlap` + `gap_pct`）、`last_zs_pos`（收盘相对最近中枢 `above/inside/below`）与 `last_zs_pct`。
- **失效位与状态**（由原文定义推出）：`stop_price`（一类=信号极值，二类=一类极值，三类买=中枢 ZG、三类卖=中枢 ZD）、`status`（`valid`/`invalidated`）、`invalidated_dt`。叙事中「已失效」必须以 `status=invalidated` 为据，引用失效位与失效时间。
- 引擎**不包含** RSI、成交量指标、多指标确认 `checks`、信号收益统计 `signal_stats`（原文未使用，v4.0.0 已移除）；不要引用这些字段。

阅读 stdout 摘要，据此做 Step 5 的研判。**结构计算全部由引擎完成，不要手工改笔/中枢**。v2.1 相对旧版的关键变化：
- 包含处理方向判定修正后极值不再丢失，笔数与中枢边界会变（如长鑫科技日线由 8 笔修正为 10 笔、补回 08-17 的 61.80 高点）；
- 三类买卖点改为**每个中枢仅在"离开后的首次回抽"判定一次**（触发点固定为中枢结束笔的下一笔），不再对同一中枢的后续回抽重复触发；`bsp` 中若出现多中枢各自的三买/三卖属正常（数量 ≤ 中枢数）。

### Step 5 — 交叉验证（多系统投票）

按 `workbuddy-finance-skill` 的指引，用其 `scripts/run_signal.py` 跑 `candlestick` 与 `basic` 两个引擎做交叉验证（同样喂 CSV）：
```bash
python3 <finance-skill>/scripts/run_signal.py --engine candlestick --input <csv> --code <code> --pretty
python3 <finance-skill>/scripts/run_signal.py --engine basic --input <csv> --code <code> --pretty
```
`chan` 引擎因 czsc 版本问题不可用，跳过即可（本技能引擎已覆盖其功能）。

### Step 6 — 填写研判 JSON 并生成四级别报告

依据 Step 4/5 的四级别结构结果，按 `references/narrative_schema.md` 填写 `narrative.json`（核心观点、KPI、短线 / 中线 / 长线三卡、四级别联立矩阵的「推演含义」列、联立推演、情景推演、各周期导读与数据说明、多级别背驰对照表、买卖点状态、关键价位、风险提示）。这是唯一需要 agent 判断的环节，务必让每个结论都能对应到结构数据与字段。

```bash
python3 <skill>/scripts/build_report.py \
  --level week:周线:<weekly.csv>:<weekly_analysis.json> \
  --level day:日线:<daily.csv>:<daily_analysis.json> \
  --level m30:30分钟:<30min.csv>:<30min_analysis.json> \
  --level m5:5分钟:<5min.csv>:<5min_analysis.json> \
  --narrative <narrative.json> \
  --template <skill>/templates/report_template.html --out <输出.html>
```
- `--level KEY:NAME:CSV:JSON` 可重复，KEY ∈ `week|day|m30|m5`；按 周线 → 日线 → 30 分钟 → 5 分钟 固定顺序排版，章节编号自动顺延；只传部分级别时其余章节自动移除。
- 旧的两级别调用（`--csv/--analysis` + `--csv30/--analysis30`）仍兼容，等价于只有 `day`、`m30` 两个级别。
- 数据口径：分钟线为不复权、周/日线为前复权；除息日等跨级别价格缺口在 `meta`、各级 `note_*` 与 `risk_items` 中说明。

**专业研报版式与自动图表标注（模板与 build_report.py 自动完成，无需手工干预）**：
- 版式：深蓝报头 → 核心观点摘要卡 → KPI 指标带 → 01 多级别结构快照（四行自动汇总）→ 02 多级别联立研判（短线 / 中线 / 长线三卡 + 四级别联立矩阵 + 联立推演）→ 03 情景推演 → 04~07 周线 / 日线 / 30 分钟 / 5 分钟（导读 + K 线图 + MACD + 引擎买卖点表 + 笔序列表）→ 多级别背驰与买卖点研判 → 关键价位与条件化框架 → 风险提示 → 免责声明；
- 结构快照表、矩阵的结构列、各级别买卖点状态表与笔序列表均由 `build_report.py` 从引擎输出自动生成（v4.01 原文口径：basis、confirmed、status、stop_price、invalidated_dt）；矩阵「推演含义」列取 narrative 的 `cell_week / cell_day / cell_m30 / cell_m5`；
- 四级别配色：周线 青色 `#0f766e`、日线 蓝色 `#1a5fb4`、30 分钟 紫色 `#8e44ad`、5 分钟 琥珀 `#b45309`（红涨绿跌不变）；每章图例已标注，narrative 文字可呼应；
- 图表标注：中枢区间底色 + 「中枢N」角标（数值见表格与叙事）、ZG/ZD 水平虚线、笔折线、顶底分型点、**买卖点标记**（买红 / 卖绿，valid 实心带标签，invalidated 空心淡化）；
- 研判写法：大级别定方向、小级别找买卖点——短线 = 5 分钟 + 30 分钟，中线 = 日线，长线 = 周线；`resonance` 写四级别联立结论，`scenario_rows` 写强势 / 基准 / 弱势 / 长线转势等条件化路径（均为技术结构推演，非操作指令）。

脚本会自动执行 JS 语法自检（node --check）并提示未替换占位符；若报语法错误，按提示修正 narrative 中的字符串（尤其是跨行/引号）后重跑。

（分钟线取数统一由 `market_data.py --period m5|m15|m30|m60` 完成；不再使用东方财富公开接口兜底。）

### Step 7 — 渲染验证

```bash
python3 <skill>/scripts/verify_render.py <输出.html> --screenshot <check.png>
```
脚本起本地 HTTP 服务（playwright 阻止 file://），用 playwright 打开，检查 canvas 数量（四级别报告应为 8 = 4 级别 × K 线 + MACD；单/双级别 ≥2）、控制台错误并截图。canvas 不足说明图表未渲染，需回到 Step 6 排查。

### Step 8 — 交付

用 `present_files` 打开 HTML 报告。回复中给出核心结论（判断、结构、背驰、关键价位、风险），并在末尾保留模板中的免责声明口径。工作区保留四级别 CSV / meta（`_weekly/_daily/_30min/_5min`）与各 analysis JSON 以便复跑（数据来源标注取自 meta 的 `source`）。

## 关键判读规则

见 `references/chan_rules.md`：背驰面积对比、买卖点状态判定、中枢下移/抬升的趋势含义、次新股等局限场景。这些规则决定 narrative 怎么写，务必先读。

## 目录结构

```
a-share-chan-report/
├── SKILL.md                      # 本文件：工作流
├── scripts/
│   ├── market_data.py            # 统一行情采集：A股/港股/美股/全球指数（腾讯/同花顺/Yahoo/新浪多源降级，输出 CSV+元数据）
│   ├── chan_engine.py            # 缠论引擎 v4 的 Python 接口封装（Rust chanlun-core / chanlun_rs；严格笔+中枢延伸+双指标背驰+BSP，输出 JSON）
│   ├── build_report.py           # 多级别（week/day/m30/m5）套模板生成 HTML + JS 自检
│   └── verify_render.py          # 起服务 + playwright 渲染验证
├── templates/
│   └── report_template.html      # 四级别 ECharts 研报模板（占位符）
└── references/
    ├── data_sources.md           # 统一数据源：接口来源、市场路由/降级链、复权与成交量口径
    ├── narrative_schema.md       # narrative.json 字段说明
    └── chan_rules.md             # 缠论判读规则与避坑
```
