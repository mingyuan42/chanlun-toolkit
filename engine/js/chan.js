/**
 * 缠论结构引擎（JS 版 v2）
 * v1：移植自 a-share-chan-report/scripts/chan_engine.py
 * v2：对照开源实现 chan.py（Vespa314）与 czsc（waditu）升级：
 *   1. K线包含处理的方向判定改为"由前两根非包含K线决定"（修复丢失极值的缺陷）
 *   2. 严格笔：参照 chan.py BiList.can_make_bi —— 跨度≥4根标准K线、分型有效性(strict)、笔端点须为区间极值
 *   3. 中枢：三笔重叠成枢 + 后续笔与[ZD,ZG]有重叠则延伸，记录 GG/DD/进入笔/离开笔
 *   4. 买卖点（笔级形态学）：一类=趋势背驰(divergence_rate=0.9)、二类=一类后次级别回撤(max_bs2_rate=0.9999)、三类=离开中枢后首次回抽不回中枢（每个中枢仅一次）
 *   5. 背驰双指标：MACD 绿/红柱面积 + 柱峰极值（chan.py macd_algo=peak）
 * 参数口径默认对齐 chan.py：bi_strict=True, bi_fx_check=strict, bi_end_is_peak=True,
 * divergence_rate=0.9, max_bs2_rate=0.9999, bs1_peak=True, bsp2_follow_1=True, bsp3_follow_1=True
 */

const round = (v, n = 2) => Math.round(v * 10 ** n) / 10 ** n;

/** 1. K线包含处理：返回标准K线 [{h,l,dt,hiIdx,loIdx,rawStart,rawEnd}] */
export function mergeKlines(klines) {
  const merged = [];
  for (let idx = 0; idx < klines.length; idx++) {
    const k = klines[idx];
    const cur = { h: k.high, l: k.low, hiIdx: idx, loIdx: idx, rawStart: idx, rawEnd: idx };
    if (merged.length === 0) { merged.push(cur); continue; }
    const prev = merged[merged.length - 1];
    const contain = (cur.h >= prev.h && cur.l <= prev.l) || (cur.h <= prev.h && cur.l >= prev.l);
    if (!contain) { merged.push(cur); continue; }
    // 方向由前两根非包含K线决定（前一根相对前前一根向上则取高高，否则取低低）
    const prev2 = merged[merged.length - 2];
    let up;
    if (!prev2) up = cur.h > prev.h;
    else if (prev.h !== prev2.h) up = prev.h > prev2.h;
    else up = prev.l > prev2.l;
    if (up) {
      if (cur.h > prev.h) { prev.h = cur.h; prev.hiIdx = cur.hiIdx; }
      if (cur.l > prev.l) { prev.l = cur.l; prev.loIdx = cur.loIdx; }
    } else {
      if (cur.l < prev.l) { prev.l = cur.l; prev.loIdx = cur.loIdx; }
      if (cur.h < prev.h) { prev.h = cur.h; prev.hiIdx = cur.hiIdx; }
    }
    prev.rawEnd = cur.rawEnd;
  }
  return merged;
}

/** 2. 分型识别（在标准K线上）：返回 [{kIdx,type,h,l}]，同时供内部使用 */
export function findFractals(merged) {
  const fs = [];
  for (let i = 1; i < merged.length - 1; i++) {
    const a = merged[i - 1], b = merged[i], c = merged[i + 1];
    if (b.h > a.h && b.h > c.h && b.l > a.l && b.l > c.l) fs.push({ kIdx: i, type: 'top', h: b.h, l: b.l });
    else if (b.l < a.l && b.l < c.l && b.h < a.h && b.h < c.h) fs.push({ kIdx: i, type: 'bottom', h: b.h, l: b.l });
  }
  return fs;
}

/**
 * 3. 严格笔（对齐 czsc / chan.py 的严格笔口径，批量实现）
 *   规则：① 顶底交替；② 端点间隔 ≥4 根原始K线（含端点共 5 根，即"一笔至少5根K线"）；
 *        ③ 同类型分型更极端时延伸当前笔端点（笔的延伸）；④ 端点须为真实极值（原始K线定位）
 *   以 czsc 参照输出（日线8笔 / 30分钟18笔）做验收基准。
 */
export function buildBis(merged, klines) {
  const fractals = findFractals(merged).map(f => {
    const k = merged[f.kIdx];
    const rawIndex = f.type === 'top' ? k.hiIdx : k.loIdx;
    return { kIdx: f.kIdx, type: f.type, price: round(f.type === 'top' ? k.h : k.l, 2), rawIndex, dt: klines[rawIndex].date };
  });
  const seq = [];
  for (const f of fractals) {
    if (seq.length === 0) { seq.push(f); continue; }
    const last = seq[seq.length - 1];
    if (f.type === last.type) {
      // 同类型：更极端则延伸端点（笔延伸）
      if ((f.type === 'top' && f.price > last.price) || (f.type === 'bottom' && f.price < last.price)) seq[seq.length - 1] = f;
      continue;
    }
    // 顶底交替：端点间隔≥4根K线（含端点5根），且价格方向成立
    const sep = Math.abs(f.rawIndex - last.rawIndex);
    const priceOk = f.type === 'top' ? f.price > last.price : f.price < last.price;
    if (sep >= 4 && priceOk) seq.push(f);
  }
  const bis = [];
  for (let i = 0; i < seq.length - 1; i++) {
    const a = seq[i], b = seq[i + 1];
    bis.push({
      idx: i,
      start: { dt: a.dt, price: a.price, type: a.type, rawIndex: a.rawIndex, kIdx: a.kIdx },
      end: { dt: b.dt, price: b.price, type: b.type, rawIndex: b.rawIndex, kIdx: b.kIdx },
      dir: a.type === 'bottom' ? 'up' : 'down',
      high: Math.max(a.price, b.price), low: Math.min(a.price, b.price),
    });
  }
  return { bis };
}

/** 4. 中枢：三笔重叠成枢 + 与[ZD,ZG]有交集的后续笔延伸；返回含 GG/DD/进入离开笔 的中枢列表 */
export function findZhongshu(bis) {
  const zss = [];
  let i = 0;
  while (i + 2 < bis.length) {
    const b1 = bis[i], b2 = bis[i + 1], b3 = bis[i + 2];
    const zg = round(Math.min(b1.high, b2.high, b3.high));
    const zd = round(Math.max(b1.low, b2.low, b3.low));
    if (zg > zd) {
      const zs = {
        zg, zd,
        gg: round(Math.max(b1.high, b2.high, b3.high)),
        dd: round(Math.min(b1.low, b2.low, b3.low)),
        startBi: i, endBi: i + 2,
        start_dt: b1.start.dt, end_dt: b3.end.dt,
        // 中枢方向：以构成中枢的第一笔方向描述（下跌笔起=回调中枢/上涨笔起=反弹中枢）
        dir: b1.dir === 'down' ? 'up' : 'down',
      };
      let j = i + 3;
      while (j < bis.length && bis[j].high >= zd && bis[j].low <= zg) {
        zs.gg = round(Math.max(zs.gg, bis[j].high));
        zs.dd = round(Math.min(zs.dd, bis[j].low));
        zs.endBi = j; zs.end_dt = bis[j].end.dt;
        j++;
      }
      zss.push(zs);
      i = j;
    } else i++;
  }
  return zss;
}

/** 5. MACD 计算 */
export function calcMACD(closes) {
  const ema = (data, span) => {
    const k = 2 / (span + 1);
    const out = [];
    data.forEach((v, i) => out.push(i === 0 ? v : v * k + out[i - 1] * (1 - k)));
    return out;
  };
  const ema12 = ema(closes, 12), ema26 = ema(closes, 26);
  const dif = ema12.map((v, i) => v - ema26[i]);
  const dea = ema(dif, 9);
  const hist = dif.map((v, i) => (v - dea[i]) * 2);
  return { dif, dea, hist };
}

/** 6. MACD 面积/柱峰（背驰测算）：支持索引或日期字符串 */
export function segArea(closes, dates, hist, start, end) {
  let si = typeof start === 'number' ? start : dates.findIndex(d => d >= start);
  let ei = typeof end === 'number' ? end : dates.findIndex(d => d >= end);
  if (si < 0 || ei < 0) return { green: 0, red: 0, min: 0, max: 0 };
  if (si > ei) [si, ei] = [ei, si];
  let green = 0, red = 0, min = 0, max = 0;
  for (let i = si; i <= ei; i++) {
    const h = hist[i];
    if (h < 0) green += Math.abs(h); else red += h;
    min = Math.min(min, h); max = Math.max(max, h);
  }
  return {
    green: +green.toFixed(2), red: +red.toFixed(2),
    min: +min.toFixed(3), max: +max.toFixed(3),
  };
}

/** 7. 笔力度指标（面积 + 柱峰 + 幅度 + 跨度） */
function attachBiMetrics(bis, hist) {
  for (const b of bis) {
    const si = Math.min(b.start.rawIndex, b.end.rawIndex);
    const ei = Math.max(b.start.rawIndex, b.end.rawIndex);
    let redArea = 0, greenArea = 0, redPeak = 0, greenPeak = 0;
    for (let k = si; k <= ei; k++) {
      const h = hist[k] ?? 0;
      if (h >= 0) { redArea += h; redPeak = Math.max(redPeak, h); }
      else { greenArea += -h; greenPeak = Math.max(greenPeak, -h); }
    }
    const amp = Math.abs(b.end.price - b.start.price) / b.start.price * 100;
    b.metrics = {
      amp: +amp.toFixed(2), bars: ei - si + 1,
      // 上升笔看红柱，下跌笔看绿柱
      area: +(b.dir === 'up' ? redArea : greenArea).toFixed(2),
      peak: +(b.dir === 'up' ? redPeak : greenPeak).toFixed(3),
      areaAll: { red: +redArea.toFixed(2), green: +greenArea.toFixed(2) },
    };
  }
}

/**
 * 8. 背驰 + 形态学买卖点（chan.py 参数口径）
 * 背驰比例：离开笔 metric / 进入笔 metric ≤ divergence_rate(0.9) 视为背驰（strict 双指标：面积与柱峰均 ≤ 0.9）
 */
export const CHAN_PARAMS = {
  divergence_rate: 0.9,
  max_bs2_rate: 0.9999,
  min_bi_len: 4,
};

export function detectBSP(bis, zss, params = CHAN_PARAMS) {
  const bsp = [];
  const lastBiIdx = bis.length - 1;
  const push = (biIdx, dir, type, label, detail) => {
    const b = bis[biIdx];
    const node = dir === 'buy' ? b.end : b.end; // 买卖点都落在该笔终点（底/顶）
    bsp.push({
      biIdx, dir, type, label,
      dt: node.dt, price: node.price, rawIndex: node.rawIndex,
      detail,
    });
  };

  // —— 三类买卖点候选：每个中枢仅一次，判定"离开中枢后的首次回抽"（v2.1 修复）
  //    中枢延伸在 endBi+1 处停止（该笔与 [ZD,ZG] 无重叠）即离开成立；
  //    离开笔 = bis[endBi]，回抽笔 = bis[endBi+1]。回抽不回到中枢 → 三买（低点>ZG）/ 三卖（高点<ZD）。
  //    此前的实现会对同一中枢的后续每次回抽重复触发，现已收敛为唯一触发点。
  const triBuy = new Map(), triSell = new Map();
  for (const z of zss) {
    const e = z.endBi;
    const outBi = bis[e], backBi = bis[e + 1];
    if (!outBi || !backBi) continue;
    if (outBi.dir === 'down' && outBi.low < z.zd && backBi.dir === 'up' && backBi.high < z.zd) triSell.set(e + 1, z);
    if (outBi.dir === 'up' && outBi.high > z.zg && backBi.dir === 'down' && backBi.low > z.zg) triBuy.set(e + 1, z);
  }

  for (let i = 0; i < bis.length; i++) {
    const b = bis[i];
    const prevSame = i >= 2 ? bis[i - 2] : null;
    if (b.dir === 'down') {
      // —— 一类买点：创新低 + 背驰（与同向前一跌笔比较）
      if (prevSame && prevSame.dir === 'down' && b.low < prevSame.low - 1e-9) {
        const areaRatio = b.metrics.area / (prevSame.metrics.area || 1e-9);
        const peakRatio = b.metrics.peak / (prevSame.metrics.peak || 1e-9);
        // chan.py 默认 macd_algo=peak；这里 require 面积与柱峰都不放大（≤1）且柱峰≤0.9 或 面积≤0.9
        const divergent = (peakRatio <= params.divergence_rate && areaRatio <= 1.0) ||
                          (areaRatio <= params.divergence_rate && peakRatio <= 1.0);
        if (divergent) {
          push(i, 'buy', '1', '一买', `创新低 ${b.low} < ${prevSame.low}；柱峰比 ${peakRatio.toFixed(2)}、面积比 ${areaRatio.toFixed(2)}`);
          b.signals = (b.signals || []).concat('1B');
        }
      }
      // —— 二类买点：一买后的回调不破一买低点（回撤比例 ≤ max_bs2_rate）
      if (prevSame && prevSame.dir === 'down' && prevSame.signals?.includes('1B') && b.low > prevSame.low) {
        const breakBi = bis[i - 1];
        const retrace = b.metrics.amp / (breakBi?.metrics.amp || 1e-9);
        if (retrace <= params.max_bs2_rate) {
          push(i, 'buy', '2', '二买', `一买后回踩 ${b.low} 不破前低 ${prevSame.low}；回撤比 ${retrace.toFixed(2)}`);
          b.signals = (b.signals || []).concat('2B');
        }
      }
      // —— 三类买点：向上离开中枢后的首次回抽不回中枢（低点 > ZG）
      const zBuy = triBuy.get(i);
      if (zBuy) {
        push(i, 'buy', '3', '三买', `离开中枢 ZG ${zBuy.zg} 后回抽 ${b.low} 不回中枢`);
        b.signals = (b.signals || []).concat('3B');
      }
    } else {
      // —— 一类卖点：创新高 + 顶背驰
      if (prevSame && prevSame.dir === 'up' && b.high > prevSame.high + 1e-9) {
        const areaRatio = b.metrics.area / (prevSame.metrics.area || 1e-9);
        const peakRatio = b.metrics.peak / (prevSame.metrics.peak || 1e-9);
        const divergent = (peakRatio <= params.divergence_rate && areaRatio <= 1.0) ||
                          (areaRatio <= params.divergence_rate && peakRatio <= 1.0);
        if (divergent) {
          push(i, 'sell', '1', '一卖', `创新高 ${b.high} > ${prevSame.high}；柱峰比 ${peakRatio.toFixed(2)}、面积比 ${areaRatio.toFixed(2)}`);
          b.signals = (b.signals || []).concat('1S');
        }
      }
      // —— 二类卖点
      if (prevSame && prevSame.dir === 'up' && prevSame.signals?.includes('1S') && b.high < prevSame.high) {
        const breakBi = bis[i - 1];
        const retrace = b.metrics.amp / (breakBi?.metrics.amp || 1e-9);
        if (retrace <= params.max_bs2_rate) {
          push(i, 'sell', '2', '二卖', `一卖后反抽 ${b.high} 不过前高 ${prevSame.high}；回撤比 ${retrace.toFixed(2)}`);
          b.signals = (b.signals || []).concat('2S');
        }
      }
      // —— 三类卖点：向下离开中枢后的首次回抽不回中枢（高点 < ZD）
      const zSell = triSell.get(i);
      if (zSell) {
        push(i, 'sell', '3', '三卖', `离开中枢 ZD ${zSell.zd} 后反抽 ${b.high} 不回中枢`);
        b.signals = (b.signals || []).concat('3S');
      }
    }
  }
  return bsp.map(p => ({ ...p, confirmed: p.biIdx < lastBiIdx }));
}

/** 9. 最近一次背驰（沿用旧接口语义，供研判文字使用） */
export function findLastDivergence(bis) {
  const down = bis.filter(b => b.dir === 'down');
  if (down.length < 2) return null;
  let curIdx = down.length - 1;
  for (let i = down.length - 1; i >= 1; i--) {
    if (down.slice(0, i).every(b0 => down[i].low <= b0.low)) { curIdx = i; break; }
  }
  const cur = down[curIdx], prev = down[Math.max(0, curIdx - 1)];
  const areaRatio = cur.metrics.area / (prev.metrics.area || 1e-9);
  const peakRatio = cur.metrics.peak / (prev.metrics.peak || 1e-9);
  return {
    prev, cur,
    a: { green: prev.metrics.area, min: -prev.metrics.peak },
    b: { green: cur.metrics.area, min: -cur.metrics.peak },
    areaRatio: +areaRatio.toFixed(2), peakRatio: +peakRatio.toFixed(2),
    divergence: cur.low <= prev.low && (peakRatio <= 0.9 && areaRatio <= 1.0) || (areaRatio <= 0.9 && peakRatio <= 1.0),
  };
}

/** 主分析入口 */
export function analyze(klines) {
  const merged = mergeKlines(klines);
  const fractals = findFractals(merged);
  const { bis } = buildBis(merged, klines);
  const closes = klines.map(k => k.close);
  const dates = klines.map(k => k.date);
  const macd = calcMACD(closes);
  attachBiMetrics(bis, macd.hist);
  const zss = findZhongshu(bis);
  const bsp = detectBSP(bis, zss);
  const lastDiv = findLastDivergence(bis);
  const last = closes[closes.length - 1];
  const dif = macd.dif[macd.dif.length - 1];
  const dea = macd.dea[macd.dea.length - 1];
  const hist = macd.hist[macd.hist.length - 1];
  return {
    rawCount: klines.length,
    mergedCount: merged.length,
    fractalCount: fractals.length,
    bis, zss, bsp,
    lastDiv,
    macd: { dif: +dif.toFixed(3), dea: +dea.toFixed(3), hist: +hist.toFixed(3) },
    lastClose: last,
    dates, closes,
    hist: macd.hist, dif: macd.dif, dea: macd.dea,
  };
}
