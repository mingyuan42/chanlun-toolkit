//! # chanlun-core · 缠论结构引擎（Rust 核心）
//!
//! 单一实现，供 Python（PyO3）、TypeScript/Node（napi-rs）与 WebAssembly（wasm-bindgen）三种接口复用。
//!
//! ## 算法口径（v4.0.0 口径；v4.0.1 修正线段划分、v4.1.0 修正严格笔间隔与趋势背驰创新极值约束 · 以《教你炒股票 108 课》原文为依据）
//!
//! 所有规则均直接取自缠中说禅原文，或在原文定义上做明确的离散化/笔级别近似（逐条见
//! `docs/chan_original_basis.md`）：
//!
//! 1. **K 线包含处理**（第 62、65 课）：相邻包含合并；方向由前两根非包含 K 线判定（向上取高高、
//!    向下取低低）；端点回溯到原始 K 线真实极值；
//! 2. **分型**（第 62 课）：标准 K 线上的顶分型（中间 K 线高、低均最高）与底分型（均最低）；
//! 3. **严格笔**（第 62、65、77 课）：相邻顶底构成一笔；顶底分型之间至少有一根不属于两分型的 K 线、
//!    且顶高于底（向下笔反之）——实现为端点原始 K 线间隔 ≥ `min_bi_len`（默认 4）、顶底交替、
//!    同向更极端延伸端点；
//! 4. **线段**（第 65、67、71、78 课）：线段至少三笔且前三笔必须有重叠；以与线段方向相反的笔构造
//!    特征序列，按一般 K 线非包含处理得标准特征序列；向上段只考察顶分型、向下段只考察底分型：
//!    - 第一种情况：分型第一、二元素间**无缺口** → 线段在该分型极值处结束（`basis=fx`）；
//!    - 第二种情况：有缺口 → 须「从该极值开始的相反方向特征序列」出现分型（不分第一二种情况）
//!      才确认结束（`basis=fx_gap`, `confirmed=true`）；尚未确认时 `basis=fx_gap`, `confirmed=false`；
//!    - 尾部尚无确认终点记 `basis=tail`, `confirmed=false`；线段破坏的充要条件是被另一线段破坏；
//! 5. **中枢**（第 17、18、20 课）：连续三笔（笔级别近似「三个连续次级别走势类型」）重叠成枢
//!    `ZG=min(高)` / `ZD=max(低)`；后续笔与 `[ZD, ZG]` 有重叠则延伸，记录 `GG/DD`；
//! 6. **笔力度**（第 24 课 MACD 辅助）：同向 MACD 柱面积、柱峰极值、幅度、跨度（不含 RSI/成交量等
//!    原文未使用的指标）；
//! 7. **背驰**（第 24、37、43 课）：比较前一同向笔（笔级别近似原文 A、C 段），C 段创新高/新低且
//!    MACD 柱面积、柱峰萎缩（阈值 `divergence_rate` 为可调参数，原文为「面积明显小于」的定性表述）；
//! 8. **三类买卖点**（第 17、18、20、21 课）：一类=创新极值+背驰；二类=一类后次级别回抽不破一类极值；
//!    三类=离开中枢后首次回抽不重回中枢（第 20 课「必须是第一次」→ 每中枢仅判定一次）；
//!    每个买卖点附带**失效位与状态**（由原文定义直接推出，见下）；
//! 9. **走势类型**（第 17、18、20 课）：只含一个中枢为盘整；至少两个依次同向且互不重叠的中枢为趋势
//!    （上涨/下跌）；相邻中枢重叠（第 20 课中枢扩展）或方向不一致归为盘整（`consolidation`）；
//! 10. **失效位 `stop_price` / `status`**（由原文定义推出）：一类买=信号低点（再创新低则原背驰买点被破坏）；
//!    二类买=一类买低点（第 17、21 课：二类买点=一买后回抽不破一买低点）；三类买=中枢 ZG
//!    （第 20 课：回试低点不跌破 ZG）；卖点对称（一类卖高点 / 二类卖一类卖高点 / 三类卖 ZD）。
//!    后续 K 线触发即 `status=invalidated` 并记 `invalidated_dt`。
//!
//! 入口：[`analyze_klines`]、[`analyze_csv_str`]、[`analyze_csv`]。输出结构 [`Analysis`]，字段命名 snake_case，与
//! `examples/*.expected.json`、Python Skill 的 narrative / build_report 链路一致。

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

pub const ENGINE_VERSION: &str = "v4.2.0";

/* ============================ 参数与输入 ============================ */

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Params {
    /// 背驰阈值：柱峰比或面积比 ≤ 该值（另一个指标需 ≤ 1.0）
    pub divergence_rate: f64,
    /// 二类买卖点回撤比上限
    pub max_bs2_rate: f64,
    /// 严格笔：端点原始 K 线间隔下限（含端点共 min_bi_len + 1 根；由第 62/65/77 课
    /// 「顶底之间至少有一根不属于顶底分型的 K 线」离散化而来）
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
    /// 失效价位（由原文定义推出）：一类买=信号低点；二类买=一类买低点；三类买=中枢 ZG；
    /// 卖点对称：一类卖=信号高点；二类卖=一类卖高点；三类卖=中枢 ZD
    #[serde(default)]
    pub stop_price: f64,
    /// 状态（由原文定义推出）：`invalidated`=后续 K 线触发失效条件 / `valid`=未触发
    #[serde(default)]
    pub status: String,
    /// 首次触发失效条件的 K 线日期，未失效为 null
    #[serde(default)]
    pub invalidated_dt: Option<String>,
}

/// 线段（特征序列分型法）
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Segment {
    pub idx: usize,
    pub dir: String,
    /// 起始笔索引 / 结束笔索引（闭区间）
    pub start_bi: usize,
    pub end_bi: usize,
    /// 线段包含的笔数
    pub bis: usize,
    pub start_dt: String,
    pub start_px: f64,
    pub end_dt: String,
    pub end_px: f64,
    pub high: f64,
    pub low: f64,
    pub chg_pct: f64,
    /// 是否确认（`fx` / 经反向特征序列分型确认的 `fx_gap` 为 true；其余 false）
    pub confirmed: bool,
    /// 判定依据（第 67 课两种情况）：`fx`=第一种情况（特征序列分型第一、二元素无缺口）；
    /// `fx_gap`=第二种情况（有缺口，须反向特征序列出现分型确认；`confirmed=false` 表示待确认）；
    /// `tail`=尾部尚无满足两种情况的分型（未确认成段）
    pub basis: String,
}

/// 相邻中枢关系
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TrendLeg {
    pub from_zs: usize,
    pub to_zs: usize,
    /// `up`（后中枢整体在上）/ `down`（整体在下）/ `overlap`（区间重叠，震荡）
    pub kind: String,
    /// 非重叠时的区间跳空幅度（%，带方向符号）；重叠为 0
    pub gap_pct: f64,
}

/// 走势类型（第 17、18、20 课：盘整=仅一个中枢；趋势=至少两个依次同向且互不重叠的中枢，
/// 向上为上涨、向下为下跌；中枢重叠属第 20 课中枢扩展，归为盘整）
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Trend {
    /// `uptrend`（上涨）/ `downtrend`（下跌）/ `consolidation`（盘整或未成趋势）
    pub kind: String,
    pub zs_count: usize,
    /// 最新收盘相对最近中枢：`above` / `inside` / `below` / `none`
    pub last_zs_pos: String,
    /// 最新收盘相对最近中枢中轴偏离（%）
    pub last_zs_pct: f64,
    pub legs: Vec<TrendLeg>,
}

impl Default for Trend {
    fn default() -> Self {
        Self { kind: "consolidation".to_string(), zs_count: 0, last_zs_pos: "none".to_string(), last_zs_pct: 0.0, legs: Vec::new() }
    }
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
    /// 前段是否有有效同向 MACD 柱面积/柱峰可供比较；false 时 area_ratio/peak_ratio 为占位值 0，
    /// 不应据此判断背驰力度（第 24 课：柱面积比较以「有柱可比」为前提）。
    #[serde(default = "default_comparable")]
    pub comparable: bool,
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
    /// 同 LastDiv.comparable：前段无有效柱面积/柱峰时为 false，比值不可用于背驰判断。
    #[serde(default = "default_comparable")]
    pub comparable: bool,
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
    /// 线段（第 65、67、71、78 课）
    #[serde(default)]
    pub segs: Vec<Segment>,
    pub zss: Vec<Zs>,
    /// 走势类型（第 17、18、20 课）
    #[serde(default)]
    pub trend: Trend,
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

/// 反序列化旧版 analysis JSON 时 `comparable` 字段缺省：旧版只有有效柱面积才输出比值，
/// 故默认按「可比」处理，保持向后兼容。
#[inline]
fn default_comparable() -> bool {
    true
}

/// 背驰对照比值：分母为 0（该笔区间无同向 MACD 柱）时返回 None，表示不可比。
/// 不能沿用 `nz(0)=1e-9`，否则 cur.area=50、prev.area=0 会得出 5e10 级荒谬比值。
#[inline]
fn div_ratio(num: f64, den: f64) -> Option<f64> {
    if den > 0.0 {
        Some(num / den)
    } else {
        None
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
        // 第 62 课：先做包含处理得到无包含关系的标准 K 线，再在其上定义分型与笔；
        // 第 77 课：顶底之间至少一根 K 线不属于顶分型与底分型。
        // 因此间隔必须按合并后 K 线索引（k_idx）度量；原始 K 线索引会因包含压缩而高估间隔。
        let sep = (f.k_idx as i64 - last.k_idx as i64).unsigned_abs() as usize;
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
            metrics: Metrics {
                amp: 0.0,
                bars: 0,
                area: 0.0,
                peak: 0.0,
                area_all: AreaAll { red: 0.0, green: 0.0 },
            },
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

/* ============================ 4b. 线段（第 65/67/71/78 课·特征序列分型法） ============================ */

#[derive(Debug, Clone)]
struct FeatureElem {
    /// 合并进该特征元素的原始笔索引（与线段方向相反的笔）
    bis: Vec<usize>,
    high: f64,
    low: f64,
}

/// 标准特征序列（第 67 课）：以与线段方向相反的笔为特征元素，按一般 K 线包含关系做非包含处理
/// （第 65 课：方向由前两根非包含元素判定；第 71 课：特征序列元素方向与对应线段方向相反，
///  因此首对元素包含时以「反向」为初始合并方向——向上段取向下合并、向下段取向上合并）。
fn standard_feature(bis: &[Bi], start: usize, seg_up: bool) -> Vec<FeatureElem> {
    let mut elems: Vec<FeatureElem> = Vec::new();
    let mut i = start + 1;
    while i < bis.len() {
        let b = &bis[i];
        let is_feature = if seg_up { b.dir == "down" } else { b.dir == "up" };
        if !is_feature {
            i += 1;
            continue;
        }
        let cur = FeatureElem { bis: vec![i], high: b.high, low: b.low };
        if elems.is_empty() {
            elems.push(cur);
            i += 1;
            continue;
        }
        let last = elems.last().unwrap();
        // 一般 K 线包含关系（双向包含，等价于包含处理中的相邻合并）
        let contained = (cur.high >= last.high && cur.low <= last.low)
            || (cur.high <= last.high && cur.low >= last.low);
        if !contained {
            elems.push(cur);
            i += 1;
            continue;
        }
        let up = if elems.len() >= 2 {
            let p = &elems[elems.len() - 2];
            last.high > p.high || (last.high == p.high && last.low > p.low)
        } else {
            !seg_up
        };
        let (nh, nl) = if up {
            (last.high.max(cur.high), last.low.max(cur.low))
        } else {
            (last.high.min(cur.high), last.low.min(cur.low))
        };
        let mut merged_bis = last.bis.clone();
        merged_bis.extend(cur.bis);
        let n = elems.len();
        elems[n - 1] = FeatureElem { bis: merged_bis, high: nh, low: nl };
        i += 1;
    }
    elems
}

/// 顶分型（第 62 课定义：中间元素高点最高、低点也最高）
fn is_top_fx(e0: &FeatureElem, e1: &FeatureElem, e2: &FeatureElem) -> bool {
    e1.high > e0.high && e1.high > e2.high && e1.low > e0.low && e1.low > e2.low
}

/// 底分型（对称：中间元素低点最低、高点也最低）
fn is_bottom_fx(e0: &FeatureElem, e1: &FeatureElem, e2: &FeatureElem) -> bool {
    e1.low < e0.low && e1.low < e2.low && e1.high < e0.high && e1.high < e2.high
}

/// 分型极值对应的线段终点笔：特征元素（与线段反向的笔）极值笔的前一笔（与线段同向）
fn elem_end_bi(e: &FeatureElem, bis: &[Bi], seg_up: bool) -> usize {
    let best = if seg_up {
        *e.bis.iter().max_by(|&&a, &&b| bis[a].high.partial_cmp(&bis[b].high).unwrap()).unwrap()
    } else {
        *e.bis.iter().min_by(|&&a, &&b| bis[a].low.partial_cmp(&bis[b].low).unwrap()).unwrap()
    };
    best - 1
}

/// 在标准特征序列中找第一个满足条件的分型（up 段找顶分型、down 段找底分型），
/// 返回 (终点笔索引, 是否有缺口)。第 67 课：第一、二元素间无重合区间即缺口。
fn find_feature_fx(bis: &[Bi], start: usize, seg_up: bool, skip_end: usize) -> Option<(usize, bool)> {
    let elems = standard_feature(bis, start, seg_up);
    for k in 2..elems.len() {
        let (e0, e1, e2) = (&elems[k - 2], &elems[k - 1], &elems[k]);
        let ok = if seg_up { is_top_fx(e0, e1, e2) } else { is_bottom_fx(e0, e1, e2) };
        if !ok {
            continue;
        }
        let end = elem_end_bi(e1, bis, seg_up);
        if end < start + 2 || end <= skip_end {
            continue;
        }
        let gap = if seg_up { e0.high < e1.low } else { e0.low > e1.high };
        return Some((end, gap));
    }
    None
}

#[derive(Debug, PartialEq)]
enum Confirm {
    Confirmed,
    Pending,
    Invalid,
}

/// 第 67 课第二种情况：从分型极值开始的相反方向序列，其特征序列出现分型（不分第一二种情况）。
/// 第 78 课：第二特征序列须严格按包含关系处理；第 71 课：特征元素方向与反向线段方向相反
/// （首对元素包含时以 `!rev_up` 为初始合并方向）。若原方向先创出新极值，则候选分型不成立（Invalid）。
fn reverse_feature_confirmed(bis: &[Bi], end_bi: usize, seg_up: bool) -> Confirm {
    let rev_up = !seg_up;
    let peak = bis[end_bi].end.price;
    let mut elems: Vec<FeatureElem> = Vec::new();
    let mut i = end_bi + 2;
    while i < bis.len() {
        let b = &bis[i];
        let is_feature = if rev_up { b.dir == "down" } else { b.dir == "up" };
        if !is_feature {
            i += 1;
            continue;
        }
        // 原线段方向再创新极值 → 候选极值不成立
        if rev_up {
            if b.low < peak - 1e-9 {
                return Confirm::Invalid;
            }
        } else if b.high > peak + 1e-9 {
            return Confirm::Invalid;
        }
        let cur = FeatureElem { bis: vec![i], high: b.high, low: b.low };
        if elems.is_empty() {
            elems.push(cur);
            i += 1;
            continue;
        }
        let last = elems.last().unwrap();
        let contained = (cur.high >= last.high && cur.low <= last.low)
            || (cur.high <= last.high && cur.low >= last.low);
        if !contained {
            elems.push(cur);
        } else {
            let up = if elems.len() >= 2 {
                let p = &elems[elems.len() - 2];
                last.high > p.high || (last.high == p.high && last.low > p.low)
            } else {
                !rev_up
            };
            let (nh, nl) = if up {
                (last.high.max(cur.high), last.low.max(cur.low))
            } else {
                (last.high.min(cur.high), last.low.min(cur.low))
            };
            let mut mb = last.bis.clone();
            mb.extend(cur.bis);
            let n = elems.len();
            elems[n - 1] = FeatureElem { bis: mb, high: nh, low: nl };
        }
        if elems.len() >= 3 {
            let m = elems.len();
            let (e0, e1, e2) = (&elems[m - 3], &elems[m - 2], &elems[m - 1]);
            let hit = if rev_up { is_top_fx(e0, e1, e2) } else { is_bottom_fx(e0, e1, e2) };
            if hit {
                return Confirm::Confirmed;
            }
        }
        i += 1;
    }
    Confirm::Pending
}

/// 第 65 课：线段至少三笔，且前三笔必须有重叠部分（区间交集非空）
fn first3_overlap(bis: &[Bi], start: usize) -> bool {
    let sl = &bis[start..start + 3];
    let hi_min = sl.iter().map(|b| b.high).fold(f64::INFINITY, f64::min);
    let lo_max = sl.iter().map(|b| b.low).fold(f64::NEG_INFINITY, f64::max);
    hi_min > lo_max + 1e-9
}

#[allow(clippy::too_many_arguments)]
fn make_segment(idx: usize, bis: &[Bi], start: usize, end: usize, dir_up: bool, confirmed: bool, basis: &str) -> Segment {
    let s = &bis[start];
    let e = &bis[end];
    let mut high = f64::NEG_INFINITY;
    let mut low = f64::INFINITY;
    for b in &bis[start..=end] {
        high = high.max(b.high);
        low = low.min(b.low);
    }
    let start_px = s.start.price;
    let end_px = e.end.price;
    Segment {
        idx,
        dir: if dir_up { "up".to_string() } else { "down".to_string() },
        start_bi: start,
        end_bi: end,
        bis: end - start + 1,
        start_dt: s.start.dt.clone(),
        start_px,
        end_dt: e.end.dt.clone(),
        end_px,
        high: round_to(high, 2),
        low: round_to(low, 2),
        chg_pct: round_to((end_px / start_px - 1.0) * 100.0, 2),
        confirmed,
        basis: basis.to_string(),
    }
}

/// 线段划分（第 67 课两种情况 + 第 65 课前提 + 第 78 课方向/端点约束）
fn build_segments(bis: &[Bi]) -> Vec<Segment> {
    let n = bis.len();
    let mut segs: Vec<Segment> = Vec::new();
    if n < 3 {
        return segs;
    }
    let mut start = 0usize;
    let mut dir_up = bis[0].dir == "up";
    'outer: loop {
        if n - start < 3 {
            break;
        }
        if !first3_overlap(bis, start) {
            // 第 65 课：线段至少三笔且前三笔必须有重叠。起点处三笔无重叠说明该处不能起段
            // （数据起点落在原线段中途）：后移起点重新寻找可成段的三笔，而不是在此截断。
            start += 1;
            dir_up = bis[start].dir == "up";
            continue 'outer;
        }
        let mut skip_end = start;
        loop {
            let Some((end, gap)) = find_feature_fx(bis, start, dir_up, skip_end) else {
                break 'outer;
            };
            if !gap {
                // 第一种情况：无缺口分型，线段在该分型极值处结束
                segs.push(make_segment(segs.len(), bis, start, end, dir_up, true, "fx"));
                start = end + 1;
                dir_up = !dir_up;
                continue 'outer;
            }
            // 第二种情况：有缺口，须反向特征序列分型确认
            match reverse_feature_confirmed(bis, end, dir_up) {
                Confirm::Confirmed => {
                    segs.push(make_segment(segs.len(), bis, start, end, dir_up, true, "fx_gap"));
                    start = end + 1;
                    dir_up = !dir_up;
                    continue 'outer;
                }
                Confirm::Pending => {
                    // 原线段结束尚未确认（当下性，第 65/67 课）：保留候选终点，停止后续划分
                    segs.push(make_segment(segs.len(), bis, start, end, dir_up, false, "fx_gap"));
                    return segs;
                }
                Confirm::Invalid => {
                    // 原方向创新极值，候选分型不成立：继续寻找后续分型
                    skip_end = end;
                }
            }
        }
    }
    // 尾部尚无满足两种情况的分型：按第 78 课给出方向上最极端的同向笔终点作为未确认终点
    if start < n {
        let mut end = start;
        let mut best = if dir_up { f64::NEG_INFINITY } else { f64::INFINITY };
        for i in start..n {
            let same_dir = (dir_up && bis[i].dir == "up") || (!dir_up && bis[i].dir == "down");
            if !same_dir {
                continue;
            }
            let v = bis[i].end.price;
            if (dir_up && v > best) || (!dir_up && v < best) {
                best = v;
                end = i;
            }
        }
        if end < start {
            end = start;
        }
        // 第 65 课：线段至少三笔；极端点在首笔时不足三笔，不构成可标注的线段
        if end >= start + 2 {
            segs.push(make_segment(segs.len(), bis, start, end, dir_up, false, "tail"));
        }
    }
    segs
}

/* ============================ 4c. 走势类型（第 17/18/20 课） ============================ */

fn build_trend(zss: &[Zs], last_close: f64) -> Trend {
    let mut legs = Vec::new();
    for i in 0..zss.len().saturating_sub(1) {
        let a = &zss[i];
        let b = &zss[i + 1];
        let (kind, gap_pct) = if b.zd > a.zg {
            ("up", (b.zd / a.zg - 1.0) * 100.0)
        } else if b.zg < a.zd {
            ("down", (b.zg / a.zd - 1.0) * 100.0)
        } else {
            ("overlap", 0.0)
        };
        legs.push(TrendLeg { from_zs: i, to_zs: i + 1, kind: kind.to_string(), gap_pct: round_to(gap_pct, 2) });
    }
    // 第 17/18 课：盘整=只包含一个中枢；趋势=至少两个依次同向且互不重叠的中枢（向上为上涨、向下为下跌）；
    // 第 20 课：相邻中枢波动重叠属中枢扩展（更大级别盘整），不构成该级别趋势。
    let kind = if zss.len() >= 2 && legs.iter().all(|l| l.kind == "up") {
        "uptrend"
    } else if zss.len() >= 2 && legs.iter().all(|l| l.kind == "down") {
        "downtrend"
    } else {
        "consolidation"
    };
    let (last_zs_pos, last_zs_pct) = match zss.last() {
        Some(z) => (
            if last_close > z.zg {
                "above"
            } else if last_close < z.zd {
                "below"
            } else {
                "inside"
            }
            .to_string(),
            round_to((last_close - z.mid) / z.mid * 100.0, 2),
        ),
        None => ("none".to_string(), 0.0),
    };
    Trend { kind: kind.to_string(), zs_count: zss.len(), last_zs_pos, last_zs_pct, legs }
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

/// 笔力度（第 24 课 MACD 辅助）：同向 MACD 柱面积、柱峰极值、幅度、跨度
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

/// 买卖点失效位与状态（由原文买卖点定义直接推出，非额外指标）：
/// - 一类买/一类卖：信号极值再被越过 → 原背驰买卖点被破坏（`stop_price` = 信号价）；
/// - 二类买/二类卖：第 17、21 课「一买后回抽不破一买低点」→ 跌破一类买低点（或升破一类卖高点）则二类失效；
/// - 三类买/三类卖：第 20 课「回试低点不跌破 ZG（回抽高点不升破 ZD）」→ 越过 ZG/ZD 即失效。
/// 自信号 K 线之后逐根扫描，首次触发即为 `invalidated` 并记录日期。
fn eval_bsp_levels(dir: &str, stop_price: f64, klines: &[Kline], raw_index: usize) -> (f64, String, Option<String>) {
    let stop = round_to(stop_price, 2);
    let n = klines.len();
    let mut inv: Option<usize> = None;
    for j in (raw_index + 1)..n {
        let k = &klines[j];
        if dir == "buy" && k.low < stop - 1e-9 {
            inv = Some(j);
            break;
        }
        if dir == "sell" && k.high > stop + 1e-9 {
            inv = Some(j);
            break;
        }
    }
    let status = if inv.is_some() { "invalidated".to_string() } else { "valid".to_string() };
    let inv_dt = inv.map(|j| norm_dt(&klines[j].date));
    (stop, status, inv_dt)
}

fn detect_bsp(bis: &mut [Bi], zss: &[Zs], params: &Params, klines: &[Kline]) -> Vec<Bsp> {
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
    let mut events: Vec<(usize, String, String, String, String, &'static str, Option<usize>)> = Vec::new(); // (bi_idx, dir, type, label, detail, signal, zs_idx)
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
                    // 第 24 课：两段均无有效同向 MACD 柱时不可比（0/1e-9=0 会误报背驰一买）。
                    let area_ratio = div_ratio(area, p_area);
                    let peak_ratio = div_ratio(peak, p_peak);
                    let comparable = area_ratio.is_some() && peak_ratio.is_some();
                    let (ar, pr) = (area_ratio.unwrap_or(0.0), peak_ratio.unwrap_or(0.0));
                    let divergent = comparable
                        && ((pr <= params.divergence_rate && ar <= 1.0)
                            || (ar <= params.divergence_rate && pr <= 1.0));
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
                                pr,
                                ar
                            ),
                            "1B",
                            None,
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
                            None,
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
                    Some(zi),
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
                    // 对称：两段均无有效同向 MACD 柱时不得误报顶背驰一卖。
                    let area_ratio = div_ratio(area, p_area);
                    let peak_ratio = div_ratio(peak, p_peak);
                    let comparable = area_ratio.is_some() && peak_ratio.is_some();
                    let (ar, pr) = (area_ratio.unwrap_or(0.0), peak_ratio.unwrap_or(0.0));
                    let divergent = comparable
                        && ((pr <= params.divergence_rate && ar <= 1.0)
                            || (ar <= params.divergence_rate && pr <= 1.0));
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
                                pr,
                                ar
                            ),
                            "1S",
                            None,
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
                            None,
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
                    Some(zi),
                ));
            }
        }
    }

    // 按笔序回填（同一笔内保持 一类→二类→三类 的自然顺序）；events 按 i 递增生成
    for (i, dr, kind, label, detail, sig, zi) in events {
        bis[i].signals.push(sig.to_string());
        let node = bis[i].end.clone();
        // 失效位：按第 1/2/3 类买卖点定义分别取 信号极值 / 一类极值 / 中枢 ZG(ZD)
        let stop_raw = match kind.as_str() {
            "1" => {
                if dr == "buy" {
                    bis[i].low
                } else {
                    bis[i].high
                }
            }
            "2" => {
                if i >= 2 {
                    if dr == "buy" {
                        bis[i - 2].low
                    } else {
                        bis[i - 2].high
                    }
                } else {
                    node.price
                }
            }
            "3" => match zi {
                Some(z) => {
                    if dr == "buy" {
                        zss[z].zg
                    } else {
                        zss[z].zd
                    }
                }
                None => node.price,
            },
            _ => node.price,
        };
        let (stop_price, status, invalidated_dt) = eval_bsp_levels(&dr, stop_raw, klines, node.raw_index);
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
            stop_price,
            status,
            invalidated_dt,
        });
    }
    bsp
}

/* ============================ 7. 背驰对照 ============================ */

fn find_last_divergence(bis: &[Bi], params: &Params) -> Option<LastDiv> {
    let down: Vec<&Bi> = bis.iter().filter(|b| b.dir == "down").collect();
    if down.len() < 2 {
        return None;
    }
    // 字段语义是「末段下跌笔 vs 前一跌笔」（见 chan_rules.md / README）。
    // 原实现向前搜索「相对所有更早跌笔创新低」的那一笔，会在价格远离历史低点后
    // 停滞在陈旧低点（实测 09618HK 日线 last_div 指向 03-04 而非最近 11-23），
    // 既无法反映当前正在形成的底背驰，也与字段语义不符。固定取最近两跌笔。
    let cur = down[down.len() - 1];
    let prev = down[down.len() - 2];
    let area_ratio = div_ratio(cur.metrics.area, prev.metrics.area);
    let peak_ratio = div_ratio(cur.metrics.peak, prev.metrics.peak);
    // 第 24 课：柱面积比较以「前段有同向 MACD 柱可比」为前提；0 分母不可比。
    let comparable = area_ratio.is_some() && peak_ratio.is_some();
    let (ar, pr) = (area_ratio.unwrap_or(0.0), peak_ratio.unwrap_or(0.0));
    // 第 37 课：a+A+b+B+c 为下跌时 c 必须创新低，否则最多只能按盘整背驰处理。
    // 因此「趋势背驰」以创新低为前置条件，盘整背驰不置位 divergence。
    let new_extreme = cur.low < prev.low - 1e-9;
    let weaker = (pr <= params.divergence_rate && ar <= 1.0)
        || (ar <= params.divergence_rate && pr <= 1.0);
    let divergence = comparable && new_extreme && weaker;
    Some(LastDiv {
        prev_dt: prev.end.dt.clone(),
        cur_dt: cur.end.dt.clone(),
        prev_low: prev.low,
        cur_low: cur.low,
        prev_area: prev.metrics.area,
        cur_area: cur.metrics.area,
        prev_peak: prev.metrics.peak,
        cur_peak: cur.metrics.peak,
        area_ratio: round_to(ar, 2),
        peak_ratio: round_to(pr, 2),
        comparable,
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

fn build_div(bis: &[Bi], hist: &[f64], params: &Params) -> Option<Div> {
    if bis.len() < 3 {
        return None;
    }
    let last = bis.last().unwrap();
    let prev = bis[..bis.len() - 1].iter().rev().find(|b| b.dir == last.dir)?;
    let cur_seg = seg_of(last, hist);
    let prev_seg = seg_of(prev, hist);
    let area_ratio = div_ratio(last.metrics.area, prev.metrics.area);
    let peak_ratio = div_ratio(last.metrics.peak, prev.metrics.peak);
    // 第 24 课：前段无有效同向 MACD 柱时不可比，比值置 0 且不参与背驰判断。
    let comparable = area_ratio.is_some() && peak_ratio.is_some();
    let (ar, pr) = (area_ratio.unwrap_or(0.0), peak_ratio.unwrap_or(0.0));
    let new_extreme = if last.dir == "down" {
        last.low < prev.low - 1e-9
    } else {
        last.high > prev.high + 1e-9
    };
    // 第 37 课：创新高/新低是趋势背驰的必要条件；未创新极值只能按盘整背驰观察。
    let weaker = (pr <= params.divergence_rate && ar <= 1.0)
        || (ar <= params.divergence_rate && pr <= 1.0);
    let divergent = comparable && new_extreme && weaker;
    Some(Div {
        dir: last.dir.clone(),
        cur: cur_seg,
        prev: prev_seg,
        area_ratio: round_to(ar, 2),
        peak_ratio: round_to(pr, 2),
        comparable,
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
    let segs = build_segments(&bis);
    let zss = find_zhongshu(&bis);
    let trend = build_trend(&zss, kl[kl.len() - 1].close);
    let bsp = detect_bsp(&mut bis, &zss, &params, &kl);
    let last_div = find_last_divergence(&bis, &params);
    let div = build_div(&bis, &m.hist, &params);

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
        segs,
        zss,
        trend,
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
        "[合并K线] {}根  [分型] {}个  [严格笔] {}笔  [线段] {}段  [中枢] {}个  [买卖点] {}个\n",
        r.merged_bars,
        r.fx_count,
        r.bis.len(),
        r.segs.len(),
        r.zss.len(),
        r.bsp.len()
    ));
    s.push_str(&format!(
        "[走势] {}（第17/18课：仅1中枢为盘整；≥2个依次同向且不重叠中枢为趋势）  最近中枢位置={}（偏离中轴 {:+.2}%）\n",
        r.trend.kind, r.trend.last_zs_pos, r.trend.last_zs_pct
    ));
    s.push_str("\n--- 笔序列（最近12笔）---\n");
    for b in r.bis.iter().rev().take(12).collect::<Vec<_>>().into_iter().rev() {
        let sig = if b.signals.is_empty() { "-".to_string() } else { b.signals.join("/") };
        s.push_str(&format!(
            "  {} {:6} {:6.2}  →  {} {:6} {:6.2}  [{}] {:+.1}%  面积={} 柱峰={} 信号={}\n",
            b.start.dt, b.start.knot, b.start.price, b.end.dt, b.end.knot, b.end.price, b.dir, b.chg_pct, b.metrics.area, b.metrics.peak, sig
        ));
    }
    s.push_str("\n--- 线段（最近6段，第67课特征序列分型法：fx=第一种情况 / fx_gap=第二种情况需反向分型确认 / tail=未确认）---\n");
    if r.segs.is_empty() {
        s.push_str("  无（笔数不足 3 或数据过短）\n");
    } else {
        for g in r.segs.iter().rev().take(6).collect::<Vec<_>>().into_iter().rev() {
            s.push_str(&format!(
                "  #{} {:4} 笔{}~{}  {} {:6.2} → {} {:6.2}  {:+.1}%  [{}] {}\n",
                g.idx,
                g.dir,
                g.start_bi,
                g.end_bi,
                g.start_dt,
                g.start_px,
                g.end_dt,
                g.end_px,
                g.chg_pct,
                g.basis,
                if g.confirmed { "已确认" } else { "待确认" }
            ));
        }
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
                "  {} {}({}) @ {}  [{}]  失效位={} 状态={}{}  {}\n",
                p.dt,
                p.label,
                p.dir,
                p.price,
                if p.confirmed { "已确认" } else { "待确认" },
                p.stop_price,
                p.status,
                match &p.invalidated_dt {
                    Some(d) => format!("({})", d),
                    None => String::new(),
                },
                p.detail
            ));
        }
    }
    s.push_str(&format!("\n--- MACD ---  DIF={}  DEA={}  柱={}\n  最近5根柱: {:?}\n", r.macd.dif, r.macd.dea, r.macd.hist, r.macd.hist5));
    if let Some(d) = &r.last_div {
        s.push_str("\n--- 最近下跌笔背驰对照 ---\n");
        s.push_str(&format!("  前跌笔 {} 低点={} 面积={} 柱峰={}\n", d.prev_dt, d.prev_low, d.prev_area, d.prev_peak));
        s.push_str(&format!("  末跌笔 {} 低点={} 面积={} 柱峰={}\n", d.cur_dt, d.cur_low, d.cur_area, d.cur_peak));
        s.push_str(&format!(
            "  → 柱峰比 {}  面积比 {}  可比={}  {}\n",
            d.peak_ratio,
            d.area_ratio,
            if d.comparable { "是" } else { "否（前段无有效柱面积）" },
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
            "  → 柱峰比 {}  面积比 {}  可比={}  创新极值={}  双指标背驰={}\n",
            d.peak_ratio,
            d.area_ratio,
            if d.comparable { "是" } else { "否（前段无有效柱面积）" },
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

    #[test]
    fn segment_rules_original_text() {
        // 第65课：前三笔无重叠不能成段
        let mk = |i: usize, dir: &str, high: f64, low: f64| Bi {
            idx: i,
            start: BiNode { dt: format!("d{}", i), price: if dir == "up" { low } else { high }, knot: String::new(), raw_index: i, k_idx: i },
            end: BiNode { dt: format!("d{}", i), price: if dir == "up" { high } else { low }, knot: String::new(), raw_index: i, k_idx: i },
            dir: dir.to_string(),
            high,
            low,
            chg_pct: 0.0,
            signals: Vec::new(),
            metrics: Metrics { amp: 0.0, bars: 0, area: 0.0, peak: 0.0, area_all: AreaAll { red: 0.0, green: 0.0 } },
        };
        // 三笔无重叠：第一笔 10-12，第二笔 12-14，第三笔 14-16? 区间 [10,12] [12,14] [14,16] 无交集
        let sep = vec![mk(0, "up", 12.0, 10.0), mk(1, "down", 14.0, 12.0), mk(2, "up", 16.0, 14.0)];
        assert!(!first3_overlap(&sep, 0));
        // 有重叠的三笔：最后一个未成段（tail）
        let ov = vec![mk(0, "up", 12.0, 10.0), mk(1, "down", 11.5, 9.0), mk(2, "up", 13.0, 10.5)];
        assert!(first3_overlap(&ov, 0));
        let segs = build_segments(&ov);
        assert_eq!(segs.len(), 1);
        assert_eq!(segs[0].basis, "tail");
        assert!(!segs[0].confirmed);
        // 第 65 课：起点三笔无重叠（数据起点落在原线段中途）应后移起点，而不是截断或输出不足三笔的伪线段
        let shifted = vec![
            mk(0, "up", 12.0, 10.0),
            mk(1, "down", 14.5, 11.0),
            mk(2, "up", 16.0, 14.0),
            mk(3, "down", 15.0, 8.0),
        ];
        assert!(!first3_overlap(&shifted, 0));
        assert!(first3_overlap(&shifted, 1));
        let segs = build_segments(&shifted);
        assert_eq!(segs.len(), 1);
        assert_eq!(segs[0].basis, "tail");
        assert_eq!((segs[0].start_bi, segs[0].end_bi, segs[0].bis), (1, 3, 3));
        // 第 71 课：特征序列元素方向与线段方向相反。向上段的特征元素（向下笔）首对包含时按向下合并
        let feat = vec![
            mk(0, "up", 13.0, 10.0),
            mk(1, "down", 12.0, 9.0),
            mk(2, "up", 13.0, 10.0),
            mk(3, "down", 11.5, 9.5),
        ];
        let std = standard_feature(&feat, 0, true);
        assert_eq!(std.len(), 1);
        assert_eq!((std[0].high, std[0].low), (11.5, 9.0));
        // 不足三笔时不得输出线段
        assert!(build_segments(&sep).is_empty());
    }

    #[test]
    fn trend_follows_lesson_17_18() {
        let zs = |zg: f64, zd: f64| Zs {
            zg,
            zd,
            gg: zg,
            dd: zd,
            mid: (zg + zd) / 2.0,
            start_k: 0,
            end_k: 2,
            start_dt: String::new(),
            end_dt: String::new(),
            dir: String::new(),
        };
        // 一个中枢 → 盘整
        assert_eq!(build_trend(&[zs(20.0, 15.0)], 18.0).kind, "consolidation");
        // 两个依次向上且不重叠的中枢 → 上涨趋势
        assert_eq!(build_trend(&[zs(20.0, 15.0), zs(30.0, 25.0)], 28.0).kind, "uptrend");
        // 两个依次向下且不重叠的中枢 → 下跌趋势
        assert_eq!(build_trend(&[zs(30.0, 25.0), zs(20.0, 15.0)], 18.0).kind, "downtrend");
        // 相邻中枢重叠（第20课中枢扩展）→ 盘整
        assert_eq!(build_trend(&[zs(30.0, 25.0), zs(27.0, 22.0)], 26.0).kind, "consolidation");
        // 先下后上（方向不一致）→ 不构成趋势
        assert_eq!(build_trend(&[zs(30.0, 25.0), zs(20.0, 15.0), zs(30.0, 25.0)], 28.0).kind, "consolidation");
    }

    #[test]
    fn bsp_invalidation_follows_original_definitions() {
        let kl = |date: &str, low: f64, high: f64| Kline { date: date.to_string(), open: 0.0, high, low, close: 0.0, volume: 0.0 };
        // 一类买：跌破信号低点失效（10.0 → 9.9）
        let k = vec![kl("2026-01-01", 10.0, 11.0), kl("2026-01-02", 9.9, 11.0)];
        let (stop, status, dt) = eval_bsp_levels("buy", 10.0, &k, 0);
        assert_eq!(stop, 10.0);
        assert_eq!(status, "invalidated");
        assert_eq!(dt.as_deref(), Some("2026-01-02 00:00"));
        // 未跌破维持 valid
        let k2 = vec![kl("2026-01-01", 10.0, 11.0), kl("2026-01-02", 10.0, 11.0)];
        let (_, st2, _) = eval_bsp_levels("buy", 10.0, &k2, 0);
        assert_eq!(st2, "valid");
        // 三卖：升破 ZD 失效
        let k3 = vec![kl("2026-01-01", 10.0, 11.0), kl("2026-01-02", 10.0, 11.2)];
        let (_, st3, _) = eval_bsp_levels("sell", 11.0, &k3, 0);
        assert_eq!(st3, "invalidated");
    }

    fn probe_bi(i: usize, dir: &str, high: f64, low: f64, area: f64, peak: f64) -> Bi {
        Bi {
            idx: i,
            start: BiNode {
                dt: format!("d{}a", i), price: if dir == "up" { low } else { high },
                knot: String::new(), raw_index: i * 2, k_idx: i,
            },
            end: BiNode {
                dt: format!("d{}b", i), price: if dir == "up" { high } else { low },
                knot: String::new(), raw_index: i * 2 + 1, k_idx: i,
            },
            dir: dir.to_string(), high, low, chg_pct: 0.0, signals: Vec::new(),
            metrics: Metrics { amp: 0.0, bars: 0, area, peak, area_all: AreaAll { red: 0.0, green: 0.0 } },
        }
    }

    #[test]
    fn divergence_37_requires_new_extreme() {
        // 第 37 课：a+A+b+B+c 是下跌时 c 一定要创新低，否则最多是盘整背驰，不构成趋势背驰。
        // 构造：后一跌笔未创新低（11 > 10），但面积/柱峰明显萎缩。
        let bis = vec![
            probe_bi(0, "down", 12.0, 10.0, 100.0, 10.0),
            probe_bi(1, "up", 13.0, 10.0, 20.0, 2.0),
            probe_bi(2, "down", 13.0, 11.0, 10.0, 1.0),
        ];
        let params = Params::default();
        let d = find_last_divergence(&bis, &params).unwrap();
        assert!(!d.divergence, "第37课：c 未创新低不应判为趋势背驰，实际 divergence={}", d.divergence);
        let dv = build_div(&bis, &[], &params).unwrap();
        assert!(!dv.new_extreme, "该组合不应标记创新高/新低");
        assert!(!dv.divergent, "第37课：未创新高/新低不应判为背驰，实际 divergent={}", dv.divergent);
    }

    #[test]
    fn divergence_37_requires_new_extreme_on_up_bi() {
        // 对称情形：上涨段末笔未创新高，即使柱峰/面积萎缩也不构成趋势背驰。
        let bis = vec![
            probe_bi(0, "up", 10.0, 8.0, 100.0, 10.0),
            probe_bi(1, "down", 12.0, 9.0, 20.0, 2.0),
            probe_bi(2, "up", 9.5, 8.0, 10.0, 1.0),
        ];
        let params = Params::default();
        let dv = build_div(&bis, &[], &params).unwrap();
        assert!(!dv.new_extreme, "末笔 9.5 未超过前高 10.0，不应标记创新高");
        assert!(!dv.divergent, "第37课：上涨段 c 未创新高不应判为趋势背驰");
    }

    #[test]
    fn divergence_37_allows_new_extreme_with_weaker_momentum() {
        // 正向对照：创新低且柱峰/面积明显萎缩 → 趋势背驰成立。
        let bis = vec![
            probe_bi(0, "down", 12.0, 10.0, 100.0, 10.0),
            probe_bi(1, "up", 13.0, 10.0, 20.0, 2.0),
            probe_bi(2, "down", 13.0, 9.0, 30.0, 4.0),
        ];
        let params = Params::default();
        let d = find_last_divergence(&bis, &params).unwrap();
        assert!(d.divergence, "创新低且力度萎缩应判定趋势背驰，实际 divergence={}", d.divergence);
        let dv = build_div(&bis, &[], &params).unwrap();
        assert!(dv.new_extreme && dv.divergent, "创新低且力度萎缩应判定趋势背驰");
    }

    #[test]
    fn last_div_uses_latest_down_bi() {
        // 实测 09618HK 日线：最近跌笔是 11-23 的 95.25，但 last_div 却指向 03-04 的历史新低。
        // 原实现向前搜索「相对所有更早跌笔创新低」的那一笔，导致 last_div 停滞在陈旧历史低点，
        // 与字段语义「最近下跌笔 vs 前一跌笔」不符，也无法反映当前正在形成的底背驰。
        // 修复：last_div 必须固定对照最近跌笔与其前一同向跌笔。
        let bis = vec![
            probe_bi(0, "down", 100.0, 60.0, 100.0, 10.0),
            probe_bi(1, "up", 110.0, 60.0, 20.0, 2.0),
            probe_bi(2, "down", 110.0, 50.0, 30.0, 3.0), // 全局最低 50
            probe_bi(3, "up", 120.0, 50.0, 20.0, 2.0),
            probe_bi(4, "down", 120.0, 90.0, 20.0, 2.0),
            probe_bi(5, "up", 130.0, 90.0, 20.0, 2.0),
            probe_bi(6, "down", 130.0, 85.0, 20.0, 2.0), // 最近跌笔 85，未破 50
        ];
        let d = find_last_divergence(&bis, &Params::default()).unwrap();
        assert_eq!(d.cur_dt, "d6b", "last_div 必须对照最近跌笔，实际 {}", d.cur_dt);
        assert_eq!(d.prev_dt, "d4b", "前一跌笔应为上一同向笔，实际 {}", d.prev_dt);
    }

    #[test]
    fn last_div_zero_prev_area_is_not_divergent() {
        // 前跌笔无同向 MACD 柱（area=peak=0）时，nz(0)=1e-9 会产生 1e10 级荒谬比值。
        // 该情形不可比：不得输出巨大比值，也不得误判背驰。
        let bis = vec![
            probe_bi(0, "down", 100.0, 90.0, 0.0, 0.0),
            probe_bi(1, "up", 110.0, 90.0, 10.0, 1.0),
            probe_bi(2, "down", 110.0, 85.0, 50.0, 5.0),
        ];
        let d = find_last_divergence(&bis, &Params::default()).unwrap();
        assert!(!d.comparable, "前段无有效柱面积，应标记不可比");
        assert!(!d.divergence, "不可比时不应判为背驰");
        assert!(d.area_ratio < 1e6, "不可比时面积比不应为巨大数，实际 {}", d.area_ratio);
    }

    #[test]
    fn last_div_both_zero_area_is_not_divergent() {
        // 两段均无同向 MACD 柱时，0/1e-9 = 0 会被 weaker 判为「极度萎缩」，
        // 若再叠加创新低就会误报底背驰 —— 必须显式否决。
        let bis = vec![
            probe_bi(0, "down", 100.0, 90.0, 0.0, 0.0),
            probe_bi(1, "up", 110.0, 90.0, 10.0, 1.0),
            probe_bi(2, "down", 110.0, 85.0, 0.0, 0.0),
        ];
        let d = find_last_divergence(&bis, &Params::default()).unwrap();
        assert!(!d.comparable, "两段均无有效柱面积，应标记不可比");
        assert!(!d.divergence, "两段均无有效柱面积时不得误判底背驰");
    }

    #[test]
    fn bsp_1b_requires_comparable_area() {
        // 一买同样依赖柱面积比；两段均无同向 MACD 柱时 0/1e-9=0 会被 weaker 判为「极度萎缩」，
        // 叠加创新低就误报底背驰一买。第 24 课柱面积比较以「有柱可比」为前提，必须否决。
        let mut bis = vec![
            probe_bi(0, "down", 100.0, 90.0, 0.0, 0.0),
            probe_bi(1, "up", 101.0, 90.0, 10.0, 1.0),
            probe_bi(2, "down", 101.0, 85.0, 0.0, 0.0),
        ];
        let klines: Vec<Kline> = (0..10)
            .map(|i| Kline { date: format!("d{}", i), open: 100.0, high: 101.0, low: 85.0, close: 100.0, volume: 0.0 })
            .collect();
        let bsp = detect_bsp(&mut bis, &[], &Params::default(), &klines);
        assert!(
            !bsp.iter().any(|p| p.kind == "1" && p.dir == "buy"),
            "前段无有效 MACD 柱时不得误报一买，实际 {:?}",
            bsp.iter().map(|p| &p.label).collect::<Vec<_>>()
        );
    }

    #[test]
    fn bsp_1s_requires_comparable_area() {
        // 对称：一卖两段均无有效红柱面积时不得误报顶背驰一卖。
        let mut bis = vec![
            probe_bi(0, "up", 100.0, 90.0, 0.0, 0.0),
            probe_bi(1, "down", 99.0, 90.0, 10.0, 1.0),
            probe_bi(2, "up", 105.0, 99.0, 0.0, 0.0),
        ];
        let klines: Vec<Kline> = (0..10)
            .map(|i| Kline { date: format!("d{}", i), open: 100.0, high: 105.0, low: 90.0, close: 100.0, volume: 0.0 })
            .collect();
        let bsp = detect_bsp(&mut bis, &[], &Params::default(), &klines);
        assert!(
            !bsp.iter().any(|p| p.kind == "1" && p.dir == "sell"),
            "前段无有效 MACD 柱时不得误报一卖，实际 {:?}",
            bsp.iter().map(|p| &p.label).collect::<Vec<_>>()
        );
    }

    #[test]
    fn div_zero_prev_area_is_not_divergent() {
        // build_div 同样存在 0 分母问题，需与 last_div 一致处理。
        let bis = vec![
            probe_bi(0, "down", 100.0, 90.0, 0.0, 0.0),
            probe_bi(1, "up", 110.0, 90.0, 10.0, 1.0),
            probe_bi(2, "down", 110.0, 85.0, 20.0, 2.0),
        ];
        let dv = build_div(&bis, &[], &Params::default()).unwrap();
        assert!(!dv.comparable, "前段无有效柱面积，应标记不可比");
        assert!(!dv.divergent, "不可比时不应判为背驰");
        assert!(dv.area_ratio < 1e6, "不可比时面积比不应为巨大数，实际 {}", dv.area_ratio);
    }

    #[test]
    fn divergence_rate_is_configurable() {
        // divergence_rate 必须来自 Params，而非硬编码 0.9。
        // 峰值比 0.8、面积比 0.8：默认 0.9 成立；收紧到 0.5 则不成立。
        let bis = vec![
            probe_bi(0, "down", 12.0, 10.0, 100.0, 10.0),
            probe_bi(1, "up", 13.0, 10.0, 20.0, 2.0),
            probe_bi(2, "down", 13.0, 9.0, 80.0, 8.0),
        ];
        let loose = Params::default();
        assert!(find_last_divergence(&bis, &loose).unwrap().divergence);
        let strict = Params { divergence_rate: 0.5, ..Params::default() };
        assert!(
            !find_last_divergence(&bis, &strict).unwrap().divergence,
            "divergence_rate=0.5 时峰比 0.8 不应判背驰"
        );
        assert!(!build_div(&bis, &[], &strict).unwrap().divergent);
    }

    #[test]
    fn strict_bi_gap_is_measured_on_merged_kline() {
        // 第 62 课：先做包含处理，得到「没有包含关系的图形」，再在其上定义分型与笔；
        // 第 77 课：顶和底之间至少有一个 K 线不属于顶分型与底分型。
        // 因此间隔应在合并后 K 线上度量。本例顶底分型中心在合并 K 线 1 与 4（间隔 3，
        // 两分型已用尽 K 线 2、3，无独立 K 线），但极值原始索引为 1 与 5（间隔 4）。
        let mk = vec![
            Merged { h: 10.0, l: 9.0, hi_idx: 0, lo_idx: 0, raw_start: 0, raw_end: 0 },
            Merged { h: 9.0, l: 8.0, hi_idx: 1, lo_idx: 1, raw_start: 1, raw_end: 1 }, // 底分型 k=1
            Merged { h: 11.0, l: 10.0, hi_idx: 2, lo_idx: 2, raw_start: 2, raw_end: 2 },
            Merged { h: 12.0, l: 11.0, hi_idx: 3, lo_idx: 3, raw_start: 3, raw_end: 3 },
            Merged { h: 13.0, l: 12.0, hi_idx: 5, lo_idx: 4, raw_start: 4, raw_end: 5 }, // 顶分型 k=4，极值原始索引 5
            Merged { h: 11.0, l: 10.0, hi_idx: 6, lo_idx: 6, raw_start: 6, raw_end: 6 },
        ];
        let dts: Vec<String> = (0..6).map(|i| format!("d{}", i)).collect();
        let fx = find_fenxing(&mk);
        assert_eq!(fx.len(), 2, "应仅识别到底分型 k=1 与顶分型 k=4");
        let bis = build_bi(&mk, &fx, &dts, &Params::default());
        assert!(
            bis.is_empty(),
            "第62/77课：合并 K 线间隔仅 3，顶底之间无独立 K 线，不应成笔；实际笔数 {}",
            bis.len()
        );
    }

    #[test]
    fn third_bsp_uses_leave_bi_and_pullback_bi() {
        // 第 20 课：三买 = 离开中枢后回抽不回中枢；三卖 = 跌破中枢后反抽不回中枢。
        // find_zhongshu 的 end_k 是「最后一根仍与中枢重叠的笔」——离开笔的起点仍在中枢内，
        // 因此离开笔本身仍算重叠，end_k 即为离开笔；回抽笔为 end_k+1。回归验证该索引口径。
        let mut up = vec![
            probe_bi(0, "up", 12.0, 10.0, 1.0, 1.0),
            probe_bi(1, "down", 12.0, 11.0, 1.0, 1.0),
            probe_bi(2, "up", 12.5, 11.0, 1.0, 1.0),
            probe_bi(3, "down", 12.5, 11.2, 1.0, 1.0),
            probe_bi(4, "up", 14.0, 11.2, 1.0, 1.0), // 离开笔：high 14 > ZG 12
            probe_bi(5, "down", 14.0, 13.0, 1.0, 1.0), // 回抽笔：low 13 > ZG 12
        ];
        let zss = find_zhongshu(&up);
        assert_eq!(zss.len(), 1);
        assert_eq!(zss[0].zg, 12.0);
        assert_eq!(zss[0].zd, 11.0);
        assert_eq!(zss[0].end_k, 4, "end_k 应为离开笔，而不是回抽笔");
        let bsp = detect_bsp(&mut up, &zss, &Params::default(), &[]);
        assert!(
            bsp.iter().any(|p| p.bi_idx == 5 && p.kind == "3" && p.dir == "buy"),
            "三买应落在回抽笔 bis[5]，实际 {:?}",
            bsp.iter().map(|p| (p.bi_idx, p.kind.clone(), p.dir.clone())).collect::<Vec<_>>()
        );

        let mut down = vec![
            probe_bi(0, "down", 12.0, 10.0, 1.0, 1.0),
            probe_bi(1, "up", 12.0, 11.0, 1.0, 1.0),
            probe_bi(2, "down", 12.5, 11.0, 1.0, 1.0),
            probe_bi(3, "up", 12.5, 11.2, 1.0, 1.0),
            probe_bi(4, "down", 11.2, 9.0, 1.0, 1.0), // 离开笔：low 9 < ZD 11
            probe_bi(5, "up", 10.5, 9.0, 1.0, 1.0),   // 反抽笔：high 10.5 < ZD 11
        ];
        let zss = find_zhongshu(&down);
        assert_eq!(zss.len(), 1);
        assert_eq!(zss[0].end_k, 4, "end_k 应为向下离开笔");
        let bsp = detect_bsp(&mut down, &zss, &Params::default(), &[]);
        assert!(
            bsp.iter().any(|p| p.bi_idx == 5 && p.kind == "3" && p.dir == "sell"),
            "三卖应落在反抽笔 bis[5]，实际 {:?}",
            bsp.iter().map(|p| (p.bi_idx, p.kind.clone(), p.dir.clone())).collect::<Vec<_>>()
        );
    }
}
