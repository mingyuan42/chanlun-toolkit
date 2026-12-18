# Changelog

本项目遵循语义化版本；引擎版本号同时写入 Python `analyze()` 的 `engine_version` 字段。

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
