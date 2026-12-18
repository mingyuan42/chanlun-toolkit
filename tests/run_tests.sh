#!/usr/bin/env bash
# 一键回归：重新用 Python 引擎跑示例数据 → 与 JS 引擎逐字段比对 → 与黄金样本比对
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${TMPDIR:-/tmp}/chanlun-kit-test"
mkdir -p "$OUT"

PY_ENGINE=skill/a-share-chan-report/scripts/chan_engine.py

echo "== 1/2 日线样本"
python3 "$PY_ENGINE" examples/cxkj_daily.csv --label "长鑫科技(688825) 日线" --json "$OUT/daily.json" > /dev/null
node tests/compare_engines.mjs examples/cxkj_daily.csv "$OUT/daily.json" examples/cxkj_daily.expected.json

echo "== 2/2 30分钟样本"
python3 "$PY_ENGINE" examples/cxkj_30min.csv --label "长鑫科技(688825) 30分钟" --json "$OUT/m30.json" > /dev/null
node tests/compare_engines.mjs examples/cxkj_30min.csv "$OUT/m30.json" examples/cxkj_30min.expected.json

echo "== 笔/中枢/买卖点 全部通过（JS 与 Python 逐字段一致，且与黄金样本一致）"
