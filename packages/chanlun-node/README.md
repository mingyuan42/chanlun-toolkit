# chanlun-engine

[chanlun-core](../../crates/chanlun-core) 的 TypeScript / Node 接口：napi-rs 原生插件（`chanlun.node`）+ 完整 TypeScript 类型声明（`index.d.ts`）。算法与输出 schema 与仓库 README 一致。

## 构建（在本仓库内）

```bash
# 仓库根目录执行：编译 Rust cdylib 并复制为 packages/chanlun-node/chanlun.node
bash scripts/build-bindings.sh
```

原生层由 `crates/chanlun-node` 导出三个绑定：`analyzeCsvNative(path, label?)`、`analyzeKlinesNative(klinesJson, label?)`、`version()`；`index.js` 在其上补齐 `analyze` / `analyzeCsv` / `parseCsvFile` / `version` 的公开 API 与参数校验。

## 使用

```ts
import { analyze, analyzeCsv, parseCsvFile, version } from 'chanlun-engine';
// 仓库内开发时：import { ... } from './packages/chanlun-node/index.js'

version(); // 'v3.0.0'

// 方式一：直接读 CSV（列：date,open,high,low,close,volume）
const a = analyzeCsv('examples/cxkj_daily.csv', '长鑫科技(688825) 日线');

// 方式二：自己取数（如行情 API），传 K 线数组；顺序不限，内部按时间升序
const klines = parseCsvFile('examples/cxkj_30min.csv');
const b = analyze(klines, '长鑫科技(688825) 30分钟');

a.bis.length;            // 10
a.zss[0].zg;             // 60.6
a.bsp[0].label;          // '三卖'
a.last_div?.divergence;  // true
```

CommonJS 同样可用：`const { analyzeCsv } = require('./packages/chanlun-node');`

## API

| 函数 | 返回 | 说明 |
|---|---|---|
| `version()` | `string` | 引擎版本，如 `'v3.0.0'` |
| `analyzeCsv(filePath, label?)` | `Analysis` | 读取 CSV 文件分析；`label` 默认 `'标的'` |
| `analyze(klines, label?)` | `Analysis` | 直接传 `Kline[]`；空数组抛错「K线为空」 |
| `parseCsvFile(filePath)` | `Kline[]` | 解析 CSV 为 K 线数组（UTF-8 BOM / CRLF 兼容） |

`Analysis` 等全部类型见 `index.d.ts`；字段命名与 Rust 核心 / Python 接口 / `examples/*.expected.json` 一致（snake_case）。

## 类型检查

`tests/ts/types_check.ts` 在 `strict` 下对 `index.d.ts` 做正向与反向（`@ts-expect-error`）校验：

```bash
npx tsc -p tests/ts/tsconfig.json
```

## 说明

- 原生插件按平台编译，`chanlun.node` 不入库（见 `.gitignore`）；Release 附件提供 `chanlun-engine-3.0.0.tgz`（macOS arm64）。
- 本包面向 Node 运行时，不适用于浏览器（浏览器端如需复用 Rust 核心，可基于 `chanlun-core` 增加 `wasm32` 目标）。
