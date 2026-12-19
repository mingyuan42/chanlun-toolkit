# @chanlun/engine

缠论结构引擎 [`chanlun-core`](../../crates/chanlun-core) 的 TypeScript / Node 接口（napi-rs 原生插件）。

- 口径对齐 [chan.py](https://github.com/Vespa314/chan.py) / [chanlun-pro](https://github.com/yijixiuxin/chanlun-pro) / [czsc](https://github.com/waditu/czsc)：包含处理 → 分型 → 严格笔 → **线段（特征序列分型法）** → 中枢 → **走势定位** → 笔力度(MACD/RSI/量) → 双指标背驰 → 一/二/三类形态学买卖点（**多指标确认/失效位/状态**）→ **信号历史统计**
- 输出 schema 统一 snake_case，与 Rust / Python / WASM 接口及黄金样本完全一致
- 零运行时依赖，原生插件按平台分发（6 平台预编译子包）

## 安装

```bash
npm install @chanlun/engine
```

> **发布状态**：v3.2.0 的主包与 6 个平台子包已打包为 tgz（GitHub Release 附件 + CI `pack-npm` artifact），**尚未发布到 npm 公共源**；在仓库 Secrets 配置 `NPM_TOKEN` 并推送 `v*` tag 后由 CI 发布。发布前可用 Release 附件本地安装：
>
> ```bash
> npm install ./chanlun-engine-3.2.0.tgz ./chanlun-engine-<platformArchABI>-3.2.0.tgz
> ```
>
> 或分别解压到 `node_modules/@chanlun/engine` 与 `node_modules/@chanlun/engine-<platformArchABI>`。

安装主包时会通过 `optionalDependencies` 自动拉取当前平台的二进制子包 `@chanlun/engine-<platformArchABI>`：

| 平台子包 | 目标三元组 |
|---|---|
| `@chanlun/engine-darwin-arm64` | `aarch64-apple-darwin` |
| `@chanlun/engine-darwin-x64` | `x86_64-apple-darwin` |
| `@chanlun/engine-linux-x64-gnu` | `x86_64-unknown-linux-gnu` |
| `@chanlun/engine-linux-x64-musl` | `x86_64-unknown-linux-musl` |
| `@chanlun/engine-linux-arm64-gnu` | `aarch64-unknown-linux-gnu` |
| `@chanlun/engine-win32-x64-msvc` | `x86_64-pc-windows-msvc` |

## 用法

```ts
import { analyze, analyzeCsv, parseCsvFile, version } from '@chanlun/engine';
import type { Analysis, Kline } from '@chanlun/engine';

version();                                    // 'v3.2.0'
const klines: Kline[] = parseCsvFile('examples/cxkj_daily.csv');
const a: Analysis = analyze(klines, '长鑫科技(688825) 日线');
console.log(a.bis.length, a.zss.length, a.bsp.length);   // 10 2 2
console.log(a.zss[0].zg, a.zss[0].zd, a.last_div?.divergence, a.macd.dif);
// v3.2.0 新增字段（类型见 index.d.ts）
console.log(a.segs.length, a.segs[0]?.basis, a.trend.kind, a.rsi);          // 1 'tail' 'downtrend' 55.26
console.log(a.bsp[0]?.status, a.bsp[0]?.stop_price, a.bsp[0]?.checks.score); // 'valid' 54.91 1
console.log(a.signal_stats.total, a.signal_stats.horizons[0]?.win_rate);     // 2 100
```

CommonJS 亦可：`const eng = require('@chanlun/engine')`。

| 函数 | 说明 |
|---|---|
| `analyze(klines, label?)` | 分析 K 线数组（`{date, open, high, low, close, volume?}`），返回 `Analysis` |
| `analyzeCsv(filePath, label?)` | 直接读 CSV 文件并分析（文件读取在 Rust 侧完成） |
| `parseCsvFile(filePath)` | 解析 CSV 为 `Kline[]`（允许 BOM / CRLF / 可选 volume 列） |
| `version()` | 引擎版本，如 `'v3.2.0'` |
| `currentPlatformArchABI()` | 当前运行时的平台标识（如 `'darwin-arm64'`），排障用 |

## 原生插件加载顺序

`index.js` 依次尝试：

1. 同目录本地开发产物：`chanlun-node.<platformArchABI>.node`（`npm run build` 生成）或 `chanlun.node`（仓库 `scripts/build-bindings.sh` 生成）
2. 平台子包：`@chanlun/engine-<platformArchABI>`
3. 抛出带有平台标识与修复提示的错误

## 源码构建（仓库内）

```bash
cd packages/chanlun-node
npm install
npm run build            # napi build --platform --release --js false --dts .napi-types.d.ts --cargo-cwd ../../crates/chanlun-node
node ../../tests/test_node_api.mjs
```

`--js false` 与 `--dts .napi-types.d.ts` 保证 napi 只产出平台 `.node` 与一份供比对的声明（`.napi-types.d.ts`，已 gitignore），不会覆盖手写的 `index.js` / `index.d.ts`。

## 打包与发布（维护者）

```bash
# 本地：打包主包 + 已构建的平台子包 → dist/npm/*.tgz
node ../../scripts/pack-npm.mjs
# CI：6 平台矩阵各自 napi build → 汇总 artifacts → pack-npm.mjs → tag 推送且配置 NPM_TOKEN 时 npm publish
```

CI 的 `pack-npm` job 在 `v*` tag 且 `NPM_TOKEN` 非空时按「先 6 个平台子包、后主包」的顺序执行 `npm publish --access public`；`main` 分支或未配置 secret 时只打包、不上传。v3.2.0 的 tgz 已随 Release 附件提供。

`package.json` 的 `napi` 字段是平台清单的唯一来源（`napi.triples.additional`、`napi.name=chanlun-node`）；子包目录 `npm/<platformArchABI>/` 的结构与 napi-rs 官方 `napi create-npm-dir` / `napi artifacts` 一致。
