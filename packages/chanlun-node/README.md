# @chanlun/engine

缠论结构引擎 [`chanlun-core`](../../crates/chanlun-core) 的 TypeScript / Node 接口（napi-rs 原生插件）。

- 口径对齐 [chan.py](https://github.com/Vespa314/chan.py) / [czsc](https://github.com/waditu/czsc)：包含处理 → 分型 → 严格笔 → 中枢 → 笔力度 → 双指标背驰 → 一/二/三类形态学买卖点
- 输出 schema 统一 snake_case，与 Rust / Python / WASM 接口及黄金样本完全一致
- 零运行时依赖，原生插件按平台分发（6 平台预编译子包）

## 安装

```bash
npm install @chanlun/engine
```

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

version();                                    // 'v3.1.0'
const klines: Kline[] = parseCsvFile('examples/cxkj_daily.csv');
const a: Analysis = analyze(klines, '长鑫科技(688825) 日线');
console.log(a.bis.length, a.zss.length, a.bsp.length);   // 10 2 2
console.log(a.zss[0].zg, a.zss[0].zd, a.last_div?.divergence, a.macd.dif);
```

CommonJS 亦可：`const eng = require('@chanlun/engine')`。

| 函数 | 说明 |
|---|---|
| `analyze(klines, label?)` | 分析 K 线数组（`{date, open, high, low, close, volume?}`），返回 `Analysis` |
| `analyzeCsv(filePath, label?)` | 直接读 CSV 文件并分析（文件读取在 Rust 侧完成） |
| `parseCsvFile(filePath)` | 解析 CSV 为 `Kline[]`（允许 BOM / CRLF / 可选 volume 列） |
| `version()` | 引擎版本，如 `'v3.1.0'` |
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
npm run build            # napi build --platform --release --cargo-cwd ../../crates/chanlun-node
node ../../tests/test_node_api.mjs
```

## 打包与发布（维护者）

```bash
# 本地：打包主包 + 已构建的平台子包 → dist/npm/*.tgz
node ../../scripts/pack-npm.mjs
# CI：6 平台矩阵各自 napi build → 汇总 artifacts → pack-npm.mjs → tag 推送且配置 NPM_TOKEN 时 npm publish
```

`package.json` 的 `napi` 字段是平台清单的唯一来源（`napi.triples.additional`、`napi.name=chanlun-node`）；子包目录 `npm/<platformArchABI>/` 的结构与 napi-rs 官方 `napi create-npm-dir` / `napi artifacts` 一致。
