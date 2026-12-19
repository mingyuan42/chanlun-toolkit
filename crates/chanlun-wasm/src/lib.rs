//! # chanlun-wasm · chanlun-core 的 WebAssembly 接口
//!
//! 以 `wasm-bindgen --target web` 构建，浏览器（`init(wasmUrl)`）与 Node 22（`init(fs.readFileSync(...))`）均可加载。
//! WASM 环境没有文件系统，因此**不暴露** `analyze_csv`；输入为 K 线 JSON 字符串。
//!
//! 导出：
//! - [`engine_version`]：引擎版本号（如 `v3.2.0`）
//! - [`analyze_klines_json`]：输入 K 线 JSON 数组，返回扩展 JSON——
//!   在标准 [`chanlun_core::Analysis`] 全部字段之上追加 `macd_series{dif,dea,hist}`、`rsi_series`、`dates`、`closes`、`raw_count`，
//!   供前端图表绘制逐 bar 的 MACD 柱与日期轴（核心 schema 与黄金样本保持不变）。
//!
//! 口径与 `chanlun_core::analyze_klines` 完全一致（直接调用它），本层只做序列化与两个附加字段。

use chanlun_core::{analyze_klines, macd, rsi, Kline, ENGINE_VERSION};
use wasm_bindgen::prelude::*;

/// 引擎版本号，如 `"v3.2.0"`
#[wasm_bindgen]
pub fn engine_version() -> String {
    ENGINE_VERSION.to_string()
}

/// 与核心库 `norm_dt` 一致的日期规范化（升序排序与日期轴对齐用）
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

fn round_to(x: f64, n: i32) -> f64 {
    format!("{:.*}", n as usize, x).parse::<f64>().unwrap_or(x)
}

/// 分析 K 线数组（JSON 字符串）。
///
/// 入参：`[{"date":"2026-07-27","open":49.5,"high":55.03,"low":38.11,"close":49.0,"volume":29901292}, ...]`
/// 返回：标准 `Analysis` JSON（snake_case，同 Python/Node 接口）+ `macd_series` + `rsi_series` + `dates` + `closes` + `raw_count`
#[wasm_bindgen]
pub fn analyze_klines_json(klines_json: &str, label: &str) -> Result<String, JsError> {
    let klines: Vec<Kline> = serde_json::from_str(klines_json)
        .map_err(|e| JsError::new(&format!("K线 JSON 解析失败: {e}")))?;
    if klines.is_empty() {
        return Err(JsError::new("K线为空：至少需要 1 根 K 线"));
    }

    // 与核心库同序：按规范化后的日期升序（稳定排序）
    let mut sorted = klines.clone();
    sorted.sort_by(|a, b| norm_dt(&a.date).cmp(&norm_dt(&b.date)));
    let dates: Vec<String> = sorted.iter().map(|k| norm_dt(&k.date)).collect();
    let closes: Vec<f64> = sorted.iter().map(|k| k.close).collect();
    let m = macd(&closes, 12, 26, 9);
    let rsi_series: Vec<f64> = rsi(&closes, 14).iter().map(|&x| round_to(x, 2)).collect();

    let analysis = analyze_klines(&klines, label, None).map_err(|e| JsError::new(&e))?;
    let mut v = serde_json::to_value(&analysis).map_err(|e| JsError::new(&e.to_string()))?;
    let obj = v
        .as_object_mut()
        .ok_or_else(|| JsError::new("内部错误：Analysis 序列化结果不是对象"))?;
    obj.insert(
        "engine_version".into(),
        serde_json::Value::String(analysis.engine_version.clone()),
    );
    obj.insert(
        "macd_series".into(),
        serde_json::json!({
            "dif": m.dif.iter().map(|&x| round_to(x, 4)).collect::<Vec<_>>(),
            "dea": m.dea.iter().map(|&x| round_to(x, 4)).collect::<Vec<_>>(),
            "hist": m.hist.iter().map(|&x| round_to(x, 4)).collect::<Vec<_>>(),
        }),
    );
    obj.insert("rsi_series".into(), serde_json::json!(rsi_series));
    obj.insert("dates".into(), serde_json::json!(dates));
    obj.insert("closes".into(), serde_json::json!(closes));
    obj.insert("raw_count".into(), serde_json::json!(klines.len()));

    serde_json::to_string(&v).map_err(|e| JsError::new(&e.to_string()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn norm_dt_matches_core() {
        assert_eq!(norm_dt("2026-07-27"), "2026-07-27 00:00");
        assert_eq!(norm_dt("2026/11/05 10:00:00"), "2026-11-05 10:00");
    }

    #[test]
    fn round_matches_core() {
        // 与 chanlun-core 单测同口径（round-half-even，按二进制真值）
        assert_eq!(round_to((60.6 + 54.91) / 2.0, 2), 57.75);
        assert_eq!(round_to(0.93061, 3), 0.931);
    }
}
