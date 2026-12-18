'use strict';

/**
 * chanlun-engine · 缠论结构引擎（TypeScript/Node 接口）
 *
 * 加载同目录的 napi-rs 原生插件 chanlun.node（由 crates/chanlun-node 构建，脚本 scripts/build-bindings.sh）。
 * 原生层导出三个绑定：analyzeCsvNative / analyzeKlinesNative / version；本文件补齐读 CSV 的便捷方法。
 */
const fs = require('node:fs');
const path = require('node:path');

function loadNative() {
  const candidates = [
    // 平台专用产物（可选，便于同包内多 ABI 并存）
    path.join(__dirname, `chanlun.${process.platform}-${process.arch}.node`),
    path.join(__dirname, 'chanlun.node'),
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) return require(p);
  }
  throw new Error(
    '未找到原生插件 chanlun.node。请先构建：bash scripts/build-bindings.sh（需要 Rust 工具链），' +
      '或安装 Release 附件中对应平台的预编译包。'
  );
}

const native = loadNative();

/** 引擎版本号，如 "v3.0.0" */
function version() {
  return native.version();
}

/**
 * 读取 CSV 文件（列：date,open,high,low,close,volume；允许 UTF-8 BOM 与 CRLF）并解析为 K 线数组。
 * @param {string} filePath
 * @returns {Kline[]}
 */
function parseCsvFile(filePath) {
  let txt = fs.readFileSync(filePath, 'utf8');
  if (txt.charCodeAt(0) === 0xfeff) txt = txt.slice(1);
  const lines = txt.split(/\r?\n/).filter((l) => l.trim() !== '');
  if (lines.length === 0) throw new Error('CSV 为空: ' + filePath);
  const head = lines[0].split(',').map((h) => h.trim().toLowerCase());
  const idx = (name) => {
    const i = head.indexOf(name);
    if (i < 0) throw new Error(`CSV 缺少 ${name} 列，实际表头: ${head.join(',')}`);
    return i;
  };
  const iDate = idx('date');
  const iOpen = idx('open');
  const iHigh = idx('high');
  const iLow = idx('low');
  const iClose = idx('close');
  const iVol = head.indexOf('volume');
  const num = (v, ln) => {
    const x = Number(v);
    if (!Number.isFinite(x)) throw new Error(`第 ${ln} 行数值解析失败: ${v}`);
    return x;
  };
  return lines.slice(1).map((line, k) => {
    const v = line.split(',').map((s) => s.trim());
    const ln = k + 2;
    return {
      date: v[iDate],
      open: num(v[iOpen], ln),
      high: num(v[iHigh], ln),
      low: num(v[iLow], ln),
      close: num(v[iClose], ln),
      volume: iVol >= 0 ? Number(v[iVol]) || 0 : 0,
    };
  });
}

/**
 * 分析 CSV 文件。
 * @param {string} filePath
 * @param {string} [label="标的"]
 * @returns {Analysis}
 */
function analyzeCsv(filePath, label = '标的') {
  return native.analyzeCsvNative(String(filePath), String(label));
}

/**
 * 分析 K 线数组（由调用方自行取数，如行情 API）。
 * @param {Kline[]} klines
 * @param {string} [label="标的"]
 * @returns {Analysis}
 */
function analyze(klines, label = '标的') {
  if (!Array.isArray(klines)) throw new TypeError('analyze(klines, label) 的第一个参数必须是 K 线数组');
  return native.analyzeKlinesNative(JSON.stringify(klines), String(label));
}

module.exports = { analyze, analyzeCsv, parseCsvFile, version };
