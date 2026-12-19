/**
 * TypeScript 类型检查样本：验证 packages/chanlun-node/index.d.ts 在 strict 模式下可用。
 * 仅做类型检查（tsc --noEmit），不参与运行时；运行时用例见 tests/test_node_api.mjs。
 */
import {
  analyze,
  analyzeCsv,
  parseCsvFile,
  version,
  type Analysis,
  type Kline,
  type Bi,
  type BiNode,
  type Zs,
  type Bsp,
  type LastDiv,
  type Div,
  type MacdOut,
  type Params,
  type Metrics,
  type AreaAll,
  type Segment,
  type Trend,
  type TrendLeg,
} from 'chanlun-engine';

const v: string = version();

const klines: Kline[] = parseCsvFile('examples/cxkj_daily.csv');
const manual: Kline[] = [
  { date: '2026-07-27', open: 49.0, high: 55.03, low: 38.11, close: 49.0, volume: 29901292 },
  { date: '2026-07-28', open: 45.22, high: 49.74, low: 45.21, close: 47.0 }, // volume 可省略
];

const a: Analysis = analyze(klines, '长鑫科技(688825) 日线');
const b: Analysis = analyzeCsv('examples/cxkj_daily.csv', '长鑫科技(688825) 日线');
const c: Analysis = analyze(manual); // label 可省略

const params: Params = a.params;
const divergenceRate: number = params.divergence_rate;
const minBiLen: number = params.min_bi_len;

const bi: Bi | undefined = a.bis[0];
if (bi) {
  const start: BiNode = bi.start;
  const dir: 'up' | 'down' = bi.dir;
  const nodeType: 'top' | 'bottom' = start.type;
  const rawIndex: number = start.raw_index;
  const kIdx: number = start.k_idx;
  const metrics: Metrics = bi.metrics;
  const areaAll: AreaAll = metrics.area_all;
  const signals: string[] = bi.signals;
  void dir; void nodeType; void rawIndex; void kIdx; void areaAll; void signals;
}

const zs: Zs | undefined = a.zss[0];
if (zs) {
  const { zg, zd, gg, dd, mid, start_k, end_k, start_dt, end_dt } = zs;
  const nums: number = zg + zd + gg + dd + mid + start_k + end_k;
  const dts: string = start_dt + end_dt;
  void nums; void dts;
}

const bsp: Bsp | undefined = a.bsp[0];
if (bsp) {
  const dir: 'buy' | 'sell' = bsp.dir;
  const kind: '1' | '2' | '3' = bsp.type;
  const confirmed: boolean = bsp.confirmed;
  const detail: string = bsp.detail;
  const stopPrice: number = bsp.stop_price;
  const status: 'valid' | 'invalidated' = bsp.status;
  const invDt: string | null = bsp.invalidated_dt;
  void dir; void kind; void confirmed; void detail; void stopPrice; void status; void invDt;
}

const segs: Segment[] = a.segs;
const firstSeg: Segment | undefined = segs[0];
if (firstSeg) {
  const segDir: 'up' | 'down' = firstSeg.dir;
  const segBasis: 'fx' | 'fx_gap' | 'tail' = firstSeg.basis;
  const segBis: number = firstSeg.bis;
  void segDir; void segBasis; void segBis;
}

const trend: Trend = a.trend;
const trendKind: 'uptrend' | 'downtrend' | 'consolidation' = trend.kind;
const legs: TrendLeg[] = trend.legs;
const legKind: 'up' | 'down' | 'overlap' = legs[0]?.kind ?? 'overlap';
void trendKind; void legKind;

const lastDiv: LastDiv | null = a.last_div;
if (lastDiv) {
  const divOk: boolean = lastDiv.divergence;
  const ratio: number = lastDiv.area_ratio;
  const comparable: boolean = lastDiv.comparable;
  void divOk; void ratio; void comparable;
}

const div: Div | null = a.div;
if (div) {
  const curBars: number = div.cur.bars;
  const prevMax: number = div.prev.max;
  const divComparable: boolean = div.comparable;
  void curBars; void prevMax; void divComparable;
}

const macd: MacdOut = a.macd;
const hist5: number[] = macd.hist5;
const counts: number = a.bars + a.merged_bars + a.fx_count;
void v; void b; void c; void hist5; void counts;

// @ts-expect-error v4.0.0 起移除无原文依据的 RSI 字段
const removedRsi = a.rsi;
void removedRsi;

// @ts-expect-error 输出 schema 为 snake_case，不存在 camelCase 别名 lastClose
const wrongKey = a.lastClose;

// @ts-expect-error 笔方向只能是 'up' | 'down'
const wrongDir: 'up' | 'down' = 'sideways';

// @ts-expect-error analyze 的第一个参数必须是 Kline 数组
analyze('examples/cxkj_daily.csv');

void wrongKey; void wrongDir;

export {};
