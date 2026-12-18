#!/usr/bin/env node
/**
 * 缠论引擎 JS 版命令行示例（与 Python 版 chan_engine.py 输出口径一致）
 *
 * 用法：
 *   node demo.mjs <csv> [--label 名称] [--json out.json]
 *
 * CSV 列：date,open,high,low,close,volume（日期升序；允许 UTF-8 BOM）
 */
import fs from 'node:fs';
import { analyze, CHAN_PARAMS } from './chan.js';

export function readCSV(path) {
  const txt = fs.readFileSync(path, 'utf8').replace(/^\uFEFF/, '');
  const lines = txt.split(/\r?\n/).filter(l => l.trim());
  const head = lines[0].split(',').map(h => h.trim().toLowerCase());
  return lines.slice(1).map(l => {
    const v = l.split(',');
    const o = {};
    head.forEach((h, i) => { o[h] = v[i] === undefined ? '' : v[i].trim(); });
    return {
      date: o.date,
      open: +o.open, high: +o.high, low: +o.low, close: +o.close,
      volume: +o.volume || 0,
    };
  });
}

const round = (v, n = 2) => (v === null || v === undefined ? null : +Number(v).toFixed(n));

export function summarize(res, label = '标的') {
  return {
    label,
    engine_version: 'v2.1',
    params: CHAN_PARAMS,
    bars: res.rawCount,
    merged_bars: res.mergedCount,
    fx_count: res.fractalCount,
    start: res.dates[0],
    end: res.dates[res.dates.length - 1],
    last_close: res.lastClose,
    macd: res.macd,
    bis: res.bis,
    zss: res.zss,
    bsp: res.bsp,
    last_div: res.lastDiv ? {
      cur_low: res.lastDiv.cur.low,
      prev_low: res.lastDiv.prev.low,
      area_ratio: res.lastDiv.areaRatio,
      peak_ratio: res.lastDiv.peakRatio,
      divergence: res.lastDiv.divergence,
    } : null,
  };
}

function printSummary(r) {
  const line = '='.repeat(62);
  console.log(`\n${line}\n${r.label}  共${r.bars}根K线  ${r.start} ~ ${r.end}  [引擎 ${r.engine_version}]`);
  console.log(`合并后标准K线 ${r.merged_bars}  分型 ${r.fx_count}  严格笔 ${r.bis.length}  中枢 ${r.zss.length}  买卖点 ${r.bsp.length}`);
  console.log(`\n--- 笔序列（幅度 / 跨度 / MACD柱面积 / 柱峰）---`);
  r.bis.forEach((b, i) => {
    const m = b.metrics || {};
    console.log(`  #${String(i).padStart(2, '0')} ${b.dir === 'up' ? '↑' : '↓'} ${b.start.dt} ${b.start.price} -> ${b.end.dt} ${b.end.price}` +
      `  amp=${m.amp} bars=${m.bars} area=${round(m.area)} peak=${round(m.peak, 3)}` +
      `${b.signals && b.signals.length ? '  [' + b.signals.join(',') + ']' : ''}`);
  });
  if (r.zss.length) {
    console.log(`\n--- 中枢（ZG/ZD 为区间边界，GG/DD 为区间极值）---`);
    r.zss.forEach((z, i) => {
      console.log(`  中枢${i + 1}  笔#${z.startBi}~#${z.endBi}  ZG=${z.zg}  ZD=${z.zd}  GG=${z.gg}  DD=${z.dd}  幅度=${round(z.gg - z.dd)}`);
    });
  }
  if (r.bsp.length) {
    console.log(`\n--- 形态学买卖点（v2.1：三类仅在离开中枢后的首次回抽判定一次）---`);
    r.bsp.forEach(p => console.log(`  ${p.label}  ${p.dt}  价格 ${p.price}  ${p.confirmed ? '已确认' : '待确认'}  ${p.detail || ''}`));
  }
  if (r.last_div) {
    const d = r.last_div;
    console.log(`\n--- 末段下跌笔背驰对照 ---`);
    console.log(`  创新低 ${d.cur_low} (前低 ${d.prev_low})  面积比 ${d.area_ratio}  柱峰比 ${d.peak_ratio}  => ${d.divergence ? '底背驰成立' : '底背驰不成立'}`);
  }
  console.log(`\n--- MACD ---\n  DIF ${r.macd.dif}  DEA ${r.macd.dea}  HIST ${r.macd.hist}  收盘 ${r.last_close}`);
}

function main() {
  const argv = process.argv.slice(2);
  if (!argv.length || argv[0] === '-h' || argv[0] === '--help') {
    console.log('用法: node demo.mjs <csv> [--label 名称] [--json out.json]');
    process.exit(argv.length ? 0 : 1);
  }
  const csv = argv[0];
  let label = '标的', jsonOut = null;
  for (let i = 1; i < argv.length; i++) {
    if (argv[i] === '--label') label = argv[++i];
    else if (argv[i] === '--json') jsonOut = argv[++i];
  }
  const klines = readCSV(csv);
  const res = analyze(klines);
  const summary = summarize(res, label);
  printSummary(summary);
  if (jsonOut) {
    fs.writeFileSync(jsonOut, JSON.stringify(summary, null, 2));
    console.log(`\n已保存结构化结果: ${jsonOut}`);
  }
}

if (import.meta.url === `file://${process.argv[1]}`) main();
