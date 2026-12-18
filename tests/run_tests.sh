#!/usr/bin/env bash
# 一键回归：Rust 核心黄金样本 → Rust CLI → Python 接口 → TypeScript/Node 接口
# 前置：Rust 工具链；pip install ./crates/chanlun-py（或 wheel）；bash scripts/build-bindings.sh
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${TMPDIR:-/tmp}/chanlun-kit-test"
mkdir -p "$OUT"

echo "== 1/4 cargo test（核心算法单测 + 黄金样本回归）"
# 仅测核心库：chanlun-py 为 extension-module，测试可执行文件不链接 libpython
cargo test -p chanlun-core --quiet

echo "== 2/4 Rust CLI 输出与黄金样本一致"
cargo run -q --release -p chanlun-core --bin chanlun -- examples/cxkj_daily.csv \
  --label "长鑫科技(688825) 日线" --json "$OUT/rust_daily.json" > /dev/null
python3 tests/compare_expected.py "$OUT/rust_daily.json" examples/cxkj_daily.expected.json
cargo run -q --release -p chanlun-core --bin chanlun -- examples/cxkj_30min.csv \
  --label "长鑫科技(688825) 30分钟" --json "$OUT/rust_m30.json" > /dev/null
python3 tests/compare_expected.py "$OUT/rust_m30.json" examples/cxkj_30min.expected.json

echo "== 3/4 Python 接口（chanlun_rs / skill chan_engine.py）"
python3 tests/test_python_api.py

echo "== 4/4 TypeScript/Node 接口（packages/chanlun-node）"
node tests/test_node_api.mjs

echo "ALL PASS"
