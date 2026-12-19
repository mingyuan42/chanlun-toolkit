//! chanlun-py · chanlun-core 的 Python 接口
//!
//! 以原生扩展模块 `chanlun_rs` 提供，函数返回 JSON 字符串或基础类型；
//! 高层 Python API（dict 化、CLI、研报链路）由 `skill/a-share-chan-report/scripts/chan_engine.py` 封装。

use chanlun_core::{analyze_csv, analyze_csv_str, analyze_klines, parse_csv, summary_text, ENGINE_VERSION};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// 引擎版本号（语义化版本，如 "v3.2.0"）
#[pyfunction]
fn version() -> &'static str {
    ENGINE_VERSION
}

/// 分析 CSV 文件，返回结构化结果的 JSON 字符串（snake_case 字段，与 examples/*.expected.json 一致）
#[pyfunction]
#[pyo3(signature = (path, label = "标的".to_string()))]
fn analyze_csv_json(path: &str, label: String) -> PyResult<String> {
    let r = analyze_csv(path, &label).map_err(PyValueError::new_err)?;
    serde_json::to_string(&r).map_err(|e| PyValueError::new_err(e.to_string()))
}

/// 分析 CSV 文本内容，返回 JSON 字符串
#[pyfunction]
#[pyo3(signature = (csv_text, label = "标的".to_string()))]
fn analyze_csv_text_json(csv_text: &str, label: String) -> PyResult<String> {
    let r = analyze_csv_str(csv_text, &label).map_err(PyValueError::new_err)?;
    serde_json::to_string(&r).map_err(|e| PyValueError::new_err(e.to_string()))
}

/// 分析 K 线数组：`klines_json` 为 `[{"date","open","high","low","close","volume"}, ...]` 的 JSON
#[pyfunction]
#[pyo3(signature = (klines_json, label = "标的".to_string()))]
fn analyze_klines_json(klines_json: &str, label: String) -> PyResult<String> {
    let klines: Vec<chanlun_core::Kline> = serde_json::from_str(klines_json).map_err(|e| PyValueError::new_err(e.to_string()))?;
    let r = analyze_klines(&klines, &label, None).map_err(PyValueError::new_err)?;
    serde_json::to_string(&r).map_err(|e| PyValueError::new_err(e.to_string()))
}

/// 解析 CSV 文本为 K 线数组 JSON（供调用方二次加工）
#[pyfunction]
fn parse_csv_json(csv_text: &str) -> PyResult<String> {
    let k = parse_csv(csv_text).map_err(PyValueError::new_err)?;
    serde_json::to_string(&k).map_err(|e| PyValueError::new_err(e.to_string()))
}

/// 人类可读的结构摘要（与 Rust CLI 的 stdout 一致）
#[pyfunction]
#[pyo3(signature = (path, label = "标的".to_string()))]
fn summary(path: &str, label: String) -> PyResult<String> {
    let r = analyze_csv(path, &label).map_err(PyValueError::new_err)?;
    Ok(summary_text(&r))
}

#[pymodule]
fn chanlun_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", ENGINE_VERSION)?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_function(wrap_pyfunction!(analyze_csv_json, m)?)?;
    m.add_function(wrap_pyfunction!(analyze_csv_text_json, m)?)?;
    m.add_function(wrap_pyfunction!(analyze_klines_json, m)?)?;
    m.add_function(wrap_pyfunction!(parse_csv_json, m)?)?;
    m.add_function(wrap_pyfunction!(summary, m)?)?;
    Ok(())
}
