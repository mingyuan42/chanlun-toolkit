//! # chanlun-core · 缠论结构引擎（Rust 核心）
//!
//! 单一实现，供 Python（PyO3）与 TypeScript/Node（napi-rs）两种接口复用。
//! 算法口径为 v2.1（与历史 Python / JavaScript 双引擎逐字段一致的语义）：
//!
//! 1. **K 线包含处理**：相邻包含合并，方向由前两根非包含 K 线判定，端点取原始 K 线真实极值；
//! 2. **分型**：标准 K 线上的顶/底分型；
//! 3. **严格笔**：端点原始 K 线间隔 ≥ `min_bi_len`（默认 4，含端点共 5 根）、顶底交替、同向更极端则延伸端点；
//! 4. **中枢**：三笔重叠成枢（`ZG=min(高)` / `ZD=max(低)`），后续笔与 `[ZD, ZG]` 有重叠则延伸，记录 `GG/DD`；
//! 5. **笔力度**：同向 MACD 柱面积、柱峰极值、幅度、跨度；
//! 6. **背驰**：双指标（面积比 + 柱峰比，阈值 `divergence_rate=0.9`）；
//! 7. **形态学买卖点**：一类=创新极值+背驰；二类=一类后回抽不破前极值；三类=离开中枢后的首次回抽不回中枢（每个中枢仅判定一次）。
//!
//! 入口：[`analyze_klines`]、[`analyze_csv_str`]、[`analyze_csv`]。输出结构 [`Analysis`]，字段命名 snake_case，与
//! `examples/*.expected.json`、Python Skill 的 narrative / build_report 链路一致。

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

pub const ENGINE_VERSION: &str = "v3.1.0";

/* ============================ 参数与输入 ============================ */

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Params {
    /// 背驰阈值：柱峰比或面积比 ≤ 该值（另一个指标需 ≤ 1.0）
    pub divergence_rate: f64,
    /// 二类买卖点回撤比上限
    pub max_bs2_rate: f64,
    /// 严格笔：端点原始 K 线间隔下限（含端点共 min_bi_len + 1 根）
    pub min_bi_len: usize,
}

impl Default for Params {
    fn default() -> Self {
        Self { divergence_rate: 0.9, max_bs2_rate: 0.9999, min_bi_len: 4 }
    }
}

/// 输入 K 线。`date` 支持 `YYYY-MM-DD` 或 `YYYY-MM-DD HH:MM`（ISO 格式，升序排列）。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Kline {
    pub date: String,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    #[serde(default)]
    pub volume: f64,
}

/* ============================ 输出结构 ============================ */

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BiNode {
    pub dt: String,
    pub price: f64,
    #[serde(rename = "type")]
    pub knot: String,
    pub raw_index: usize,
    pub k_idx: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AreaAll {
    pub red: f64,
    pub green: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Metrics {
    pub amp: f64,
    pub bars: usize,
    pub area: f64,
    pub peak: f64,
    pub area_all: AreaAll,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Bi {
    pub idx: usize,
    pub start: BiNode,
    pub end: BiNode,
    pub dir: String,
    pub high: f64,
    pub low: f64,
    pub chg_pct: f64,
    pub signals: Vec<String>,
    pub metrics: Metrics,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Zs {
    pub zg: f64,
    pub zd: f64,
    pub gg: f64,
    pub dd: f64,
    pub mid: f64,
    pub start_k: usize,
    pub end_k: usize,
    pub start_dt: String,
    pub end_dt: String,
    pub dir: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Bsp {
    pub bi_idx: usize,
    pub dir: String,
    #[serde(rename = "type")]
    pub kind: String,
    pub label: String,
    pub dt: String,
    pub price: f64,
    pub raw_index: usize,
    pub detail: String,
    pub confirmed: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LastDiv {
    pub prev_dt: String,
    pub cur_dt: String,
    pub prev_low: f64,
    pub cur_low: f64,
    pub prev_area: f64,
    pub cur_area: f64,
    pub prev_peak: f64,
    pub cur_peak: f64,
    pub area_ratio: f64,
    pub peak_ratio: f64,
    pub divergence: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Seg {
    pub start: String,
    pub end: String,
    pub start_px: f64,
    pub end_px: f64,
    pub green: f64,
    pub red: f64,
    pub min: f64,
    pub max: f64,
    pub bars: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Div {
    pub dir: String,
    pub cur: Seg,
    pub prev: Seg,
    pub area_ratio: f64,
    pub peak_ratio: f64,
    pub new_extreme: bool,
    pub divergent: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MacdOut {
    pub dif: f64,
    pub dea: f64,
    pub hist: f64,
    pub hist5: Vec<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Analysis {
    pub engine_version: String,
    pub params: Params,
    pub label: String,
    pub bars: usize,
    pub start: String,
    pub end: String,
    pub last_close: f64,
    pub max_high: f64,
    pub min_low: f64,
    pub merged_bars: usize,
    pub fx_count: usize,
    pub bis: Vec<Bi>,
    pub zss: Vec<Zs>,
    pub bsp: Vec<Bsp>,
    pub last_div: Option<LastDiv>,
    pub macd: MacdOut,
    pub div: Option<Div>,
}

/* ============================ 内部中间结构 ============================ */

#[derive(Debug, Clone)]
#[allow(dead_code)]
struct Merged {
    h: f64,
    l: f64,
    hi_idx: usize,
    lo_idx: usize,
    raw_start: usize,
    raw_end: usize,
}

#[derive(Debug, Clone)]
struct Fx {
    k_idx: usize,
    kind: &'static str, // "top" | "bottom"
    h: f64,
    l: f64,
}

#[derive(Debug, Clone)]
struct Fractal {
    k_idx: usize,
    kind: &'static str,
    price: f64,
    raw_index: usize,
    dt: String,
}

/* ============================ 数值工具 ============================ */

/// 四舍五入到 n 位小数。
/// 采用定点十进制格式化再解析（对二进制真值做 round-half-even），与 Python `round(x, n)` 一致；
/// 注意不要用 `(x * 10^n).round() / 10^n`：`57.755` 这类值先乘会把二进制误差放大成恰好 .5 而进位。
#[inline]
pub fn round_to(x: f64, n: i32) -> f64 {
    format!("{:.*}", n as usize, x).parse::<f64>().unwrap_or(x)
}

/// 以 Python `repr(float)` 风格输出数字（整数补 `.0`），用于 detail 文案
fn fmt_num(x: f64) -> String {
    if x.fract() == 0.0 {
        format!("{:.1}", x)
    } else {
        format!("{}", x)
    }
}

/// 非零保护：等价于 Python `x or 1e-9`
#[inline]
fn nz(x: f64) -> f64 {
    if x == 0.0 {
        1e-9
    } else {
        x
    }
}

/// 日期时间归一化为 `YYYY-MM-DD HH:MM`
fn norm_dt(s: &str) -> String {
    let t = s.trim().replace('/', "-").replace('T', " ");
    if t.len() >= 16 {
        t[..16].to_string()
    } else if t.len() == 10 {
        format!("{} 00:00", t)
    } else {
        t
    }
}

/* ============================ 1. 包含处理 ============================ */

fn merge_kline(klines: &[Kline]) -> Vec<Merged> {
    let mut merged: Vec<Merged> = Vec::with_capacity(klines.len());
    for (idx, k) in klines.iter().enumerate() {
        let cur = Merged { h: k.high, l: k.low, hi_idx: idx, lo_idx: idx, raw_start: idx, raw_end: idx };
        if merged.is_empty() {
            merged.push(cur);
            continue;
        }
        let n = merged.len();
        let contain = {
            let p = &merged[n - 1];
            (cur.h >= p.h && cur.l <= p.l) || (cur.h <= p.h && cur.l >= p.l)
        };
        if !contain {
            merged.push(cur);
            continue;
        }
        // 方向由前两根非包含 K 线决定：前一根相对前前一根向上则取高高，否则取低低
        let prev2 = if n >= 2 { Some((merged[n - 2].h, merged[n - 2].l)) } else { None };
        let prev = &mut merged[n - 1];
        let up = match prev2 {
            None => cur.h > prev.h,
            Some((h2, l2)) => {
                if prev.h != h2 {
                    prev.h > h2
                } else {
                    prev.l > l2
                }
            }
        };
        if up {
            if cur.h > prev.h {
                prev.h = cur.h;
                prev.hi_idx = cur.hi_idx;
            }
            if cur.l > prev.l {
                prev.l = cur.l;
                prev.lo_idx = cur.lo_idx;
            }
        } else {
            if cur.l < prev.l {
                prev.l = cur.l;
                prev.lo_idx = cur.lo_idx;
            }
            if cur.h < prev.h {
                prev.h = cur.h;
                prev.hi_idx = cur.hi_idx;
            }
        }
        prev.raw_end = cur.raw_end;
    }
    merged
}

/* ============================ 2. 分型 ============================ */

fn find_fenxing(mk: &[Merged]) -> Vec<Fx> {
    let mut fx = Vec::new();
    if mk.len() < 3 {
        return fx;
    }
    for i in 1..mk.len() - 1 {
        let (a, b, c) = (&mk[i - 1], &mk[i], &mk[i + 1]);
        if b.h > a.h && b.h > c.h && b.l > a.l && b.l > c.l {
            fx.push(Fx { k_idx: i, kind: "top", h: b.h, l: b.l });
        } else if b.h < a.h && b.h < c.h && b.l < a.l && b.l < c.l {
            fx.push(Fx { k_idx: i, kind: "bottom", h: b.h, l: b.l });
        }
    }
    fx
}

/* ============================ 3. 严格笔 ============================ */

fn build_bi(mk: &[Merged], fx: &[Fx], dts: &[String], params: &Params) -> Vec<Bi> {
    let min_gap = params.min_bi_len;
    let fractals: Vec<Fractal> = fx
        .iter()
        .map(|f| {
            let k = &mk[f.k_idx];
            let raw_index = if f.kind == "top" { k.hi_idx } else { k.lo_idx };
            let price = round_to(if f.kind == "top" { f.h } else { f.l }, 2);
            Fractal { k_idx: f.k_idx, kind: f.kind, price, raw_index, dt: dts[raw_index].clone() }
        })
        .collect();

    let mut seq: Vec<Fractal> = Vec::new();
    for f in fractals {
        if seq.is_empty() {
            seq.push(f);
            continue;
        }
        let last = seq.last().unwrap().clone();
        if f.kind == last.kind {
            let more_extreme = (f.kind == "top" && f.price > last.price)
                || (f.kind == "bottom" && f.price < last.price);
            if more_extreme {
                *seq.last_mut().unwrap() = f;
            }
            continue;
        }
        let sep = (f.raw_index as i64 - last.raw_index as i64).unsigned_abs() as usize;
        let price_ok = if f.kind == "top" { f.price > last.price } else { f.price < last.price };
        if sep >= min_gap && price_ok {
            seq.push(f);
        }
    }

    let mut bis = Vec::new();
    for i in 0..seq.len().saturating_sub(1) {
        let a = &seq[i];
        let b = &seq[i + 1];
        let high = if a.price > b.price { a.price } else { b.price };
        let low = if a.price < b.price { a.price } else { b.price };
        bis.push(Bi {
            idx: i,
            start: BiNode { dt: a.dt.clone(), price: a.price, knot: a.kind.to_string(), raw_index: a.raw_index, k_idx: a.k_idx },
            end: BiNode { dt: b.dt.clone(), price: b.price, knot: b.kind.to_string(), raw_index: b.raw_index, k_idx: b.k_idx },
            dir: if a.kind == "bottom" { "up".to_string() } else { "down".to_string() },
            high,
            low,
            chg_pct: round_to((b.price / a.price - 1.0) * 100.0, 2),
            signals: Vec::new(),
            metrics: Metrics { amp: 0.0, bars: 0, area: 0.0, peak: 0.0, area_all: AreaAll { red: 0.0, green: 0.0 } },
        });
    }
    bis
}

/* ============================ 4. 中枢 ============================ */

fn find_zhongshu(bis: &[Bi]) -> Vec<Zs> {
    let mut zss = Vec::new();
    let mut i = 0usize;
    while i + 2 < bis.len() {
        let (b1, b2, b3) = (&bis[i], &bis[i + 1], &bis[i + 2]);
        let zg = round_to(b1.high.min(b2.high).min(b3.high), 2);
        let zd = round_to(b1.low.max(b2.low).max(b3.low), 2);
        if zg > zd {
            let mut zs = Zs {
                zg,
                zd,
                gg: round_to(b1.high.max(b2.high).max(b3.high), 2),
                dd: round_to(b1.low.min(b2.low).min(b3.low), 2),
                mid: round_to((zg + zd) / 2.0, 2),
                start_k: i,
                end_k: i + 2,
                start_dt: b1.start.dt.clone(),
                end_dt: b3.end.dt.clone(),
                dir: if b1.dir == "down" { "up".to_string() } else { "down".to_string() },
            };
            let mut j = i + 3;
            while j < bis.len() && bis[j].high >= zd && bis[j].low <= zg {
                if bis[j].high > zs.gg {
                    zs.gg = round_to(bis[j].high, 2);
                }
                if bis[j].low < zs.dd {
                    zs.dd = round_to(bis[j].low, 2);
                }
                zs.end_k = j;
                zs.end_dt = bis[j].end.dt.clone();
                j += 1;
            }
            zss.push(zs);
            i = j;
        } else {
            i += 1;
        }
    }
    zss
}

/* ============================ 5. MACD 与笔力度 ============================ */

/// EMA（adjust=False）：`ema[0] = x[0]`，`ema[i] = alpha*x[i] + (1-alpha)*ema[i-1]`
fn ema(xs: &[f64], span: usize) -> Vec<f64> {
    let alpha = 2.0 / (span as f64 + 1.0);
    let mut out = Vec::with_capacity(xs.len());
    let mut prev = 0.0;
    for (i, &x) in xs.iter().enumerate() {
        let v = if i == 0 { x } else { alpha * x + (1.0 - alpha) * prev };
        out.push(v);
        prev = v;
    }
    out
}

pub struct Macd {
    pub dif: Vec<f64>,
    pub dea: Vec<f64>,
    pub hist: Vec<f64>,
}

pub fn macd(closes: &[f64], fast: usize, slow: usize, sig: usize) -> Macd {
    let emaf = ema(closes, fast);
    let emas = ema(closes, slow);
    let dif: Vec<f64> = emaf.iter().zip(emas.iter()).map(|(a, b)| a - b).collect();
    let dea = ema(&dif, sig);
    let hist: Vec<f64> = dif.iter().zip(dea.iter()).map(|(d, e)| (d - e) * 2.0).collect();
    Macd { dif, dea, hist }
}

fn attach_bi_metrics(bis: &mut [Bi], hist: &[f64]) {
    for b in bis.iter_mut() {
        let si = b.start.raw_index.min(b.end.raw_index);
        let ei = b.start.raw_index.max(b.end.raw_index);
        let mut red_area = 0.0;
        let mut green_area = 0.0;
        let mut red_peak = 0.0f64;
        let mut green_peak = 0.0f64;
        if ei < hist.len() {
            for &h in &hist[si..=ei] {
                if h >= 0.0 {
                    red_area += h;
                    if h > red_peak {
                        red_peak = h;
                    }
                } else {
                    green_area += -h;
                    if -h > green_peak {
                        green_peak = -h;
                    }
                }
            }
        }
        let amp = (b.end.price - b.start.price).abs() / b.start.price * 100.0;
        let area = if b.dir == "up" { red_area } else { green_area };
        let peak = if b.dir == "up" { red_peak } else { green_peak };
        b.metrics = Metrics {
            amp: round_to(amp, 2),
            bars: ei - si + 1,
            area: round_to(area, 2),
            peak: round_to(peak, 3),
            area_all: AreaAll { red: round_to(red_area, 2), green: round_to(green_area, 2) },
        };
    }
}

/* ============================ 6. 形态学买卖点 ============================ */

fn detect_bsp(bis: &mut [Bi], zss: &[Zs], params: &Params) -> Vec<Bsp> {
    let last_bi_idx = bis.len().saturating_sub(1);
    let mut bsp: Vec<Bsp> = Vec::new();

    // 三类买卖点候选：每个中枢唯一触发点 i = end_k + 1（离开笔 end_k，回抽笔 end_k+1）
    let mut tri_buy: HashMap<usize, usize> = HashMap::new();
    let mut tri_sell: HashMap<usize, usize> = HashMap::new();
    for (zi, z) in zss.iter().enumerate() {
        let e = z.end_k;
        if e + 1 >= bis.len() {
            continue;
        }
        let out_bi = &bis[e];
        let back_bi = &bis[e + 1];
        if out_bi.dir == "down" && out_bi.low < z.zd && back_bi.dir == "up" && back_bi.high < z.zd {
            tri_sell.entry(e + 1).or_insert(zi);
        }
        if out_bi.dir == "up" && out_bi.high > z.zg && back_bi.dir == "down" && back_bi.low > z.zg {
            tri_buy.entry(e + 1).or_insert(zi);
        }
    }

    // 为避免借用冲突：买卖点先写入临时列表，循环结束后统一回填 signals 与 confirmed。
    // 但二类买卖点依赖「前一 hing 同向笔是否已触发一类」——该状态必须在检测到一类时立即置位
    // （等价于旧实现里当场 b['signals'].append('1B')，后续迭代读取 prev_same['signals']）。
    let mut events: Vec<(usize, String, String, String, String, &'static str)> = Vec::new(); // (bi_idx, dir, type, label, detail, signal)
    let mut has_1b = vec![false; bis.len()];
    let mut has_1s = vec![false; bis.len()];

    for i in 0..bis.len() {
        let dir = bis[i].dir.clone();
        let low = bis[i].low;
        let high = bis[i].high;
        let area = bis[i].metrics.area;
        let peak = bis[i].metrics.peak;
        let amp = bis[i].metrics.amp;
        let prev_same = if i >= 2 { Some(i - 2) } else { None };

        if dir == "down" {
            // —— 一类买点：创新低 + 底背驰
            if let Some(pi) = prev_same {
                let p = &bis[pi];
                let p_dir = p.dir.clone();
                let p_low = p.low;
                let p_area = p.metrics.area;
                let p_peak = p.metrics.peak;
                let p_has_1b = has_1b[pi];
                if p_dir == "down" && low < p_low - 1e-9 {
                    let area_ratio = area / nz(p_area);
                    let peak_ratio = peak / nz(p_peak);
                    let divergent = (peak_ratio <= params.divergence_rate && area_ratio <= 1.0)
                        || (area_ratio <= params.divergence_rate && peak_ratio <= 1.0);
                    if divergent {
                        events.push((
                            i,
                            "buy".to_string(),
                            "1".to_string(),
                            "一买".to_string(),
                            format!(
                                "创新低 {} < {}；柱峰比 {:.2}、面积比 {:.2}",
                                fmt_num(low),
                                fmt_num(p_low),
                                peak_ratio,
                                area_ratio
                            ),
                            "1B",
                        ));
                        has_1b[i] = true;
                    }
                }
                // —— 二类买点：一买后回踩不破一买低点
                if p_dir == "down" && p_has_1b && low > p_low {
                    let break_amp = bis[i - 1].metrics.amp;
                    let retrace = amp / nz(break_amp);
                    if retrace <= params.max_bs2_rate {
                        events.push((
                            i,
                            "buy".to_string(),
                            "2".to_string(),
                            "二买".to_string(),
                            format!("一买后回踩 {} 不破前低 {}；回撤比 {:.2}", fmt_num(low), fmt_num(p_low), retrace),
                            "2B",
                        ));
                    }
                }
            }
            // —— 三类买点
            if let Some(&zi) = tri_buy.get(&i) {
                let zg = zss[zi].zg;
                events.push((
                    i,
                    "buy".to_string(),
                    "3".to_string(),
                    "三买".to_string(),
                    format!("离开中枢 ZG {} 后回抽 {} 不回中枢", fmt_num(zg), fmt_num(low)),
                    "3B",
                ));
            }
        } else {
            // —— 一类卖点：创新高 + 顶背驰
            if let Some(pi) = prev_same {
                let p = &bis[pi];
                let p_dir = p.dir.clone();
                let p_high = p.high;
                let p_area = p.metrics.area;
                let p_peak = p.metrics.peak;
                let p_has_1s = has_1s[pi];
                if p_dir == "up" && high > p_high + 1e-9 {
                    let area_ratio = area / nz(p_area);
                    let peak_ratio = peak / nz(p_peak);
                    let divergent = (peak_ratio <= params.divergence_rate && area_ratio <= 1.0)
                        || (area_ratio <= params.divergence_rate && peak_ratio <= 1.0);
                    if divergent {
                        events.push((
                            i,
                            "sell".to_string(),
                            "1".to_string(),
                            "一卖".to_string(),
                            format!(
                                "创新高 {} > {}；柱峰比 {:.2}、面积比 {:.2}",
                                fmt_num(high),
                                fmt_num(p_high),
                                peak_ratio,
                                area_ratio
                            ),
                            "1S",
                        ));
                        has_1s[i] = true;
                    }
                }
                // —— 二类卖点：一卖后反抽不过一卖高点
                if p_dir == "up" && p_has_1s && high < p_high {
                    let break_amp = bis[i - 1].metrics.amp;
                    let retrace = amp / nz(break_amp);
                    if retrace <= params.max_bs2_rate {
                        events.push((
                            i,
                            "sell".to_string(),
                            "2".to_string(),
                            "二卖".to_string(),
                            format!("一卖后反抽 {} 不过前高 {}；回撤比 {:.2}", fmt_num(high), fmt_num(p_high), retrace),
                            "2S",
                        ));
                    }
                }
            }
            // —— 三类卖点
            if let Some(&zi) = tri_sell.get(&i) {
                let zd = zss[zi].zd;
                events.push((
                    i,
                    "sell".to_string(),
                    "3".to_string(),
                    "三卖".to_string(),
                    format!("离开中枢 ZD {} 后反抽 {} 不回中枢", fmt_num(zd), fmt_num(high)),
                    "3S",
                ));
            }
        }
    }

    // 按笔序回填（同一笔内保持 一类→二类→三类 的自然顺序）
    // events 按 i 递增生成；同一 i 的顺序即 push 顺序
    for (i, dr, kind, label, detail, sig) in events {
        bis[i].signals.push(sig.to_string());
        let node = &bis[i].end;
        bsp.push(Bsp {
            bi_idx: i,
            dir: dr,
            kind,
            label,
            dt: node.dt.clone(),
            price: node.price,
            raw_index: node.raw_index,
            detail,
            confirmed: i < last_bi_idx,
        });
    }
    bsp
}

/* ============================ 7. 背驰对照 ============================ */

fn find_last_divergence(bis: &[Bi]) -> Option<LastDiv> {
    let down: Vec<&Bi> = bis.iter().filter(|b| b.dir == "down").collect();
    if down.len() < 2 {
        return None;
    }
    let mut cur_idx = down.len() - 1;
    for i in (1..down.len()).rev() {
        if down[..i].iter().all(|d| down[i].low <= d.low) {
            cur_idx = i;
            break;
        }
    }
    let cur = down[cur_idx];
    let prev = down[cur_idx.saturating_sub(1)];
    let area_ratio = cur.metrics.area / nz(prev.metrics.area);
    let peak_ratio = cur.metrics.peak / nz(prev.metrics.peak);
    let divergence = (cur.low <= prev.low && peak_ratio <= 0.9 && area_ratio <= 1.0)
        || (area_ratio <= 0.9 && peak_ratio <= 1.0);
    Some(LastDiv {
        prev_dt: prev.end.dt.clone(),
        cur_dt: cur.end.dt.clone(),
        prev_low: prev.low,
        cur_low: cur.low,
        prev_area: prev.metrics.area,
        cur_area: cur.metrics.area,
        prev_peak: prev.metrics.peak,
        cur_peak: cur.metrics.peak,
        area_ratio: round_to(area_ratio, 2),
        peak_ratio: round_to(peak_ratio, 2),
        divergence,
    })
}

fn seg_of(b: &Bi, hist: &[f64]) -> Seg {
    let si = b.start.raw_index.min(b.end.raw_index);
    let ei = b.start.raw_index.max(b.end.raw_index);
    let hs: &[f64] = if ei < hist.len() { &hist[si..=ei] } else { &[] };
    let mut green = 0.0;
    let mut red = 0.0;
    let mut mn = 0.0f64;
    let mut mx = 0.0f64;
    for &x in hs {
        if x < 0.0 {
            green += x.abs();
        }
        if x > 0.0 {
            red += x;
        }
        if x < mn {
            mn = x;
        }
        if x > mx {
            mx = x;
        }
    }
    Seg {
        start: b.start.dt.clone(),
        end: b.end.dt.clone(),
        start_px: b.start.price,
        end_px: b.end.price,
        green: round_to(green, 2),
        red: round_to(red, 2),
        min: round_to(mn, 3),
        max: round_to(mx, 3),
        bars: hs.len(),
    }
}

fn build_div(bis: &[Bi], hist: &[f64]) -> Option<Div> {
    if bis.len() < 3 {
        return None;
    }
    let last = bis.last().unwrap();
    let prev = bis[..bis.len() - 1].iter().rev().find(|b| b.dir == last.dir)?;
    let cur_seg = seg_of(last, hist);
    let prev_seg = seg_of(prev, hist);
    let area_ratio = last.metrics.area / nz(prev.metrics.area);
    let peak_ratio = last.metrics.peak / nz(prev.metrics.peak);
    let divergent = (peak_ratio <= 0.9 && area_ratio <= 1.0) || (area_ratio <= 0.9 && peak_ratio <= 1.0);
    let new_extreme = if last.dir == "down" {
        last.low < prev.low - 1e-9
    } else {
        last.high > prev.high + 1e-9
    };
    Some(Div {
        dir: last.dir.clone(),
        cur: cur_seg,
        prev: prev_seg,
        area_ratio: round_to(area_ratio, 2),
        peak_ratio: round_to(peak_ratio, 2),
        new_extreme,
        divergent,
    })
}

/* ============================ 对外入口 ============================ */

/// 用已解析的 K 线运行完整分析；`label` 为标的名称，`params` 为 `None` 时用默认口径。
pub fn analyze_klines(klines: &[Kline], label: &str, params: Option<Params>) -> Result<Analysis, String> {
    if klines.is_empty() {
        return Err("K线为空：至少需要 1 根 K 线".to_string());
    }
    let params = params.unwrap_or_default();

    // 按时间升序（稳定排序；YYYY-MM-DD[ HH:MM] 字典序与时间序一致）
    let mut kl: Vec<Kline> = klines.to_vec();
    kl.sort_by(|a, b| norm_dt(&a.date).cmp(&norm_dt(&b.date)));

    let dts: Vec<String> = kl.iter().map(|k| norm_dt(&k.date)).collect();
    let closes: Vec<f64> = kl.iter().map(|k| k.close).collect();

    let mk = merge_kline(&kl);
    let fx = find_fenxing(&mk);
    let mut bis = build_bi(&mk, &fx, &dts, &params);
    let m = macd(&closes, 12, 26, 9);
    attach_bi_metrics(&mut bis, &m.hist);
    let zss = find_zhongshu(&bis);
    let bsp = detect_bsp(&mut bis, &zss, &params);
    let last_div = find_last_divergence(&bis);
    let div = build_div(&bis, &m.hist);

    let n = kl.len();
    let last_i = n - 1;
    let hist5: Vec<f64> = m.hist[n.saturating_sub(5)..].iter().map(|&x| round_to(x, 3)).collect();
    let max_high = kl.iter().map(|k| k.high).fold(f64::NEG_INFINITY, f64::max);
    let min_low = kl.iter().map(|k| k.low).fold(f64::INFINITY, f64::min);

    Ok(Analysis {
        engine_version: ENGINE_VERSION.to_string(),
        params,
        label: label.to_string(),
        bars: n,
        start: dts[0][..10.min(dts[0].len())].to_string(),
        end: dts[last_i][..10.min(dts[last_i].len())].to_string(),
        last_close: round_to(kl[last_i].close, 2),
        max_high: round_to(max_high, 2),
        min_low: round_to(min_low, 2),
        merged_bars: mk.len(),
        fx_count: fx.len(),
        bis,
        zss,
        bsp,
        last_div,
        macd: MacdOut {
            dif: round_to(m.dif[last_i], 3),
            dea: round_to(m.dea[last_i], 3),
            hist: round_to(m.hist[last_i], 3),
            hist5,
        },
        div,
    })
}

/// 解析 CSV 文本：表头需含 `date,open,high,low,close`（`volume` 可选），允许 UTF-8 BOM 与 CRLF。
pub fn parse_csv(content: &str) -> Result<Vec<Kline>, String> {
    let txt = content.trim_start_matches('\u{feff}');
    let mut lines = txt.split('\n').map(|l| l.trim_end_matches('\r')).filter(|l| !l.trim().is_empty());
    let header_line = lines.next().ok_or_else(|| "CSV 为空".to_string())?;
    let head: Vec<String> = header_line.split(',').map(|h| h.trim().trim_start_matches('\u{feff}').to_lowercase()).collect();
    let col = |name: &str| head.iter().position(|h| h == name);
    let i_date = col("date").ok_or_else(|| format!("CSV 缺少 date 列，实际表头: {:?}", head))?;
    let i_open = col("open").ok_or_else(|| "CSV 缺少 open 列".to_string())?;
    let i_high = col("high").ok_or_else(|| "CSV 缺少 high 列".to_string())?;
    let i_low = col("low").ok_or_else(|| "CSV 缺少 low 列".to_string())?;
    let i_close = col("close").ok_or_else(|| "CSV 缺少 close 列".to_string())?;
    let i_vol = col("volume");

    let mut out = Vec::new();
    for (ln, line) in lines.enumerate() {
        let v: Vec<&str> = line.split(',').map(|x| x.trim()).collect();
        let get = |i: usize| -> Result<f64, String> {
            v.get(i)
                .ok_or_else(|| format!("第 {} 行列数不足", ln + 2))?
                .parse::<f64>()
                .map_err(|_| format!("第 {} 行数值解析失败: {:?}", ln + 2, v.get(i)))
        };
        let date = v.get(i_date).ok_or_else(|| format!("第 {} 行缺少日期", ln + 2))?.to_string();
        out.push(Kline {
            date,
            open: get(i_open)?,
            high: get(i_high)?,
            low: get(i_low)?,
            close: get(i_close)?,
            volume: match i_vol {
                Some(i) => v.get(i).and_then(|s| s.parse::<f64>().ok()).unwrap_or(0.0),
                None => 0.0,
            },
        });
    }
    Ok(out)
}

/// 从 CSV 文本运行分析
pub fn analyze_csv_str(csv: &str, label: &str) -> Result<Analysis, String> {
    let klines = parse_csv(csv)?;
    analyze_klines(&klines, label, None)
}

/// 从 CSV 文件运行分析
pub fn analyze_csv(path: &str, label: &str) -> Result<Analysis, String> {
    let content = std::fs::read_to_string(path).map_err(|e| format!("读取 CSV 失败 {}: {}", path, e))?;
    analyze_csv_str(&content, label)
}

/// 文本摘要（供 CLI / Skill 复核使用）
pub fn summary_text(r: &Analysis) -> String {
    let mut s = String::new();
    s.push_str(&format!("\n{}\n{}  共{}根K线  {} ~ {}  [引擎 {}]\n", "=".repeat(60), r.label, r.bars, r.start, r.end, r.engine_version));
    s.push_str(&format!("最新收盘: {}  区间最高: {}  区间最低: {}\n", r.last_close, r.max_high, r.min_low));
    s.push_str(&format!(
        "[合并K线] {}根  [分型] {}个  [严格笔] {}笔  [中枢] {}个  [买卖点] {}个\n",
        r.merged_bars, r.fx_count, r.bis.len(), r.zss.len(), r.bsp.len()
    ));
    s.push_str("\n--- 笔序列（最近12笔）---\n");
    for b in r.bis.iter().rev().take(12).collect::<Vec<_>>().into_iter().rev() {
        let sig = if b.signals.is_empty() { "-".to_string() } else { b.signals.join("/") };
        s.push_str(&format!(
            "  {} {:6} {:6.2}  →  {} {:6} {:6.2}  [{}] {:+.1}%  面积={} 柱峰={} 信号={}\n",
            b.start.dt, b.start.knot, b.start.price, b.end.dt, b.end.knot, b.end.price, b.dir, b.chg_pct, b.metrics.area, b.metrics.peak, sig
        ));
    }
    s.push_str("\n--- 中枢（最近4个）---\n");
    for z in r.zss.iter().rev().take(4).collect::<Vec<_>>().into_iter().rev() {
        s.push_str(&format!(
            "  {} ~ {}  ZG={}  ZD={}  中轴={}  GG={}  DD={}\n",
            z.start_dt, z.end_dt, z.zg, z.zd, z.mid, z.gg, z.dd
        ));
    }
    s.push_str("\n--- 买卖点（形态学，BSP）---\n");
    if r.bsp.is_empty() {
        s.push_str("  无\n");
    } else {
        for p in &r.bsp {
            s.push_str(&format!(
                "  {} {}({}) @ {}  [{}]  {}\n",
                p.dt, p.label, p.dir, p.price, if p.confirmed { "已确认" } else { "待确认" }, p.detail
            ));
        }
    }
    s.push_str(&format!("\n--- MACD ---  DIF={}  DEA={}  柱={}\n  最近5根柱: {:?}\n", r.macd.dif, r.macd.dea, r.macd.hist, r.macd.hist5));
    if let Some(d) = &r.last_div {
        s.push_str("\n--- 最近下跌笔背驰对照 ---\n");
        s.push_str(&format!("  前跌笔 {} 低点={} 面积={} 柱峰={}\n", d.prev_dt, d.prev_low, d.prev_area, d.prev_peak));
        s.push_str(&format!("  末跌笔 {} 低点={} 面积={} 柱峰={}\n", d.cur_dt, d.cur_low, d.cur_area, d.cur_peak));
        s.push_str(&format!(
            "  → 柱峰比 {}  面积比 {}  {}\n",
            d.peak_ratio,
            d.area_ratio,
            if d.divergence { "【底背驰成立】" } else { "底背驰不成立" }
        ));
    }
    if let Some(d) = &r.div {
        s.push_str(&format!("\n--- 末笔背驰观察 [{}] ---\n", d.dir));
        s.push_str(&format!(
            "  末段 {}→{}: 绿柱={} 红柱={} 峰值柱={}/{}\n",
            d.cur.start, d.cur.end, d.cur.green, d.cur.red, d.cur.min, d.cur.max
        ));
        s.push_str(&format!(
            "  前同向段 {}→{}: 绿柱={} 红柱={} 峰值柱={}/{}\n",
            d.prev.start, d.prev.end, d.prev.green, d.prev.red, d.prev.min, d.prev.max
        ));
        s.push_str(&format!(
            "  → 柱峰比 {}  面积比 {}  创新极值={}  双指标背驰={}\n",
            d.peak_ratio,
            d.area_ratio,
            if d.new_extreme { "是" } else { "否" },
            if d.divergent { "成立" } else { "不成立" }
        ));
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_matches_python() {
        // 以下期望值均由 CPython round() 实测标定
        assert_eq!(round_to(60.60000000000001, 2), 60.6);
        assert_eq!(round_to(-17.865, 2), -17.86);
        assert_eq!(round_to((60.6 + 54.91) / 2.0, 2), 57.75);
        assert_eq!(round_to(2.7841, 3), 2.784);
        assert_eq!(round_to(2.675, 2), 2.67);
    }

    #[test]
    fn ema_adjust_false() {
        // 手算：x=[1,2,3], span=2 → alpha=2/3；ema=[1, 1.6666667, 2.5555556]
        let e = ema(&[1.0, 2.0, 3.0], 2);
        assert!((e[0] - 1.0).abs() < 1e-12);
        assert!((e[1] - (1.0 + 2.0 / 3.0)).abs() < 1e-9);
    }

    #[test]
    fn norm_dt_pads_date_only() {
        assert_eq!(norm_dt("2026-07-27"), "2026-07-27 00:00");
        assert_eq!(norm_dt("2026-11-05 10:00"), "2026-11-05 10:00");
        assert_eq!(norm_dt("2026/11/05 10:00:00"), "2026-11-05 10:00");
    }
}
