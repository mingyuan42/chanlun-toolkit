#!/usr/bin/env node
/**
 * WebAssembly 接口回归测试：crates/chanlun-wasm → packages/chanlun-wasm/pkg（wasm-bindgen --target web）。
 *
 * 运行：node tests/test_wasm.mjs
 * 前置：bash scripts/build-wasm.sh（在 Node 中直接以 BufferSource 实例化 wasm，无需浏览器）
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, '..');
const pkgDir = path.join(root, 'packages/chanlun-wasm/pkg');
const jsPath = path.join(pkgDir, 'chanlun_wasm.js');
const wasmPath = path.join(pkgDir, 'chanlun_wasm_bg.wasm');
if (!fs.existsSync(jsPath) || !fs.existsSync(wasmPath)) {
  console.error('缺少 WASM 产物，请先执行：bash scripts/build-wasm.sh');
  process.exit(2);
}
const { default: init, analyze_klines_json, engine_version } = await import(pathToFileURL(jsPath).href);
await init({ module_or_path: fs.readFileSync(wasmPath) });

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

function check(ok, what, detail = '') {
  if (ok) console.log('  PASS ' + what);
  else {
    failed++;
    console.error('  FAIL ' + what + (detail ? ': ' + detail : ''));
  }
}

function readCsv(file) {
  const txt = fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '');
  const lines = txt.split(/\r?\n/).filter((l) => l.trim() !== '');
  const head = lines[0].split(',').map((h) => h.trim().toLowerCase());
  const col = (n) => head.indexOf(n);
  const i = { date: col('date'), open: col('open'), high: col('high'), low: col('low'), close: col('close'), volume: col('volume') };
  return lines.slice(1).map((l) => {
    const v = l.split(',');
    return { date: v[i.date].trim(), open: +v[i.open], high: +v[i.high], low: +v[i.low], close: +v[i.close], volume: i.volume >= 0 ? +v[i.volume] || 0 : 0 };
  });
}

console.log(`chanlun-wasm ${engine_version()} (node ${process.version})`);
check(engine_version() === 'v3.2.0', '版本号 v3.2.0', engine_version());

const cases = [
  ['examples/cxkj_daily.csv', '长鑫科技(688825) 日线', 'examples/cxkj_daily.expected.json'],
  ['examples/cxkj_30min.csv', '长鑫科技(688825) 30分钟', 'examples/cxkj_30min.expected.json'],
];

for (const [csvRel, label, goldRel] of cases) {
  const klines = readCsv(path.join(root, csvRel));
  const golden = JSON.parse(fs.readFileSync(path.join(root, goldRel), 'utf8'));
  const r = JSON.parse(analyze_klines_json(JSON.stringify(klines), label));

  // 1) 标准 Analysis 字段与黄金样本逐字段一致（仅比对黄金样本中存在的键）
  const diffs = [];
  for (const k of Object.keys(golden)) deepDiff(r[k], golden[k], k, 1e-6, diffs);
  check(diffs.length === 0, `${label} 与黄金样本一致 (bis=${r.bis.length} zss=${r.zss.length} bsp=${r.bsp.length})`, diffs.slice(0, 8).join(' | '));

  // 2) WASM 附加字段：macd_series / dates / closes / raw_count
  const ms = r.macd_series || {};
  const n = r.bars;
  check(Array.isArray(ms.dif) && ms.dif.length === n && ms.dea.length === n && ms.hist.length === n, `${label} macd_series 长度 = bars (${n})`);
  check(r.dates.length === n && r.closes.length === n && r.raw_count === n, `${label} dates / closes / raw_count 长度一致`);
  check(Math.abs(ms.hist[n - 1] - r.macd.hist) <= 1e-3, `${label} macd_series.hist 末值 = macd.hist (${ms.hist[n - 1]} vs ${r.macd.hist})`);
  check(
    r.macd.hist5.every((v, k) => Math.abs(ms.hist[n - 5 + k] - v) <= 1e-3),
    `${label} macd_series.hist 末 5 值 = macd.hist5`
  );
  check(ms.hist.every((v) => Number.isFinite(v) && Number.isFinite(v)), `${label} macd_series 无 NaN/Infinity`);
  check(Array.isArray(r.rsi_series) && r.rsi_series.length === n, `${label} rsi_series 长度 = bars (${n})`);
  check(Math.abs(r.rsi_series[n - 1] - r.rsi) <= 1e-2, `${label} rsi_series 末值 = rsi (${r.rsi_series[n - 1]} vs ${r.rsi})`);
}

// 3) 鲁棒性：乱序输入与错误输入
{
  const klines = readCsv(path.join(root, 'examples/cxkj_daily.csv'));
  const golden = JSON.parse(fs.readFileSync(path.join(root, 'examples/cxkj_daily.expected.json'), 'utf8'));
  const shuffled = klines.slice().reverse();
  const r = JSON.parse(analyze_klines_json(JSON.stringify(shuffled), '长鑫科技(688825) 日线'));
  check(r.bis.length === golden.bis.length && r.zss.length === golden.zss.length && r.zss[0].zg === golden.zss[0].zg, '乱序输入结果不变');

  let threw = false;
  try { analyze_klines_json('not-json', 'x'); } catch (e) { threw = /K线 JSON 解析失败/.test(String(e && e.message)); }
  check(threw, '非法 JSON 抛出明确错误');

  threw = false;
  try { analyze_klines_json('[]', 'x'); } catch (e) { threw = /K线为空/.test(String(e && e.message)); }
  check(threw, '空数组抛出明确错误');
}

if (failed) {
  console.error(`\n${failed} 项失败`);
  process.exit(1);
}
console.log('WASM ALL PASS');
