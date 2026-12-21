#!/bin/bash
set -euo pipefail
pwd
git rev-parse HEAD
b=bench/gateway174043/native
export PYTHONPATH="$PWD:$RUNNER_TEMP/native" PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=123
export PYO3_PYTHON="$HERMES_PYTHON" CARGO_TARGET_DIR="$RUNNER_TEMP/target"
mkdir -p "$RUNNER_TEMP/native" results
cargo --version
"$HERMES_PYTHON" -c 'import sys,websockets; print(sys.version,websockets.__version__)'
cargo build --manifest-path "$b/Cargo.toml" --locked --release
cp "$CARGO_TARGET_DIR/release/libhermes_wire.so" "$RUNNER_TEMP/native/hermes_wire.so"
"$HERMES_PYTHON" "$b/compare.py" checks
arms=(base python rust batch)
for block in 0 1 2 3 4; do
  for offset in 0 1 2 3; do
    arm=${arms[$(((block+offset)%4))]}
    "$HERMES_PYTHON" "$b/compare.py" "$arm" "$block"
  done
done
