# chanlun-wasm · WebAssembly 接口

[`chanlun-core`](../../crates/chanlun-core) 的 WebAssembly 构建（wasm-bindgen，`--target web`），供浏览器与 Node 22 直接加载。在线站点 `chanlun-studio` 的「缠论标的分析」即通过本产物实时计算。

## 构建

```bash
rustup target add wasm32-unknown-unknown
cargo install wasm-bindgen-cli --version 0.2.130 --locked     # 版本需与 Cargo.lock 的 wasm-bindgen 一致
bash scripts/build-wasm.sh                                    # 产物输出到本目录 pkg/
```

产物（`pkg/`）：

| 文件 | 说明 |
|---|---|
| `chanlun_wasm.js` | ESM 胶水（`export default init; export function analyze_klines_json; export function engine_version`） |
| `chanlun_wasm_bg.wasm` | 编译后的 WASM 模块（release，opt-level=3 + LTO） |
| `chanlun_wasm.d.ts` | TypeScript 声明 |

## 用法

```js
// Vite / 浏览器
import init, { analyze_klines_json, engine_version } from './pkg/chanlun_wasm.js';
import wasmUrl from './pkg/chanlun_wasm_bg.wasm?url';
await init(wasmUrl);
const raw = JSON.parse(analyze_klines_json(JSON.stringify(klines), '标的'));
```

```js
// Node 22
import fs from 'node:fs';
import init, { analyze_klines_json } from './pkg/chanlun_wasm.js';
await init({ module_or_path: fs.readFileSync('./pkg/chanlun_wasm_bg.wasm') });
```

## 导出

| 函数 | 说明 |
|---|---|
| `engine_version()` | 引擎版本号，如 `'v3.2.0'` |
| `analyze_klines_json(klinesJson, label)` | 输入 K 线 JSON 数组，返回扩展 JSON 字符串（见下） |

入参 K 线：`[{ "date": "2026-07-27", "open": 49.5, "high": 55.03, "low": 38.11, "close": 49.0, "volume": 29901292 }]`（`volume` 可省略；内部按规范化日期升序稳定排序）。

返回值 = 标准 `Analysis` 全部字段（同 Python / Node 接口，见根 README「输出 schema」；含 v3.2.0 的 `segs/trend/rsi/signal_stats` 与 `bsp` 扩展字段）+ 附加字段：

| 附加字段 | 说明 |
|---|---|
| `macd_series{dif, dea, hist}` | 逐 bar 的 MACD 序列（4 位小数），图表绘制用；末值与 `macd.dif/dea/hist`、`macd.hist5` 对齐 |
| `rsi_series[]` | **v3.2.0**：逐 bar 的 RSI14 序列（2 位小数，Wilder 平滑），长度=bars，末值等于 `rsi` |
| `dates[]` / `closes[]` | 规范化日期轴（`YYYY-MM-DD HH:MM`）与收盘价序列（与排序后 K 线一一对应） |
| `raw_count` | 输入 K 线根数 |

附加字段只在 WASM 层拼接，不改变核心 `Analysis` schema 与黄金样本。WASM 环境无文件系统，因此不提供 CSV 路径入口（请先解析为 K 线数组）。

## 验证

```bash
node tests/test_wasm.mjs     # 在仓库根目录执行；与 examples/*.expected.json 逐字段一致 + 附加字段/鲁棒性检查
```

WASM 产物已随 Release 提供 `chanlun-wasm-3.2.0.tar.gz`（解压即得 `pkg/` 内容）；本地未构建时 `tests/run_tests.sh` 的 5/5 阶段会自动跳过。
