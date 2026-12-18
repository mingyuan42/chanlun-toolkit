#!/usr/bin/env bash
# 构建 chanlun-core 的 WebAssembly 产物（wasm-bindgen --target web）
#
# 依赖：
#   rustup target add wasm32-unknown-unknown
#   wasm-bindgen CLI —— 版本需与 Cargo.lock 中的 wasm-bindgen 一致（0.2.130）：
#     cargo install wasm-bindgen-cli --version 0.2.130 --locked --force
#
# 产物：packages/chanlun-wasm/pkg/{chanlun_wasm.js, chanlun_wasm_bg.wasm, chanlun_wasm.d.ts}
#
# 用法：
#   bash scripts/build-wasm.sh              # 仅构建到 packages/chanlun-wasm/pkg
#   bash scripts/build-wasm.sh --sync-site  # 构建后同步到 ../chanlun-studio/src/engine/wasm/
# 可选环境变量：CARGO_TARGET_DIR（默认 ./target）；WASM_BINDGEN（默认 PATH 中的 wasm-bindgen）
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$ROOT/target}"
WASM_BINDGEN="${WASM_BINDGEN:-wasm-bindgen}"

if ! command -v "$WASM_BINDGEN" >/dev/null 2>&1; then
  echo "未找到 wasm-bindgen CLI。安装：cargo install wasm-bindgen-cli --version 0.2.130 --locked" >&2
  exit 1
fi

echo "[1/2] cargo build --release --target wasm32-unknown-unknown -p chanlun-wasm"
cargo build --release --target wasm32-unknown-unknown -p chanlun-wasm

OUT="$ROOT/packages/chanlun-wasm/pkg"
mkdir -p "$OUT"
echo "[2/2] wasm-bindgen --target web --out-dir packages/chanlun-wasm/pkg"
"$WASM_BINDGEN" --target web --out-dir "$OUT" --out-name chanlun_wasm \
  "$CARGO_TARGET_DIR/wasm32-unknown-unknown/release/chanlun_wasm.wasm"
ls -la "$OUT/chanlun_wasm.js" "$OUT/chanlun_wasm_bg.wasm" "$OUT/chanlun_wasm.d.ts"

if [[ "${1:-}" == "--sync-site" ]]; then
  SITE="${2:-$ROOT/../chanlun-studio/src/engine/wasm}"
  mkdir -p "$SITE"
  cp "$OUT/chanlun_wasm.js" "$OUT/chanlun_wasm_bg.wasm" "$SITE/"
  echo "synced -> $SITE"
fi
echo "完成。验证：node tests/test_wasm.mjs"
