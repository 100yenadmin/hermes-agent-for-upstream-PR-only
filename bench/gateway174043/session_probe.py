"""Loopback control using the upstream gateway fixture. Save synthetic timings only."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tests.e2e.core.chaos.test_gateway_ws_drop_mid_turn import (
    FakeLLMServer, Text, _Viewer, _identify, hermetic_env, new_tag, write_chaos_home,
)

ANSWER = "The synthetic gateway reply arrived safely."
clock = time.monotonic


def probe(root):
    calls = []

    def respond(record):
        calls.append((clock(), record["body"]))
        return Text(ANSWER, chunk_chars=8, delay_per_chunk=0.005)

    with FakeLLMServer(respond, aux=lambda _: Text("short title")) as server:
        home, profile = write_chaos_home(root, server.base_url,
            extra="streaming:\n  enabled: true\nauxiliary:\n  title_generation:\n    enabled: false\n")
        env = hermetic_env(home, profile, new_tag())
        if os.getenv("WHEEL_DIR"):
            env["PYTHONPATH"] += os.pathsep + os.environ["WHEEL_DIR"]
        for key in list(env):
            if key.startswith(("XDG_", "DBUS_")):
                env.pop(key)
        env.update(HERMES_GATEWAY_LOCK_DIR=str(root/"locks"), HERMES_GATEWAY_MAX_STARTS="0")
        with (root/"gateway.log").open("wb") as log:
            proc = subprocess.Popen([sys.executable, "-m", "hermes_cli.main", "gateway", "run", "--quiet"],
                                    cwd=home, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            viewer = None
            try:
                until = clock()+90
                while not (desc := _identify(profile)):
                    assert proc.poll() is None and clock() < until, "gateway failed to start"
                    time.sleep(.1)
                viewer = _Viewer(profile, desc)
                sid = viewer.call("session.create", request_id="probe", source="cli")["session_id"]
                prior_hits = 0
                for i in range(2):
                    idx = len(viewer.frames)
                    calls.clear()
                    viewer.call("prompt.submit", session_id=sid, text="test", input_id=f"probe-{i}")
                    viewer.wait_for(lambda f: f.get("params", {}).get("type") == "message.delta"
                                    and (f["params"].get("payload") or {}).get("text"), "first words", idx)
                    viewer.wait_for(lambda f: f.get("params", {}).get("type") == "message.complete", "completion", idx)
                    events = [f["params"] for f in viewer.frames[idx:] if f.get("method") == "event"]
                    output = "".join((e.get("payload") or {}).get("text") or "" for e in events if e["type"]=="message.delta")
                    assert output.strip() == ANSWER and calls, "text parity"
                    hits = (root/"gateway.log").read_bytes().count(b"native-delta-encoded")
                    deltas = sum(e["type"] == "message.delta" for e in events)
                    assert hits-prior_hits == (deltas if sys.argv[1]=="rust" else 0), "wrong encoder in gateway child"
                    prior_hits = hits
                    row = dict(turn=i, arm=sys.argv[1], matched_text=True, deltas=deltas, cumulative_native_calls=hits)
                    print(row, flush=True)
                    with open("results/probe.jsonl", "a") as out:
                        print(json.dumps(row), file=out)
            finally:
                if viewer:
                    viewer.close()
                proc.terminate()
                try:
                    proc.wait(12)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    # Only used on disposable hosted runners. Late helper writes must not race
    # a per-turn recursive cleanup of the isolated sandbox.
    probe(Path(tempfile.mkdtemp(prefix="synthetic-gateway-")))
