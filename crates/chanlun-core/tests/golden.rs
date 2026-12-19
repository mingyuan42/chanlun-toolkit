//! 黄金样本回归：Rust 核心输出与 examples/*.expected.json 逐字段一致（数值容差 1e-6）

use chanlun_core::{analyze_csv, ENGINE_VERSION};
use serde_json::Value;

fn cmp(a: &Value, b: &Value, path: &str, diffs: &mut Vec<String>) {
    match (a, b) {
        (Value::Object(ma), Value::Object(mb)) => {
            for (k, v) in ma {
                match mb.get(k) {
                    Some(w) => cmp(v, w, &format!("{}.{}", path, k), diffs),
                    None => diffs.push(format!("{}.{}: 仅实际输出存在", path, k)),
                }
            }
            for k in mb.keys() {
                if !ma.contains_key(k) {
                    diffs.push(format!("{}.{}: 仅黄金样本存在", path, k));
                }
            }
        }
        (Value::Array(xa), Value::Array(xb)) => {
            if xa.len() != xb.len() {
                diffs.push(format!("{}: 长度 {} vs {}", path, xa.len(), xb.len()));
            }
            for (i, (x, y)) in xa.iter().zip(xb.iter()).enumerate() {
                cmp(x, y, &format!("{}[{}]", path, i), diffs);
            }
        }
        (Value::Number(na), Value::Number(nb)) => {
            let (x, y) = (na.as_f64().unwrap_or(f64::NAN), nb.as_f64().unwrap_or(f64::NAN));
            if (x - y).abs() > 1e-6 {
                diffs.push(format!("{}: {} vs {}", path, x, y));
            }
        }
        (Value::Null, Value::Null) => {}
        _ => {
            if a != b {
                diffs.push(format!("{}: {} vs {}", path, a, b));
            }
        }
    }
}

fn check(csv: &str, label: &str, golden_json: &str) {
    let r = analyze_csv(csv, label).expect("analyze_csv failed");
    assert_eq!(r.engine_version, ENGINE_VERSION);
    let actual = serde_json::to_value(&r).unwrap();
    let golden: Value = serde_json::from_str(golden_json).unwrap();
    let mut diffs = Vec::new();
    cmp(&actual, &golden, "", &mut diffs);
    assert!(diffs.is_empty(), "{} 与黄金样本存在 {} 处差异: {:?}", csv, diffs.len(), &diffs[..diffs.len().min(12)]);
    // v2.1 唯一性约束：三类买卖点数量 ≤ 中枢数
    let tri = r.bsp.iter().filter(|p| p.kind == "3").count();
    assert!(tri <= r.zss.len(), "三类买卖点数 {} 超过中枢数 {}", tri, r.zss.len());

    // v3.2 线段不变量：≥3 笔奇数、方向与首笔一致、首尾相接且方向交替、区间覆盖所含笔
    for (i, g) in r.segs.iter().enumerate() {
        assert!(g.bis >= 3 && g.bis % 2 == 1, "线段 #{} 笔数 {} 非 ≥3 奇数", i, g.bis);
        assert_eq!(g.bis, g.end_bi - g.start_bi + 1, "线段 #{} 笔区间不一致", i);
        assert_eq!(g.dir, r.bis[g.start_bi].dir, "线段 #{} 方向与起始笔不一致", i);
        if i > 0 {
            assert_eq!(g.start_bi, r.segs[i - 1].end_bi + 1, "线段 #{} 未首尾相接", i);
            assert_ne!(g.dir, r.segs[i - 1].dir, "线段 #{} 方向未交替", i);
        }
        assert!(matches!(g.basis.as_str(), "fx" | "fx_gap" | "tail"), "未知线段依据 {}", g.basis);
        // 第67课：第一种情况无缺口分型即确认；tail 必未确认；fx_gap 待确认或已由反向分型确认
        if g.basis == "fx" {
            assert!(g.confirmed, "线段 #{} 第一种情况应为已确认", i);
        }
        if g.basis == "tail" {
            assert!(!g.confirmed, "线段 #{} 尾部不应为已确认", i);
        }
        // 未确认的线段只能位于末尾（其后的线段划分尚未成立）
        if !g.confirmed {
            assert_eq!(i, r.segs.len() - 1, "未确认线段 #{} 之后不应再划出线段", i);
        }
        for b in &r.bis[g.start_bi..=g.end_bi] {
            assert!(b.high <= g.high + 1e-9 && b.low >= g.low - 1e-9, "线段 #{} 高低点未覆盖笔 {}", i, b.idx);
        }
    }
    // 第17/18/20课走势类型：盘整=仅1中枢或中枢重叠/方向不一致；趋势=≥2个依次同向且不重叠中枢
    assert_eq!(r.trend.legs.len(), r.zss.len().saturating_sub(1));
    assert_eq!(r.trend.zs_count, r.zss.len());
    match r.trend.kind.as_str() {
        "uptrend" => {
            assert!(r.zss.len() >= 2 && r.trend.legs.iter().all(|l| l.kind == "up"));
        }
        "downtrend" => {
            assert!(r.zss.len() >= 2 && r.trend.legs.iter().all(|l| l.kind == "down"));
        }
        "consolidation" => {}
        other => panic!("未知走势类型 {}", other),
    }
    // 买卖点失效位与状态（由原文定义推出）
    for p in &r.bsp {
        assert!(p.stop_price > 0.0, "{} 失效位非法", p.dt);
        assert!(matches!(p.status.as_str(), "valid" | "invalidated"));
        assert_eq!(p.status == "invalidated", p.invalidated_dt.is_some(), "{} 状态与失效日期不一致", p.dt);
    }
}

#[test]
fn daily_matches_golden() {
    check(
        concat!(env!("CARGO_MANIFEST_DIR"), "/../../examples/cxkj_daily.csv"),
        "长鑫科技(688825) 日线",
        include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/../../examples/cxkj_daily.expected.json")),
    );
}

#[test]
fn m30_matches_golden() {
    check(
        concat!(env!("CARGO_MANIFEST_DIR"), "/../../examples/cxkj_30min.csv"),
        "长鑫科技(688825) 30分钟",
        include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/../../examples/cxkj_30min.expected.json")),
    );
}

#[test]
fn bad_input_reports_error() {
    assert!(chanlun_core::analyze_csv_str("date,open\n2026-01-01,1\n", "x").is_err());
    assert!(chanlun_core::analyze_klines(&[], "x", None).is_err());
}
