'use strict';

/**
 * @chanlun/engine · 缠论结构引擎（TypeScript/Node 接口）
 *
 * 原生插件由 crates/chanlun-node（Rust，napi-rs）编译，加载顺序：
 *   1. 本地开发产物：同目录 chanlun-node.<platformArchABI>.node（napi build --platform 生成）
 *      或 chanlun.node（scripts/build-bindings.sh 生成）
 *   2. 平台子包：@chanlun/engine-<platformArchABI>（npm 安装时由 optionalDependencies 自动拉取）
 * 原生层导出 analyzeCsvNative / analyzeKlinesNative / version；本文件补齐读 CSV 的便捷方法。
 */
const fs = require('node:fs');
const path = require('node:path');

/** 当前运行时的 platformArchABI，与 napi-rs 命名一致（darwin-arm64 / linux-x64-gnu / win32-x64-msvc …） */
function currentPlatformArchABI() {
  const { platform, arch } = process;
  if (platform === 'darwin') return `darwin-${arch === 'x64' ? 'x64' : 'arm64'}`;
  if (platform === 'win32') return `win32-${arch}-msvc`;
  if (platform === 'linux') {
    const report = typeof process.report?.getReport === 'function' ? process.report.getReport() : null;
    const isMusl = !(report && report.header && report.header.glibcVersionRuntime);
    return `linux-${arch}-${isMusl ? 'musl' : 'gnu'}`;
  }
  return `${platform}-${arch}`;
}

function loadNative() {
  const abi = currentPlatformArchABI();
  const localCandidates = [
    path.join(__dirname, `chanlun-node.${abi}.node`),
    path.join(__dirname, 'chanlun.node'),
  ];
  for (const p of localCandidates) {
    if (fs.existsSync(p)) return require(p);
  }
  const pkg = `@chanlun/engine-${abi}`;
  try {
    return require(pkg);
  } catch (e) {
    throw new Error(
      `未找到 @chanlun/engine 的原生插件（当前平台 ${abi}）。` +
        `请确认平台包 ${pkg} 已安装（正常情况下由 optionalDependencies 自动安装）；` +
        '或在仓库本地构建：cd packages/chanlun-node && npm run build（需要 Rust 工具链）。' +
        `原始错误：${e && e.message}`
    );
  }
}

const native = loadNative();

/** 引擎版本号，如 "v3.2.0" */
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

module.exports = { analyze, analyzeCsv, parseCsvFile, version, currentPlatformArchABI };
