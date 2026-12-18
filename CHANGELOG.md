# Changelog

本项目遵循语义化版本；引擎版本号同时写入 Python `analyze()` 的 `engine_version` 字段。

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
