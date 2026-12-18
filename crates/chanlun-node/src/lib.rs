//! chanlun-node · chanlun-core 的 TypeScript/Node 接口（napi-rs 原生插件）
//!
//! 由 `packages/chanlun-node` 包装为可安装的 npm 包，TypeScript 类型见同目录 `index.d.ts`。

use chanlun_core::{analyze_csv, analyze_klines, Kline, ENGINE_VERSION};
use napi_derive::napi;
use serde_json::Value;

fn to_value<T: serde::Serialize>(v: &T) -> napi::Result<Value> {
    serde_json::to_value(v).map_err(|e| napi::Error::from_reason(e.to_string()))
}

/// 引擎版本号，如 "v3.0.0"
#[napi]
pub fn version() -> &'static str {
    ENGINE_VERSION
}

/// 分析 CSV 文件，返回结构化对象（字段与 examples/*.expected.json 一致）
#[napi]
pub fn analyze_csv_native(path: String, label: Option<String>) -> napi::Result<Value> {
    let label = label.unwrap_or_else(|| "标的".to_string());
    let r = analyze_csv(&path, &label).map_err(napi::Error::from_reason)?;
    to_value(&r)
}

/// 分析 K 线数组：`klinesJson` 为 `[{"date","open","high","low","close","volume"}, ...]`
#[napi]
pub fn analyze_klines_native(klines_json: String, label: Option<String>) -> napi::Result<Value> {
    let label = label.unwrap_or_else(|| "标的".to_string());
    let klines: Vec<Kline> = serde_json::from_str(&klines_json).map_err(|e| napi::Error::from_reason(e.to_string()))?;
    let r = analyze_klines(&klines, &label, None).map_err(napi::Error::from_reason)?;
    to_value(&r)
}
