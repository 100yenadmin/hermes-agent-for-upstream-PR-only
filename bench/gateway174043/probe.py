"""Loopback control using the upstream gateway fixture. Save synthetic timings only."""
import json
import re
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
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
                for i in range(2):
                    idx = len(viewer.frames)
                    calls.clear()
                    submitted = clock()
                    viewer.call("prompt.submit", session_id=sid, text="test", input_id=f"probe-{i}")
                    viewer.wait_for(lambda f: f.get("params", {}).get("type") == "message.delta"
                                    and (f["params"].get("payload") or {}).get("text"), "first words", idx)
                    first = clock()
                    viewer.wait_for(lambda f: f.get("params", {}).get("type") == "message.complete", "completion", idx)
                    events = [f["params"] for f in viewer.frames[idx:] if f.get("method") == "event"]
                    output = "".join((e.get("payload") or {}).get("text") or "" for e in events if e["type"]=="message.delta")
                    assert output.strip() == ANSWER and calls, "text parity"
                    complete = clock()
                    arrival, data = calls[0]
                    req = urllib.request.Request(server.base_url + "/chat/completions", json.dumps(data).encode(),
                                                 {"Content-Type": "application/json"})
                    start = clock()
                    with urllib.request.urlopen(req, timeout=5) as response:
                        for line in response:
                            if b"synt" in line:
                                break
                        else:
                            raise AssertionError("missing direct output")
                        direct = (clock()-start)*1000
                        response.read()
                    row = dict(turn=i, direct_ms=direct, request_ms=(arrival-submitted)*1000,
                               text_ms=(first-submitted)*1000, complete_ms=(complete-submitted)*1000)
                    paths = [root/"gateway.log", *(profile/"logs").glob("*.log")]
                    marks = [line for path in paths for line in path.read_text(errors="replace").splitlines()
                             if "Turn timing:" in line and "http_send=" in line]
                    if marks:
                        row["trace_ms"] = {k:int(v) for k,v in re.findall(
                            r"\b(agent_ready|worker_start|prompt_built|http_send|headers|first_delta)=(\d+)", marks[-1])}
                    row.update(arm=sys.argv[1] if len(sys.argv)>1 else "base", sample=int(sys.argv[2]) if len(sys.argv)>2 else 0)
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
