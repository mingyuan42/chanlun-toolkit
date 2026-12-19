---
name: a-share-chan-report
description: 对 A 股个股做缠论结构分析并生成带交互图表的 HTML 研报。当用户提出"缠论分析某股票走势""用缠论看XX""生成缠论报告""分型/笔/中枢/背驰/买卖点分析"等需求时使用本技能。涵盖标的核对→K线取数→缠论结构计算（分型/笔/中枢/背驰）→交叉验证→ECharts研报生成→JS语法自检→浏览器渲染验证的完整闭环。适用于 A 股沪深京个股、指数。
agent_created: true
---

# A 股缠论走势分析报告

## Overview

将"给定一只 A 股标的，产出一份专业缠论 HTML 研报"的流程标准化。缠论分析涉及分型→笔→中枢→背驰的结构化计算，以及 K 线+中枢标注+MACD 的图表呈现，手工重复成本高且易错。本技能提供自包含的缠论引擎（Rust 核心 `chanlun-core`，经 PyO3 扩展 `chanlun_rs` 提供 Python 接口，不依赖易碎的第三方库）、HTML 模板、报告生成与渲染验证脚本，把流程固化为可复用的确定步骤。

**核心原则**：数据与结论必须可追溯（来源+时点）；缠论结构由脚本计算，不靠肉眼；结论文字由 agent 依据结构结果研判后填入，脚本负责计算与排版。

## 何时使用

- 用户要求对某 A 股标的做缠论/结构分析，或生成相关报告/研报页面。
- 用户提到分型、笔、中枢、背驰、一买/二买/三买、一卖等缠论术语并希望落到具体标的。
- 不适用于：纯基本面/估值分析（用 workbuddy-finance-skill 的个股研究 reference）、美股/港股（缠论引擎可跑但数据源与展示需另行适配）。

## 前置依赖

1. **金融数据 MCP**（必需）：优先 `tdx-connector`（tdx_lookup_stock / tdx_kline）取数；`westock-mcp`（data_search / data_profile）做标的核对与背景补充。这两个连接器在会话中应已连接。
2. **Python 环境**：pandas（报告脚本用）+ 引擎扩展 `chanlun_rs`（Rust 引擎的 Python 接口）。安装：在 chanlun-toolkit 仓库执行 `pip install ./crates/chanlun-py`（需 Rust 工具链），或 `pip install chanlun_rs-4.0.0-*.whl`（Release 附件）。无需 czsc（新版已拆分 `czsc.signals`，官方脚本不可依赖）。若 import 失败，`chan_engine.py` 会给出安装提示。
3. **node**（JS 语法自检）、**playwright-cli**（渲染验证）；缺失时分别降级为人工核验 / 跳过截图，但需在回复中说明。

## 工作流（按顺序执行）

### Step 1 — 加载金融总入口与分析方法论

先加载 `workbuddy-finance-skill`（金融场景硬约束），再读取其 `references/price-action-tools.md`。遵守其中的红线：禁止编造数据、强制免责声明、数据可追溯。本技能的报告模板已内置中文免责声明，不得删改。

### Step 2 — 核对标的身份

用 `tdx_lookup_stock(query=名称)` 确认代码与 setcode；必要时用 `westock-mcp data_search` 交叉确认。不要凭记忆写代码。同时用 `westock-mcp data_profile` 取公司概况（名称、上市日期、发行价、主营业务）——用于报告头部 META 和风险提示。

### Step 3 — 拉取 K 线数据

用 `tdx_kline` 取日线：`period="4"`，`tqFlag="1"`（前复权），`wantNum=300`（新股按实际可得根数），`setcode` 按市场（沪市 1 / 深市 0 / 北交所 2）。必要时另取周线 `period="5"` 辅助判断大级别背景。

将返回的 `Rows` 转换为 CSV，列：`date,open,high,low,close,volume`（volume 用 Rows.Volume，按时间升序）。保存到工作区，例如 `<标的>_daily.csv`。

### Step 4 — 运行缠论引擎

```bash
python3 <skill>/scripts/chan_engine.py <csv> --label "<名称>(<代码>)" --json <analysis.json>
```

引擎（v4.0.0 = Rust 核心，**所有规则以《教你炒股票》108 课原文为依据或由原文定义推出**，逐条溯源见仓库 `docs/chan_original_basis.md`）输出：合并 K 线数、分型数、**严格笔**序列（第 62/65/77 课：端点原始 K 线间隔≥4 根、顶底交替、同向更极端则延伸端点、端点为区间真实极值）、**中枢**（第 17/18/20 课：三笔重叠成枢，后续笔与 [ZD,ZG] 重叠则延伸，附 GG/DD）、**笔力度指标**（第 24 课：同向 MACD 柱面积/柱峰/幅度/跨度）、**背驰**（第 24/37/43 课：面积比 + 柱峰比，阈值 0.9）、**形态学买卖点**（第 17/18/20/21 课：一类=创新极值且背驰；二类=一类后回撤不破前极值；三类=离开中枢后回抽不回中枢，每中枢仅一次），以及 `last_div`（末段下跌笔 vs 前一跌笔的背驰对照）与 `div`（末笔 vs 前一同向笔）。

v4.0.0 原文口径字段（叙事可直接引用，口径见 `references/chan_rules.md`）：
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

### Step 6 — 填写研判 JSON 并生成报告

依据 Step 4/5 的结构结果，按 `references/narrative_schema.md` 填写 `narrative.json`（结论、KPI、关键价位、买卖点状态、风险提示等文字）。这是唯一需要 agent 判断的环节，务必让每个结论都能对应到结构数据。

**多周期（可选）**：若用户要求增加某5分钟/30分钟/60分钟等次级别，按相同方式取数并跑引擎（30分钟用 `tdx_kline period="2"`，15分钟 `"1"`，60分钟 `"3"`）。注意：分钟线数据量大可能超出工具返回上限而落盘到缓存——若缓存路径禁止脚本访问，降级用东方财富公开 API（见下方备注）取同周期前复权数据。跑完引擎得到第二组 `<analysis30.json>`，生成时传入：

```bash
python3 <skill>/scripts/build_report.py \
  --csv <csv> --analysis <analysis.json> \
  --csv30 <csv30.csv> --analysis30 <analysis30.json> \
  --narrative <narrative.json> \
  --template <skill>/assets/report_template.html --out <输出.html>
```
narrative 中补充 `m30_summary`/`m30_divergence`/`m30_resonance` 三个字段（见 schema）。不传 30 分钟参数时，报告自动不含该区块。

**专业研报版式与自动图表标注（模板与 build_report.py 自动完成，无需手工干预）**：
- 版式：深蓝报头（研究品牌 / 报告类型 / 标题 / 元信息）→ 核心观点摘要卡 → KPI 指标带 → 编号章节（01 结构快照 / 02 日 K 线图表 / 03 结构拆解 / 04 背驰与买卖点研判 / 05 关键价位与条件化框架 / 06 30 分钟次级别）→ 风险提示 → 免责声明；含响应式与打印样式；
- 结构快照表与 30 分钟买卖点状态表由 `build_report.py` 从引擎 `segs / trend / bsp` 自动生成（v4 原文口径：basis、confirmed、status、stop_price、invalidated_dt），无需在 narrative 重复；笔序列表同样自动生成；
- 双级别缠论结构标注：中枢区间底色 + 角标「中枢N」、ZG/ZD 水平虚线、笔折线与顶底分型点（日线附价格标签，30 分钟仅标记以减噪）、**买卖点标记**（买红 / 卖绿，valid 实心带标签，invalidated 空心淡化）；
- 默认日线用**蓝色**系、30 分钟用**紫色**系以区分级别；加级别时应在 narrative 文字里呼应这个配色（如 m30_summary 中说明紫色为 30 分钟级别）。

脚本会自动执行 JS 语法自检（node --check）；若报语法错误，按提示修正 narrative 中的字符串（尤其是跨行/引号）后重跑。

> 分钟线降级取数（东方财富，前复权 klt=30）：
> `https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=1.<代码>&fields1=f1,f2,f3,f4,f5&fields2=f51,f52,f53,f54,f55,f56,f57&klt=30&fqt=1&end=20500101&lmt=500`
> 返回 klines 每项逗号分隔：f51 时间, f52 开, f53 收, f54 高, f55 低, f56 量。转成 CSV 列 `date,open,high,low,close,volume`。报告中须标注该数据源。

### Step 7 — 渲染验证

```bash
python3 <skill>/scripts/verify_render.py <输出.html> --screenshot <check.png>
```
脚本起本地 HTTP 服务（playwright 阻止 file://），用 playwright 打开，检查 canvas 数量（应 ≥2）、控制台错误并截图。canvas 不足说明图表未渲染，需回到 Step 6 排查。

### Step 8 — 交付

用 `present_files` 打开 HTML 报告。回复中给出核心结论（判断、结构、背驰、关键价位、风险），并在末尾保留模板中的免责声明口径。工作区保留 `<标的>_daily.csv` 与分析脚本以便复跑。

## 关键判读规则

见 `references/chan_rules.md`：背驰面积对比、买卖点状态判定、中枢下移/抬升的趋势含义、次新股等局限场景。这些规则决定 narrative 怎么写，务必先读。

## 目录结构

```
a-share-chan-report/
├── SKILL.md                      # 本文件：工作流
├── scripts/
│   ├── chan_engine.py            # 缠论引擎 v4 的 Python 接口封装（Rust chanlun-core / chanlun_rs；严格笔+中枢延伸+双指标背驰+BSP，输出 JSON）
│   ├── build_report.py           # 套模板生成 HTML + JS 自检
│   └── verify_render.py          # 起服务 + playwright 渲染验证
├── assets/
│   └── report_template.html      # ECharts 研报模板（占位符）
└── references/
    ├── narrative_schema.md       # narrative.json 字段说明
    └── chan_rules.md             # 缠论判读规则与避坑
```
