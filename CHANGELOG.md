# Changelog

本项目遵循语义化版本；引擎版本号同时写入 Python `analyze()` 的 `engine_version` 字段。

## [Unreleased] — 2026-12-19

### 许可证变更
- 许可证由 MIT 改为 **MITNC-1.0（MIT + NO CLAUDE License，[原文](https://github.com/the-shop/mitnc)）**：保留 MIT 的全部授权（含商业使用），但排除 Anthropic, PBC 及其关联方、爬虫/训练/评测流水线，并保留对其的文本与数据挖掘权利。
- 元数据按该许可证建议方式同步：Cargo 各 crate 改用继承的 `license-file`（`workspace.package.license-file = "LICENSE"`，移除 `license` 字段）；`packages/chanlun-node/package.json` 用 `SEE LICENSE IN LICENSE` 并把 `LICENSE` 纳入 `files`；`crates/chanlun-py/pyproject.toml` 用 `license = "LicenseRef-MITNC-1.0"` + `license-files = ["LICENSE"]`（maturin 下限提到 1.9）；README 徽章与 License 段落同步。

## [v4.2.0] — 2026-12-19

**按原文继续审查并修复背驰对照语义与零柱面积误报两处缺陷。** 新增 `comparable` 字段（输出 schema 变化）；`last_div` 固定对照末段跌笔。黄金样本重生成（新增字段；30 分钟 `last_div` 指向末段跌笔），走势类型、中枢数量、买卖点标签不变。

### 引擎修复（v4.2.0）
- **`last_div` 固定对照末段下跌笔**：原实现向前搜索「相对所有更早跌笔创新低」的那一笔，价格远离历史低点后会停滞在陈旧历史低点（实测 09618HK 日线指向 03-04 而非最近 11-23），既无法反映正在形成的底背驰也与字段语义不符。现固定取最近两跌笔。
- **`comparable` 字段（背驰比值可比性）**：前段无有效同向 MACD 柱（area/peak 为 0）时，原 `nz(0)=1e-9` 会产生 1e10 级荒谬比值，或两段皆 0 时误报背驰。现 `LastDiv` 与 `Div` 新增 `comparable`：不可比时比值占位 0，`divergence`/`divergent` 强制为 false。
- **`detect_bsp` 一类买卖点同样修复**：两段均无有效同向 MACD 柱时，原实现 `0/1e-9=0` 会被判为「极度萎缩」而误报一买/一卖。现用同一 `div_ratio` 守卫，不可比时不生成一类买卖点。
- 新增回归测试：`last_div_uses_latest_down_bi`、`last_div_zero_prev_area_is_not_divergent`、`last_div_both_zero_area_is_not_divergent`、`div_zero_prev_area_is_not_divergent`、`bsp_1b_requires_comparable_area`、`bsp_1s_requires_comparable_area`。
- 黄金样本重生成（新增 `comparable` 字段；30 分钟样本 `last_div` 按新语义指向末段跌笔，日线样本末段跌笔本就是历史新低故数值不变）。
- 类型同步：`packages/chanlun-node/index.d.ts`、`tests/ts/types_check.ts`、`chan_rules.md`、`docs/chan_original_basis.md`、`summary_text` 文案。

**Skill 研报升级为四级别联立（5 分钟 / 30 分钟 / 日线 / 周线），新增短线 / 中线 / 长线趋势分析与条件化推演。** 本轮未再改动报告链路；引擎另见 `v4.1.0` 条目。

## [v4.1.0] — 2026-12-19

**按缠论原文继续审查并修正两处确定性缺陷：趋势背驰缺少「创新高/新低」前提（第 37 课）；严格笔间隔误按原始 K 线而非合并后 K 线度量（第 62/77 课）。** 黄金样本重新生成；走势类型、中枢数量与买卖点标签不变，笔端点发生位移。

### 引擎修复（v4.1.0）
- **趋势背驰必须创新极值**（第 37 课「上涨 c 一定要创新高、下跌 c 一定要创新低，否则最多按盘整背驰处理」）：`find_last_divergence` 与 `build_div` 把 `new_extreme` 设为 `divergence` / `divergent` 的必要条件；柱峰比、面积比仍照常输出供盘整背驰观察，不置位趋势背驰字段。
- **`divergence_rate` 参数化统一**：`find_last_divergence` / `build_div` 原先硬编码 `0.9`，现改为与 `detect_bsp` 一样统一取自 `Params.divergence_rate`。
- **严格笔间隔改按合并后 K 线**（第 62 课「先做包含处理……处理成没有包含关系的图形」、第 77 课「顶和底之间至少有一个 K 线不属于顶分型与底分型」）：`build_bi` 的 `sep` 由 `raw_index` 改为 `k_idx`。原先包含压缩会高估间隔，把顶底共用分型 K 线的伪笔放进来。
- 新增回归测试：`divergence_37_requires_new_extreme`（含上涨对称与正向对照）、`divergence_rate_is_configurable`、`strict_bi_gap_is_measured_on_merged_kline`、`third_bsp_uses_leave_bi_and_pullback_bi`（后者确认三买/三卖 `end_k`/`end_k+1` 索引口径正确，非缺陷）。
- 黄金样本重生成：`examples/cxkj_daily.expected.json` 笔数 10→8，`examples/cxkj_30min.expected.json` 笔数 22→20；两者 `trend.kind`、中枢数、买卖点标签、背驰结论均不变。
- 文档：`docs/chan_original_basis.md` 第 3/6/11 节同步；`README.md`、`SKILL.md`、`chan_rules.md`、`chan_engine.py` 与四端 README 的版本号与口径描述同步。
- 版本号：`ENGINE_VERSION = v4.1.0`；Cargo workspace / core / npm 包 / 测试 / 黄金样本同步。

### 报告模板与生成脚本
- `report_template.html` 重构为多级别版式：核心观点 → KPI（长线 / 中线 / 短线 / 超短线 / 分水岭）→ 01 多级别结构快照（四行自动汇总）→ 02 多级别联立研判（短线 / 中线 / 长线三卡 + 四级别联立矩阵 + 联立推演）→ 03 情景推演 → 04~07 周线（青）/ 日线（蓝）/ 30 分钟（紫）/ 5 分钟（琥珀）四章（导读 + K 线图 + MACD + 引擎买卖点表 + 笔序列表）→ 08 多级别背驰与买卖点 → 09 关键价位与条件化框架 → 风险提示 → 免责声明
- `build_report.py` 支持 `--level KEY:NAME:CSV:JSON`（可重复，KEY ∈ `week|day|m30|m5`，按周线→日线→30 分钟→5 分钟固定排序、章节自动编号）；只传部分级别时其余章节自动移除；旧的 `--csv/--analysis/--csv30/--analysis30` 两级别用法保持兼容（旧叙事字段 `chart_note` / `m30_summary` / `m30_divergence` 作兜底）
- 自动生成：四级别结构快照表、联立矩阵（结构列 + 叙事 `cell_<key>` 推演列）、各级别 bsp 状态表 / 笔序列表；K 线图日期键自动去歧义（跨年周线用 `YYYY-MM-DD`）
- 图表优化：多级别独立挂载（每级别 K 线 + MACD 共 8 画布、组内联动缩放）；中枢标注改为区间底色 + 「中枢N」角标 + 无标签 ZG/ZD 虚线（消除右侧标签堆叠）；关闭分型价格文字以减噪；买卖点 valid 实心带标签 / invalidated 空心淡化
- `narrative_schema.md` 与 `SKILL.md`（Step 3/4/6/7/8）更新为四级别流程与字段说明

### 实测（贵州茅台 600519，2026-12-18 收盘）
- 四级别取数（腾讯）：周线 200 根（2023-02-03~2026-12-18，前复权）、日线 300 根（2025-09-22~，前复权）、30 分钟 320 根（2026-10-26~，不复权）、5 分钟 320 根（2026-12-10~，不复权）
- 结构：周线 2 中枢 downtrend（收盘高于末中枢中轴 +10.45%，一卖 1552.81 / 二卖 1460.44 valid，三卖 1408.49 invalidated）；日线 3 中枢 consolidation（+17.87%，12-15 顶背驰 0.06/0.11 → 一卖待确认）；30 分钟 uptrend（3 中枢上移，中枢内 −0.35%，12-18 1487.15 底背驰 0.55/0.58 → 一买待确认）；5 分钟 consolidation（4 中枢下移，一卖/二卖 1524.00 压制，12-18 下探不背驰 0.94/1.98）
- 研报：`run_600519_4l/贵州茅台600519_四级别缠论研报.html`，JS 自检通过；Python Playwright 渲染 8 画布、0 错误、无横向溢出

### WorkBuddy 技能市场（开放平台）打包兼容
- `SKILL.md` frontmatter 补齐开放平台必填字段：`display_name` / `display_name_en` / `description_zh` / `description_en` / `examples_zh` / `examples_en` / `version` / `author`（保留 `agent_created`）
- 模板目录由 `assets/` 改为开放平台规范子资源目录 `templates/`，同步更新 `SKILL.md` 与 `README.md` 引用
- 打包脚本 `scripts/pack-skill.sh` 生成干净 zip（只含 `SKILL.md`、`scripts/*.py`、`templates/`、`references/`，排除 `__pycache__` / `.pyc`），顶层目录为 `a-share-chan-report/`

## [v4.0.1] — 2026-12-19

**引擎修正线段划分两处原文实现偏差（第 65/71 课）；Skill 新增统一行情数据层 `market_data.py`（移植 a-stock-data / global-stock-data 接口）。** 黄金样本（长鑫科技日线/30 分钟）输出不变；贵州茅台 30 分钟线段由 1 段伪 `tail` 修正为 3 段。

### 引擎修复（v4.0.1）
- **起点三笔无重叠不再截断**（第 65 课）：`build_segments` 在数据起点三笔无重叠（起点落在原线段中途）时后移起点重新寻找可成段的三笔，不再直接跳出并输出不足三笔的伪 `tail`；`tail` 至少三笔（极端点在首笔时不输出）
- **特征序列首对元素包含方向取反**（第 71 课「特征序列的元素的方向，和其对应的段的方向是刚好相反的」）：`standard_feature` 首对元素包含时以 `!seg_up`（向上段向下合并 / 向下段向上合并）为初始合并方向；`reverse_feature_confirmed` 同步以 `!rev_up`（第 78 课严格包含处理）
- 影响：贵州茅台 30 分钟输出由「1 段 down 笔0~0 tail」修正为 3 段（up 笔1~5 fx、down 笔6~14 fx、up 笔15~25 fx_gap 待确认）；黄金样本不变
- 新增/强化 `segment_rules_original_text` 单测（起点后移、不足三笔不出段、首对特征元素包含方向）；`docs/chan_original_basis.md` 同步
- 版本号：`ENGINE_VERSION = v4.0.1`；`Cargo.toml` / npm 包 / 测试 / 文档同步

### Skill 新增：统一行情数据层（`market_data.py`）

### 新增
- `skill/a-share-chan-report/scripts/market_data.py`
  - `fetch_kline(symbol, period, adjust, start, end, limit, source, market)` / `fetch_quote(symbol, market)` / `write_csv()` / `format_summary()`；CLI `market_data.py <标的> [--market auto|a|hk|us|global] [--period day|week|month|m1|m5|m15|m30|m60] [--adjust qfq|hfq|none] [--start/--end/--limit/--source/--out/--meta/--quote/--json]`
  - 标的规范化：A 股 `600519` / `sh600519` / `600519.SH` / 北交所 `920982` / 指数 `000001.XSHG`；港股 `00700.HK`；美股 `AAPL` / `usAAPL` / `AAPL.US`；全球指数 `^GSPC` / `^HSI` / `^TWII` 等；前缀与后缀矛盾直接报错
  - 数据源链：A 股 腾讯 → 同花顺；港股 Yahoo → 腾讯 → 同花顺；美股 Yahoo → 腾讯 → 同花顺 → 新浪（仅最后备胎）；全球指数 Yahoo → 腾讯 → 同花顺 → 新浪；`--source` 可指定单一源
  - 口径归一：成交量统一为**股**（腾讯 A 股非 688/689 手×100）；日/周/月默认前复权、分钟默认不复权；周/月线不足时由日线按周一起点/月初合成；复权或周期不支持时自动降级并在 `warnings` 记录，`meta.adjust_used` 为实际口径
  - 输出 CSV 列 `date,open,high,low,close,volume,amount`（引擎直接消费）+ 元数据 JSON（`source/source_url/count/start/end/adjust_used/warnings/fallbacks`）
  - 港美股报价 `--quote`：腾讯/新浪实时快照
- `skill/a-share-chan-report/references/data_sources.md`：标的写法、市场/周期/复权矩阵、各源解析关键规则、口径说明与已知限制
- `tests/test_skill_market_data.py`：9 个离线单测（标的解析、周期/复权归一、整理与周月合成、降级链与 warnings、CSV 输出），接入 `tests/run_tests.sh` 第 3 阶段
- `tests/run_tests.sh`、`SKILL.md`（Step 3 改为 `market_data.py` 统一取数，`tdx_kline` 降为人工兜底）、`README.md` 同步

## [v4.0.0] — 2026-12-19

**口径回归缠论原文：所有实现以《教你炒股票》108 课原文为依据或由原文定义推出（逐条溯源见 [`docs/chan_original_basis.md`](./docs/chan_original_basis.md)）。移除 v3.2.0 中无原文依据的指标与统计，按原文重做线段、走势类型、买卖点失效位与状态。**

### 移除（无原文依据）
- `bis[].metrics.rsi` / `metrics.vol` / `metrics.vol_avg`、`Analysis.rsi`、WASM `rsi_series`、`pub fn rsi`（108 课原文未使用 RSI；原文仅以 MACD 辅助背驰，第 24 课）
- `bsp[].checks{macd,rsi,vol,score}` 多指标确认框架（背驰本身已由第 24/37/43 课的 MACD 面积定义）
- `bsp[].mfe_pct` / `bars_after`（交易绩效统计，非缠论结构概念）
- `Analysis.signal_stats`（`SignalStats` / `HorizonStat` 前向 3/5/10/20 根胜率/收益统计）

### 重做（按原文）
- **线段 `segs[]`**（第 65/67/71/78 课）：
  - 成段前提：≥3 笔（奇数）且**前三笔必须有重叠**（第 65 课）
  - 特征序列：取与线段方向相反的笔，按**一般 K 线包含关系（双向包含）**做非包含处理（第 67 课「如同一般 K 线图中找分型的方法……也可以对此进行非包含处理」），方向由前两根标准元素判定
  - 第一种情况（无缺口）→ `basis="fx"`, `confirmed=true`；第二种情况（有缺口）→ 须**从极值开始的相反方向特征序列出现分型**（同样严格包含处理）才确认 → `basis="fx_gap"`, `confirmed=true`；数据尚不足 → `basis="fx_gap"`, `confirmed=false` 并停止后续划分（第 67/78 课当下性）；原方向先创新极值则候选不成立继续寻找
  - 尾部无满足两种情况的分型 → `basis="tail"`, `confirmed=false`，终点取方向上最极端同向笔终点
- **走势类型 `trend.kind`**（第 17/18/20 课）：仅 1 个中枢 = 盘整；≥2 个中枢且**相邻中枢互不重叠、依次同向**（后 `ZD > 前 ZG` 为 up；后 `ZG < 前 ZD` 为 down）为 `uptrend`/`downtrend`；其余（重叠=中枢扩展、方向不一致）为 `consolidation`
- **买卖点失效位与状态**（由第 17/20/21 课定义推出）：`stop_price` 一类买/卖=信号极值；二类买/卖=一类极值（二类以「不破一类极值」为前提）；三类买=中枢 ZG / 三类卖=中枢 ZD（第 20 课定理）；`invalidated` 由后续 K 线跌破/升破触发并记 `invalidated_dt`

### 测试与文档
- `chanlun-core` 新增原文规则单测：`segment_rules_original_text`、`trend_follows_lesson_17_18`、`bsp_invalidation_follows_original_definitions`；`golden.rs` 改为断言 v4 不变量（`basis/confirmed` 规则、`trend.legs` 与 `kind` 一致、`stop_price>0`、`status` 与 `invalidated_dt` 一致）
- 四端测试（Python / Node / WASM / TS）断言已移除字段不存在、新增/重做字段满足原文不变量；黄金样本重生成
- 新增 `docs/chan_original_basis.md`（课号 → 原文 → 实现，含参数离散化说明）；README、各子包 README、Skill 文档同步

### 样本结果变化（长鑫科技 688825）
- 日线：`segs` 1 段 down 0~8 `tail` 未确认；`trend` `downtrend`；3 条买卖点 → 2 条（三卖 11-04 @44.14、一买 11-26 @32.17），均 `valid`
- 30 分钟：`segs` 1 段 down 0~8 `fx_gap` 待确认（反向特征序列尚未成底分型）；`trend` `consolidation`；6 条买卖点中 4 条 `invalidated`、2 条 `valid`（二买 12-14 @39.63 失效位 37.88、三买 12-17 @40.32 失效位 40.17）

## [v3.2.0] — 2026-12-19

**结构补全：参考 chan.py / chanlun-pro / czsc 与 GitHub 缠论生态，新增线段、走势定位、RSI 与量能、买卖点确认度/失效位/状态、信号历史统计。** 全部为**新增字段**，v3.1.0 的分型/笔/中枢/背驰/买卖点列表等既有字段逐字段不变（仅 `engine_version` 变为 `v3.2.0`）。

### 新增
- **线段 `segs[]`**（`Segment`）：特征序列分型法，参考 chan.py `SegListChan/EigenFX`（`exclude_included=True` 口径）：
  - 特征序列 = 与线段方向相反的笔，元素 `{high, low, bis[]}`；**仅当前元素包含新笔**（`e.high >= bi.high && e.low <= bi.low`）才合并，反向包含另起新元素
  - 顶/底分型按 chan.py `update_fx` 判据；up 段找顶分型、down 段找底分型，不成立即丢首元素重放；只接受与线段同向的笔为终点（`elem_peak_bi` 前一笔）
  - 无缺口 → `basis="fx"`, `confirmed = end_bi < n-1`；有缺口 → `basis="fx_gap"`, `confirmed=false`；尾部未成段 → `basis="tail"`（端点取方向上最极端笔）；成段 ≥3 笔（奇数），下一段从 `end_bi+1` 起、方向交替
- **走势定位 `trend`**（`Trend` / `TrendLeg`）：相邻中枢 `legs`（后中枢 `ZD > 前 ZG` → `up`，`ZG < 前 ZD` → `down`，否则 `overlap`，非重叠记 `gap_pct`）；`kind` = 末条 leg 为 `up` → `uptrend`、为 `down` → `downtrend`、否则 `consolidation`；`last_zs_pos`（收盘 `above/inside/below/none` 最近中枢）与 `last_zs_pct`（相对中轴偏离 %）
- **RSI 与量能**：`pub fn rsi(closes, period)`（Wilder 平滑，period 14，无涨跌=50）；`Analysis.rsi` = 末根 RSI；`bis[].metrics` 新增 `rsi`（上升笔取区间最大、下跌笔取区间最小）、`vol` / `vol_avg`（原始 K 线区间成交量合计/均值）；WASM 层追加 `rsi_series`（长度=bars，2 位小数）
- **买卖点多指标确认 `bsp[].checks`**（`Checks{macd,rsi,vol,score}`）：相对前一同向笔 `i-2`，`macd` 一/二/三类分别按背驰/开关判定，`rsi` 买 `cur>=prev`、卖 `cur<=prev`，`vol` `cur.vol_avg <= prev.vol_avg`，`score` 为三布尔之和
- **失效位与状态**：`Bsp.stop_price`（一/二类=信号价，三类买=中枢 ZG、三类卖=中枢 ZD）；自 `raw_index+1` 起逐根扫描，买点 `low < stop`、卖点 `high > stop` → `status="invalidated"` 并记 `invalidated_dt`；否则 `valid`。`mfe_pct`（至失效/末尾最大有利变动 %）、`bars_after`（信号后根数）
- **信号历史统计 `signal_stats`**（`SignalStats` / `HorizonStat`）：`total/buy/sell/invalidated/valid` + 固定视界 `[3,5,10,20]` 的 `samples/wins/win_rate/avg_return/max_return/min_return`（买 `close/price-1`、卖 `price/close-1`，不计成本）
- **摘要文本 `summary_text`**：新增 `[线段]` / `[走势] … [RSI14]` 行、线段列表段、买卖点失效位/状态/确认度/MFE 标注、「信号历史表现」段
- 绑定与测试：`index.d.ts` 全量类型（`Segment/Trend/TrendLeg/Checks/HorizonStat/SignalStats`）；`tests/test_python_api.py`、`test_node_api.mjs`、`test_wasm.mjs`、`types_check.ts`、`crates/chanlun-core/tests/golden.rs` 增加 v3.2 不变量断言；黄金样本重生成（仅新增字段，旧字段逐字段不变）
- 文档：README「输出 schema / 算法口径 / 样本结果 / 与开源实现的对照 / 版本演进」与各子包 README、Skill 文档同步至 v3.2.0

### 参考仓库与取舍
| 仓库 | 借鉴 | 未引入 |
|---|---|---|
| [Vespa314/chan.py](https://github.com/Vespa314/chan.py) | 线段 `SegListChan/EigenFX`（`exclude_included=True`、`elem_peak_bi`、`fx_gap`）、多指标背驰（RSI/量能）、`bi_fx_check` 类确认思想 | `bi_fx_check` 复合校验、区间套、多级别联立、逐步回放、交易引擎 |
| [yijixiuxin/chanlun-pro](https://github.com/yijixiuxin/chanlun-pro) | 信号状态可追踪（失效/有效）与历史表现评估思想 | 行情网关、推送、回放/回测框架、交易执行（核心闭源） |
| [waditu/czsc](https://github.com/waditu/czsc) | 信号函数 + 前向收益评估思路（→ `signal_stats`） | `CzscTrader` / `WeightBacktest` / 信号 DSL 体系 |
| 其他生态（`chanlun-engine-skill` 等） | 信号自带失效价位、操作判定状态 | — |

### 口径说明
- 线段为特征序列分型的简化移植：只做 `exclude_included=True` 单向前包含合并与 chan.py 分型判据，尾部未成段显式标注 `basis="tail"` 而非强行补全；30 分钟样本 `down 0~8` 确认为 `fx`（与手工推演一致），首版双向包含合并导致误判 `fx_gap` 的问题已修正。
- `invalidated` 是固定失效位的机械判定，不删除历史买卖点；`signal_stats` 为样本内前向统计（不计成本、无滑点），不构成回测框架。

### 已知限制
- 未实现：回测/交易框架、多级别联立（区间套）、信号函数体系、增量逐 Bar 计算（当前仍为整段批处理）。
- npm 公共发布仍待配置 `NPM_TOKEN`；预编译 wheel 仍为 `macOS arm64 / CPython 3.13`。

## [v3.1.0] — 2026-12-19

**三端同源：新增 WebAssembly 目标（在线站点由内置 JS 引擎迁移到 Rust/WASM）+ npm 包更名为 scoped 包并拆分 6 个平台子包。** `chanlun-core` 算法零改动，与 v3.0.0 两份黄金样本逐字段一致（仅 `engine_version` 变为 `v3.1.0`）。

### 新增
- `crates/chanlun-wasm`：wasm-bindgen（`--target web`）绑定。导出 `engine_version()`、`analyze_klines_json(klines_json, label)`；返回值为标准 `Analysis` JSON 全部字段 + **附加字段** `macd_series{dif,dea,hist}`（逐 bar，4 位小数）、`dates[]`、`closes[]`、`raw_count`（附加字段仅在 WASM 层拼接，核心 schema 与黄金样本不变；WASM 无文件系统，不暴露 CSV 路径入口）。
- `scripts/build-wasm.sh`：构建 WASM 包到 `packages/chanlun-wasm/pkg/`（`--sync-site` 同步到站点 `chanlun-studio/src/engine/wasm/`）。
- `tests/test_wasm.mjs`：Node 22 中直接以 BufferSource 实例化 WASM，与黄金样本逐字段比对 + `macd_series` 与 `macd.hist/hist5` 对齐校验 + 乱序/错误输入鲁棒性。CI 新增 `wasm` job（按 `Cargo.lock` 固定 wasm-bindgen-cli 版本）。
- `scripts/pack-npm.mjs`：读取 `package.json` 的 `napi.triples.additional` 作为平台清单（唯一来源），生成/对齐 `npm/<platformArchABI>/` 子包骨架（与 napi-rs 官方 `create-npm-dir` / `artifacts` 目录约定一致），同步主包 `optionalDependencies`，`npm pack` 产出主包 + 各平台子包 tgz。
- CI 新增 `build-napi` 矩阵（6 平台：`aarch64-apple-darwin` / `x86_64-apple-darwin` / `x86_64-unknown-linux-gnu` / `x86_64-unknown-linux-musl` / `aarch64-unknown-linux-gnu` / `x86_64-pc-windows-msvc`）与 `pack-npm` job（汇总 artifacts → 打包 → tag 推送且配置 `NPM_TOKEN` 时发布到 npm）。

### 变更
- **npm 包改名**：`chanlun-engine` → **`@chanlun/engine`**（v3.0.0 未发布至公共 npm，改名无破坏性影响）；平台子包 `@chanlun/engine-<platformArchABI>`（`darwin-arm64` / `darwin-x64` / `linux-x64-gnu` / `linux-x64-musl` / `linux-arm64-gnu` / `win32-x64-msvc`）作为 `optionalDependencies`，主包 `files` 不再包含 `.node`。
- `packages/chanlun-node/index.js`：平台感知加载器——同目录开发产物 `chanlun-node.<abi>.node` / `chanlun.node` → 平台子包 `@chanlun/engine-<abi>` → 带平台标识的报错；新增 `currentPlatformArchABI()` 导出。
- `packages/chanlun-node/package.json`：新增 `napi` 配置（`name=chanlun-node`、6 triples、`npmClient=npm`）与 `@napi-rs/cli` devDependency；脚本 `build` / `npm-dirs` / `artifacts` / `pack:all`。
- **在线站点 `chanlun-studio`**：移除内置 JS 引擎（`src/engine/chan.js`），新增 `src/engine/rustEngine.js`（单例加载 WASM + 字段适配层：`merged_bars/fx_count/last_close` 重命名、`bsp` 的 `bi_idx/raw_index` 别名、`last_div` 组装、日线 `YYYY-MM-DD 00:00` → `YYYY-MM-DD` 归一化以对齐图表 X 轴）；页面标记升级为 `v3.1`（顶栏徽标、hero 说明、分析面板「结构引擎 v3.1.0 · Rust 核心 → WebAssembly 实时计算」、页脚链接指向 v3.1.0）。
- 版本号统一 3.1.0（Cargo workspace / `chanlun-py` / `@chanlun/engine` / `ENGINE_VERSION`）；`examples/*.expected.json` 重生成；文档（README、`packages/*/README.md`、`crates/chanlun-py/README.md`）同步。

### 发布
- GitHub Release [v3.1.0](https://github.com/mingyuan42/chanlun-toolkit/releases/tag/v3.1.0)：10 个附件——研报 Skill 包 `a-share-chan-report-v3.1.0.zip`、Python wheel（macOS arm64 / CPython 3.13）、`chanlun-wasm-3.1.0.tar.gz`、`@chanlun/engine` 主包 tgz + 6 个平台子包 tgz。
- CI（`main` 推送与 `v3.1.0` tag 两次运行均 11/11 job 通过）：`rust-python-node` / `wasm` / `ts-types` / `build-napi` × 6 平台（`macos-15`、`macos-15-intel`、`ubuntu-latest` glibc & musl、`ubuntu-24.04-arm`、`windows-latest`）/ `pack-npm`。

### 已知限制
- npm 公共发布未执行：需在仓库配置 `NPM_TOKEN` secret 并推送 `v*` tag，CI 会先发布 6 个平台子包、再发布主包；也可本地 `npm publish --access public`。Release 附件已提供全部 tgz。
- 本地（macOS arm64）仅实机验证 `darwin-arm64` 原生二进制与 CI 产出的主包 + 子包加载；其余 5 平台由 CI 矩阵构建并打包，未做实机运行验证。
- Python 预编译 wheel 仍为 `macOS arm64 / CPython 3.13`。

## [v3.0.0] — 2026-12-18

**双引擎合并为单一 Rust 核心。** 算法只保留一份 Rust 实现，Python 与 TypeScript 通过原生绑定调用同一核心；两份黄金样本的输出与 v2.1 逐字段一致（仅 `engine_version` 由 `v2.1` 变为 `v3.0.0`）。

### 新增
- `crates/chanlun-core`：Rust 引擎库（`analyze_csv` / `analyze_csv_str` / `analyze_klines` / `parse_csv` / `summary_text`）+ CLI `chanlun`；完整 serde 数据结构与 `Analysis` 输出 schema。
- `crates/chanlun-py`：PyO3 绑定（maturin / pyproject），Python 模块 `chanlun_rs`；函数 `version / analyze_csv_json / analyze_csv_text_json / analyze_klines_json / parse_csv_json / summary`。
- `crates/chanlun-node` + `packages/chanlun-node`：napi-rs 原生插件（`chanlun.node`）与 npm 包 `chanlun-engine`；`index.d.ts` 全量类型；导出 `analyze / analyzeCsv / parseCsvFile / version`。
- `scripts/build-bindings.sh`：一键构建 wheel + 原生插件（`--install-py` 顺便 pip 安装）。
- 测试体系：`crates/chanlun-core/tests/golden.rs`（Rust 侧黄金样本回归）、`tests/compare_expected.py`（JSON 容差比对）、`tests/test_python_api.py`、`tests/test_node_api.mjs`、`tests/ts/types_check.ts`（strict 类型检查，含 `@ts-expect-error` 反向校验）。

### 变更
- **移除** `engine/js/chan.js`（手写 JS 引擎）与 `chan_engine.py` 内的纯 Python 实现；`skill/a-share-chan-report/scripts/chan_engine.py` 改为 Rust 扩展 `chanlun_rs` 的薄封装，保留 `analyze(path, label) -> dict`、`analyze_klines(klines, label)`、`summarize(path, label)` 与 CLI（`--label` / `--json`）。
- Skill 文档（`SKILL.md`、`references/chan_rules.md`）与示例研报叙事更新为「Rust 引擎 v3.0.0」口径；重出 `长鑫科技缠论分析_含30分钟.html`。
- 数值舍入改为定点十进制格式化再解析（round-half-even），与 CPython `round(x, n)` 对齐：`(60.6+54.91)/2` 的 `mid` 为 `57.75`（v2.1 的 Python 输出亦然，Rust 首版实现曾得到 `57.76`，已修正并由单测锁定）。
- CI 改为 `rust-python-node`（cargo test → 构建绑定 → 全量回归）+ `ts-types`（tsc 严格检查）两个 job。

### 已知限制
- 预编译产物仅覆盖 `macOS arm64 / CPython 3.13`；其他平台需源码构建（需 Rust 工具链）。
- npm 包 `chanlun-engine` 面向 Node 运行时，浏览器端未提供 WASM 构建（站点 `chanlun-studio` 仍内置旧版前端 JS 引擎）。

## [v2.1.0] — 2026-12-18

### 修复
- **三类买卖点重复触发**：旧实现对中枢结束后的每一次回抽都重新判定，同一中枢会连续产出多条三买/三卖（样本 30 分钟级别 3 条三买指向同一 ZG）。现改为每个中枢仅判定一次——触发点固定为 `i = end_k + 1`，要求离开笔 `bis[end_k]` 的端点越过 ZG/ZD，且回抽笔 `bis[end_k+1]` 不回到中枢区间。
  - 日线：`三卖 12-10 @42.46（待确认）` → `三卖 11-04 @44.14（已确认）`
  - 30 分钟：8 条 → 6 条，三买/三卖数量 3 → 2（分别对应第二、第三中枢）

### 新增
- `tests/compare_engines.mjs`：JS ↔ Python 逐字段比对 + 唯一性约束校验（三类买卖点数 ≤ 中枢数、BSP 无重复键）+ 黄金样本回归。
- `tests/run_tests.sh`、GitHub Actions CI。
- `engine/js/demo.mjs`：命令行示例，CSV → 结构摘要 / JSON。
- `examples/`：长鑫科技（688825）日线、30 分钟样本数据与期望输出。

### 变更
- Python `engine_version` → `v2.1`；两端文档（`SKILL.md`、`chan_rules.md`）同步口径说明。

## [v2.0.0] — 2026-12-18

### 新增
- JavaScript 引擎 `engine/js/chan.js`，与 Python 引擎同口径，逐字段一致。
- 笔力度指标 `metrics{amp, bars, area, peak}`；背驰双指标（面积比 + 柱峰比，阈值 0.9）。
- 形态学买卖点 `bsp`（一/二/三类，带 `detail`、`confirmed`）；`last_div` 末段下跌笔背驰对照。
- 中枢记录 `gg / dd / start_k / end_k / dir`。

### 变更
- K 线包含处理方向改由**前两根非包含 K 线**判定，并记录 `hi_idx / lo_idx`，端点取原始 K 线真实极值——修复丢失极值（长鑫科技日线 8 笔 → 10 笔，补回 08-17 的 61.80 高点）。
- 笔改为严格笔：跨度 ≥4 根原始 K 线、顶底交替、同向更极端则延伸端点、端点须为区间极值。
- 中枢改为三笔重叠 + 后续笔与 `[ZD, ZG]` 有重叠则延伸，ZG/ZD 固定。

## [v1.0.0]

- 首个版本：包含处理 → 分型 → 宽松笔 → 三笔重叠中枢 → 单指标背驰；工作量化为 MACD 面积。
- Skill `a-share-chan-report`：8 步 SOP、ECharts 研报模板、`build_report.py`、`verify_render.py`、判读规则与 narrative schema。
- 支持日线 + 30 分钟双级别标注（蓝/紫配色、ZG/ZD 虚线、中枢角标、分型点）。
