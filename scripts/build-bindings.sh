#!/usr/bin/env bash
# 构建 Rust 引擎的两种语言绑定：
#   - TypeScript/Node：cargo 编译 crates/chanlun-node → packages/chanlun-node/chanlun.node（napi 原生插件）
#   - Python：maturin 编译 crates/chanlun-py → dist/wheels/chanlun_rs-*.whl（PyO3 扩展模块 chanlun_rs）
#
# 用法：
#   bash scripts/build-bindings.sh            # 构建两种绑定
#   bash scripts/build-bindings.sh --install-py  # 构建后顺便 pip install 生成的 wheel
# 可选环境变量：CARGO_TARGET_DIR（默认 ./target）
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$ROOT/target}"

echo "[1/2] 构建 Node/TypeScript 原生插件（crates/chanlun-node）"
cargo build --release -p chanlun-node
case "$(uname -s)" in
  Darwin) LIB="$CARGO_TARGET_DIR/release/libchanlun_node.dylib" ;;
  Linux) LIB="$CARGO_TARGET_DIR/release/libchanlun_node.so" ;;
  MINGW*|MSYS*|CYGWIN*) LIB="$CARGO_TARGET_DIR/release/chanlun_node.dll" ;;
  *) echo "未知平台 $(uname -s)" >&2; exit 1 ;;
esac
cp "$LIB" "$ROOT/packages/chanlun-node/chanlun.node"
echo "      -> packages/chanlun-node/chanlun.node ($(wc -c < "$ROOT/packages/chanlun-node/chanlun.node" | tr -d ' ') bytes)"

echo "[2/2] 构建 Python 扩展 wheel（crates/chanlun-py）"
if ! command -v maturin >/dev/null 2>&1; then
  echo "      未检测到 maturin，请先执行：pip install maturin" >&2
  exit 1
fi
mkdir -p "$ROOT/dist/wheels"
(cd "$ROOT/crates/chanlun-py" && maturin build --release --out "$ROOT/dist/wheels")
WHL=$(ls -t "$ROOT"/dist/wheels/chanlun_rs-*.whl | head -1)
echo "      -> $WHL"

if [[ "${1:-}" == "--install-py" ]]; then
  echo "[pip] 安装 $WHL"
  python3 -m pip install -q --force-reinstall "$WHL"
fi
echo "完成。验证：python3 tests/test_python_api.py && node tests/test_node_api.mjs"
