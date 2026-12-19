#!/usr/bin/env node
/**
 * TypeScript/Node 接口回归测试：packages/chanlun-node（napi-rs 原生插件 + 类型声明）。
 *
 * 运行：node tests/test_node_api.mjs
 * 前置：bash scripts/build-bindings.sh（或至少 cargo build --release -p chanlun-node 并把产物复制为
 *       packages/chanlun-node/chanlun.node）
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, '..');
const require = createRequire(import.meta.url);
const eng = require(path.join(root, 'packages/chanlun-node/index.js'));

let failed = 0;

function deepDiff(a, b, p = '', tol = 1e-6, diffs = []) {
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) diffs.push(`${p}: 长度 ${a.length} vs ${b.length}`);
    for (let i = 0; i < Math.min(a.length, b.length); i++) deepDiff(a[i], b[i], `${p}[${i}]`, tol, diffs);
  } else if (a && b && typeof a === 'object' && typeof b === 'object') {
    for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) {
      if (!(k in a)) diffs.push(`${p}.${k}: 仅期望存在`);
      else if (!(k in b)) diffs.push(`${p}.${k}: 仅实际存在`);
      else deepDiff(a[k], b[k], `${p}.${k}`, tol, diffs);
    }
  } else if (typeof a === 'number' && typeof b === 'number') {
    if (Math.abs(a - b) > tol) diffs.push(`${p}: ${a} vs ${b}`);
  } else if (a !== b) {
    diffs.push(`${p}: ${JSON.stringify(a)} vs ${JSON.stringify(b)}`);
  }
  return diffs;
}

function check(actual, golden, what) {
  const diffs = deepDiff(actual, golden);
  if (diffs.length) {
    failed++;
    console.error(`  FAIL ${what}: ${diffs.length} 处差异`);
    diffs.slice(0, 12).forEach((d) => console.error('    ' + d));
  } else {
    console.log(`  PASS ${what}: bis=${actual.bis.length} zss=${actual.zss.length} bsp=${actual.bsp.length}`);
  }
}

console.log(`chanlun-engine ${eng.version()} (${process.platform}-${process.arch}, node ${process.version})`);
if (eng.version() !== 'v4.0.0') { failed++; console.error('版本号异常: ' + eng.version()); }

const cases = [
  ['examples/cxkj_daily.csv', '长鑫科技(688825) 日线', 'examples/cxkj_daily.expected.json'],
  ['examples/cxkj_30min.csv', '长鑫科技(688825) 30分钟', 'examples/cxkj_30min.expected.json'],
];

for (const [csvRel, label, goldRel] of cases) {
  const golden = JSON.parse(fs.readFileSync(path.join(root, goldRel), 'utf8'));
  const csvPath = path.join(root, csvRel);

  // 1) analyzeCsv(path, label)
  const r1 = eng.analyzeCsv(csvPath, label);
  check(r1, golden, `analyzeCsv(${csvRel})`);

  // 2) parseCsvFile → analyze(klines, label) 与直接读 CSV 结果一致
  const klines = eng.parseCsvFile(csvPath);
  const r2 = eng.analyze(klines, label);
  check(r2, golden, `analyze(parseCsvFile(${csvRel}))`);

  // 3) 顺序打乱后仍按时间升序计算（输入鲁棒性）
  const r3 = eng.analyze([...klines].reverse(), label);
  check(r3, golden, `analyze(reversed ${csvRel})`);

  // 4) 唯一性约束 + v3.2 新字段
  const tri = r1.bsp.filter((p) => p.type === '3');
  if (tri.length > r1.zss.length) { failed++; console.error('三类买卖点数量超过中枢数'); }
  if (!Array.isArray(r1.segs) || r1.segs.length < 1) { failed++; console.error('缺少 segs 线段输出'); }
  if (!r1.trend || r1.trend.legs.length !== Math.max(0, r1.zss.length - 1)) { failed++; console.error('trend.legs 与中枢数不一致'); }
  for (const g of r1.segs) {
    if (!['fx', 'fx_gap', 'tail'].includes(g.basis) || (g.basis === 'fx' && !g.confirmed)) {
      failed++; console.error('线段原文口径字段异常: #' + g.idx);
    }
  }
  if ('rsi' in r1 || 'signal_stats' in r1) { failed++; console.error('v4 应已移除无原文依据字段 rsi/signal_stats'); }
  for (const p of r1.bsp) {
    if (!(p.stop_price > 0) || !['valid', 'invalidated'].includes(p.status) || (p.status === 'invalidated') !== (p.invalidated_dt !== null)) {
      failed++; console.error('买卖点失效位/状态异常: ' + p.dt);
    }
  }
}

// 5) 非法输入应抛出带说明的错误
let threw = false;
try { eng.analyze([], 'x'); } catch (e) { threw = /K线为空/.test(String(e.message || e)); }
if (!threw) { failed++; console.error('空数组应抛出「K线为空」错误'); }

// 6) 类型声明文件存在且覆盖导出函数
const dts = fs.readFileSync(path.join(root, 'packages/chanlun-node/index.d.ts'), 'utf8');
for (const sym of ['export interface Analysis', 'export interface Kline', 'export function analyze(', 'export function analyzeCsv(', 'export function version(']) {
  if (!dts.includes(sym)) { failed++; console.error('index.d.ts 缺少声明: ' + sym); }
}

if (failed) { console.error(`\n>>> 失败 ${failed} 项`); process.exit(1); }
console.log('\nTypeScript/Node 接口测试全部通过');
