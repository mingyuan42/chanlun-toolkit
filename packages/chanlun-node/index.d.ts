/**
 * @chanlun/engine · 缠论结构引擎 TypeScript 类型声明（v3.1.0）
 *
 * 输出字段统一 snake_case，与 Rust 核心 / Python 接口 / examples/*.expected.json 一致。
 */

/** 输入 K 线（date 支持 "YYYY-MM-DD" 或 "YYYY-MM-DD HH:MM"，ISO 格式） */
export interface Kline {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

/** 引擎参数口径 */
export interface Params {
  /** 背驰阈值：柱峰比或面积比 ≤ 该值（另一指标需 ≤ 1.0） */
  divergence_rate: number;
  /** 二类买卖点回撤比上限 */
  max_bs2_rate: number;
  /** 严格笔：端点原始 K 线间隔下限（含端点共 min_bi_len + 1 根） */
  min_bi_len: number;
}

/** 笔端点（顶/底分型对应的原始 K 线极值） */
export interface BiNode {
  dt: string;
  price: number;
  type: 'top' | 'bottom';
  /** 原始 K 线索引（0 起） */
  raw_index: number;
  /** 合并后标准 K 线索引 */
  k_idx: number;
}

export interface AreaAll {
  red: number;
  green: number;
}

/** 笔力度指标 */
export interface Metrics {
  /** 幅度（%） */
  amp: number;
  /** 跨度（原始 K 线根数，闭区间） */
  bars: number;
  /** 同向 MACD 柱面积（上升笔取红柱，下跌笔取绿柱） */
  area: number;
  /** 同向柱峰极值 */
  peak: number;
  area_all: AreaAll;
}

/** 严格笔 */
export interface Bi {
  idx: number;
  start: BiNode;
  end: BiNode;
  dir: 'up' | 'down';
  high: number;
  low: number;
  /** 涨跌幅（%） */
  chg_pct: number;
  /** 触发的买卖点信号：1B/2B/3B/1S/2S/3S */
  signals: string[];
  metrics: Metrics;
}

/** 中枢 */
export interface Zs {
  /** 区间上沿 = min(三笔高点) */
  zg: number;
  /** 区间下沿 = max(三笔低点) */
  zd: number;
  /** 区间最高 = max(三笔高点 + 延伸笔高点) */
  gg: number;
  /** 区间最低 = min(三笔低点 + 延伸笔低点) */
  dd: number;
  /** 中轴 = (ZG + ZD) / 2 */
  mid: number;
  /** 起始笔索引 */
  start_k: number;
  /** 结束笔索引 */
  end_k: number;
  start_dt: string;
  end_dt: string;
  dir: 'up' | 'down';
}

/** 形态学买卖点 */
export interface Bsp {
  bi_idx: number;
  dir: 'buy' | 'sell';
  type: '1' | '2' | '3';
  /** 一买/二买/三买/一卖/二卖/三卖 */
  label: string;
  dt: string;
  price: number;
  raw_index: number;
  detail: string;
  /** 是否已被后续笔确认（bi_idx < 最后一笔） */
  confirmed: boolean;
}

/** 末段下跌笔背驰对照 */
export interface LastDiv {
  prev_dt: string;
  cur_dt: string;
  prev_low: number;
  cur_low: number;
  prev_area: number;
  cur_area: number;
  prev_peak: number;
  cur_peak: number;
  area_ratio: number;
  peak_ratio: number;
  divergence: boolean;
}

/** 笔区间 MACD 统计 */
export interface Seg {
  start: string;
  end: string;
  start_px: number;
  end_px: number;
  green: number;
  red: number;
  min: number;
  max: number;
  bars: number;
}

/** 末笔与前一同向笔的背驰观察 */
export interface Div {
  dir: 'up' | 'down';
  cur: Seg;
  prev: Seg;
  area_ratio: number;
  peak_ratio: number;
  new_extreme: boolean;
  divergent: boolean;
}

export interface MacdOut {
  dif: number;
  dea: number;
  hist: number;
  /** 最近 5 根 HIST 柱 */
  hist5: number[];
}

/** 完整分析结果 */
export interface Analysis {
  engine_version: string;
  params: Params;
  label: string;
  bars: number;
  start: string;
  end: string;
  last_close: number;
  max_high: number;
  min_low: number;
  merged_bars: number;
  fx_count: number;
  bis: Bi[];
  zss: Zs[];
  bsp: Bsp[];
  last_div: LastDiv | null;
  macd: MacdOut;
  div: Div | null;
}

/** 引擎版本号，如 "v3.1.0" */
export function version(): string;

/**
 * 分析 CSV 文件。
 * @param filePath CSV 路径（列：date,open,high,low,close,volume）
 * @param label 标的名称，默认 "标的"
 */
export function analyzeCsv(filePath: string, label?: string): Analysis;

/**
 * 分析 K 线数组。
 * @param klines K 线（ISO 日期，顺序不限，内部按时间升序）
 * @param label 标的名称，默认 "标的"
 */
export function analyze(klines: Kline[], label?: string): Analysis;

/** 读取并解析 CSV 文件为 K 线数组 */
export function parseCsvFile(filePath: string): Kline[];
