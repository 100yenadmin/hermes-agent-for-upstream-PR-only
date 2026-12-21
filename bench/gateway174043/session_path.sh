#!/bin/bash
# Run only on a fresh checkout in an ephemeral Linux CI job.
set -euo pipefail
pwd
git rev-parse HEAD
b=bench/gateway174043
export WHEEL_DIR="$RUNNER_TEMP/orjson"
curl -fsSL --retry 2 -o "$RUNNER_TEMP/orjson.whl" https://files.pythonhosted.org/packages/51/30/cc2d69d5ce0ad9b84811cdf4a0cd5362ac27205a921da524ff42f26d65e0/orjson-3.11.5-cp314-cp314-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
echo "fa1863e75b92891f553b7922ce4ee10ed06db061e104f2b7815de80cdcb135ad  $RUNNER_TEMP/orjson.whl" | sha256sum --check
unzip -q "$RUNNER_TEMP/orjson.whl" -d "$WHEEL_DIR"
export PYTHONPATH="$PWD:$WHEEL_DIR" PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=123
"$HERMES_PYTHON" -c 'import orjson,sys; print(sys.version,orjson.__version__)'
arms=(base python rust)
for block in 0 1 2 3 4; do
  for offset in 0 1 2; do
    arm=${arms[$(((block+offset)%3))]}
    if [[ $arm != base ]]; then git apply "$b/wakeup.patch"; fi
    if [[ $arm == rust ]]; then git apply "$b/stamp.patch"; fi
    "$HERMES_PYTHON" "$b/session_path.py" "$arm" "$block"
    if [[ $block == 0 ]]; then
      # Separate proof with the real gateway child. Emit no request data.
      if [[ $arm == rust ]]; then
        sed -i '/raw = orjson.dumps(params)/a\            __import__("os").write(2, b"native-delta-encoded")' tui_gateway/event_replay.py
      fi
      "$HERMES_PYTHON" "$b/session_probe.py" "$arm" "$block"
      if [[ $arm == rust ]]; then
        sed -i '/__import__("os").write(2, b"native-delta-encoded")/d' tui_gateway/event_replay.py
      fi
    fi
    if [[ $arm == rust ]]; then git apply -R "$b/stamp.patch"; fi
    if [[ $arm != base ]]; then git apply -R "$b/wakeup.patch"; fi
  done
done
