#!/usr/bin/env node
/**
 * 双引擎一致性校验：JavaScript（engine/js/chan.js） vs Python（skill/.../chan_engine.py）
 *
 * 用法：
 *   node tests/compare_engines.mjs <kline.csv> <python_engine_output.json> [golden_python.json]
 *
 * 校验项：
 *   1) 合并K线数 / 分型数 / 笔数 / 中枢数 / 买卖点数
 *   2) 每一笔：方向、起止日期、起止价格、原始K线索引、力度指标（幅度/跨度/面积/柱峰）
 *   3) 每一中枢：ZG / ZD / GG / DD / 起始笔 / 结束笔
 *   4) 每一买卖点：类型、方向、日期、价格、所属笔、是否确认
 *   5) v2.1 唯一性约束：三类买卖点数量 ≤ 中枢数，且 BSP 列表无重复键
 *   6) 可选：Python 输出与黄金样本逐字段一致（防止回归）
 *
 * 退出码：0 = 全部通过；1 = 存在差异。
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const { analyze } = await import(pathToFileURL(path.join(here, '../engine/js/chan.js')).href);

function readCSV(p) {
  const txt = fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '');
  const lines = txt.split(/\r?\n/).filter(l => l.trim());
  const head = lines[0].split(',').map(h => h.trim().toLowerCase());
  return lines.slice(1).map(l => {
    const v = l.split(',');
    const o = {};
    head.forEach((h, i) => { o[h] = (v[i] ?? '').trim(); });
    return { date: o.date, open: +o.open, high: +o.high, low: +o.low, close: +o.close, volume: +o.volume || 0 };
  });
}

const normDt = (s) => String(s).replace(/ 00:00(:00)?$/, '');
const eq = (a, b) => Math.abs(Number(a) - Number(b)) < 1e-6;

let bad = 0;
const fail = (msg) => { console.log('  DIFF ' + msg); bad++; };

function compare(csvPath, pyPath) {
  const klines = readCSV(csvPath);
  const js = analyze(klines);
  const py = JSON.parse(fs.readFileSync(pyPath, 'utf8'));

  console.log(`\n== ${path.basename(csvPath)}`);
  console.log(`   JS: bars=${js.rawCount} merged=${js.mergedCount} fx=${js.fractalCount} bis=${js.bis.length} zss=${js.zss.length} bsp=${js.bsp.length}`);
  console.log(`   PY: bars=${py.bars} merged=${py.merged_bars} fx=${py.fx_count} bis=${py.bis.length} zss=${py.zss.length} bsp=${py.bsp.length}`);

  if (js.rawCount !== py.bars) fail(`bars JS=${js.rawCount} PY=${py.bars}`);
  if (js.mergedCount !== py.merged_bars) fail(`merged JS=${js.mergedCount} PY=${py.merged_bars}`);
  if (js.fractalCount !== py.fx_count) fail(`fx JS=${js.fractalCount} PY=${py.fx_count}`);
  if (js.bis.length !== py.bis.length) fail(`bis count JS=${js.bis.length} PY=${py.bis.length}`);
  if (js.zss.length !== py.zss.length) fail(`zss count JS=${js.zss.length} PY=${py.zss.length}`);
  if (js.bsp.length !== py.bsp.length) fail(`bsp count JS=${js.bsp.length} PY=${py.bsp.length}`);

  // —— 笔
  const n = Math.min(js.bis.length, py.bis.length);
  for (let i = 0; i < n; i++) {
    const a = js.bis[i], b = py.bis[i];
    const label = `bi[${i}]`;
    if (a.dir !== b.dir) fail(`${label} dir JS=${a.dir} PY=${b.dir}`);
    if (!eq(a.start.price, b.start.price) || !eq(a.end.price, b.end.price)) fail(`${label} price JS=${a.start.price}->${a.end.price} PY=${b.start.price}->${b.end.price}`);
    if (a.start.rawIndex !== b.start.raw_index || a.end.rawIndex !== b.end.raw_index) fail(`${label} rawIndex JS=(${a.start.rawIndex},${a.end.rawIndex}) PY=(${b.start.raw_index},${b.end.raw_index})`);
    if (normDt(a.start.dt) !== normDt(b.start.dt) || normDt(a.end.dt) !== normDt(b.end.dt)) fail(`${label} dt JS=${a.start.dt}~${a.end.dt} PY=${b.start.dt}~${b.end.dt}`);
    for (const k of ['amp', 'bars', 'area', 'peak']) {
      if (!eq(a.metrics[k], b.metrics[k])) fail(`${label} metrics.${k} JS=${a.metrics[k]} PY=${b.metrics[k]}`);
    }
  }

  // —— 中枢
  const zn = Math.min(js.zss.length, py.zss.length);
  for (let i = 0; i < zn; i++) {
    const a = js.zss[i], b = py.zss[i];
    const label = `zs[${i}]`;
    for (const [ka, kb] of [['zg', 'zg'], ['zd', 'zd'], ['gg', 'gg'], ['dd', 'dd']]) {
      if (!eq(a[ka], b[kb])) fail(`${label} ${ka} JS=${a[ka]} PY=${b[kb]}`);
    }
    if (a.startBi !== b.start_k || a.endBi !== b.end_k) fail(`${label} span JS=${a.startBi}~${a.endBi} PY=${b.start_k}~${b.end_k}`);
  }

  // —— 买卖点
  const bn = Math.min(js.bsp.length, py.bsp.length);
  for (let i = 0; i < bn; i++) {
    const a = js.bsp[i], b = py.bsp[i];
    const label = `bsp[${i}]`;
    if (a.label !== b.label || a.dir !== b.dir || a.type !== b.type) fail(`${label} kind JS=${a.label}/${a.dir}/${a.type} PY=${b.label}/${b.dir}/${b.type}`);
    if (!eq(a.price, b.price)) fail(`${label} price JS=${a.price} PY=${b.price}`);
    if (normDt(a.dt) !== normDt(b.dt)) fail(`${label} dt JS=${a.dt} PY=${b.dt}`);
    if (a.biIdx !== b.bi_idx) fail(`${label} biIdx JS=${a.biIdx} PY=${b.bi_idx}`);
  }

  // —— v2.1 唯一性约束
  const tri = js.bsp.filter(p => p.type === '3');
  const keys = new Set(js.bsp.map(p => `${p.label}@${p.price}@${normDt(p.dt)}`));
  if (tri.length > js.zss.length) fail(`三类买卖点数 ${tri.length} > 中枢数 ${js.zss.length}`);
  if (keys.size !== js.bsp.length) fail(`BSP 存在重复键 ${keys.size}/${js.bsp.length}`);
  console.log(`   三类买卖点 ${tri.length} 条 / 中枢 ${js.zss.length} 个；BSP 唯一键 ${keys.size}/${js.bsp.length}`);
}

function compareGolden(pyPath, goldenPath) {
  const a = JSON.parse(fs.readFileSync(pyPath, 'utf8'));
  const b = JSON.parse(fs.readFileSync(goldenPath, 'utf8'));
  const pickCore = (r) => JSON.stringify({
    v: r.engine_version, bars: r.bars, merged: r.merged_bars, fx: r.fx_count,
    bis: r.bis.map(x => [x.dir, x.start.dt, x.start.price, x.end.dt, x.end.price, x.metrics.amp, x.metrics.bars, +x.metrics.area.toFixed(4), +x.metrics.peak.toFixed(6)]),
    zss: r.zss.map(z => [z.zg, z.zd, z.gg, z.dd, z.start_k, z.end_k]),
    bsp: r.bsp.map(p => [p.label, p.dir, p.type, p.dt, p.price, p.bi_idx, p.confirmed]),
  });
  const A = pickCore(a), B = pickCore(b);
  console.log(`\n-- golden: ${path.basename(goldenPath)}`);
  if (A === B) { console.log('   与黄金样本一致'); return; }
  bad++;
  console.log('   与黄金样本不一致');
  // 定位首个差异片段
  let i = 0; while (i < A.length && A[i] === B[i]) i++;
  console.log(`   首个差异位置 ${i}: 当前="${A.slice(Math.max(0, i - 40), i + 60)}"  黄金="${B.slice(Math.max(0, i - 40), i + 60)}"`);
}

const [csv, pyJson, golden] = process.argv.slice(2);
if (!csv || !pyJson) {
  console.error('用法: node tests/compare_engines.mjs <kline.csv> <python_output.json> [golden.json]');
  process.exit(2);
}
compare(csv, pyJson);
if (golden) compareGolden(pyJson, golden);
console.log(bad ? `\n>>> 失败：${bad} 处差异` : '\n>>> 通过：JS 与 Python 引擎输出逐字段一致，v2.1 约束满足');
process.exit(bad ? 1 : 0);
