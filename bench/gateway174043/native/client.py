"""Independent client process. Only timestamps and control messages cross stdout."""
import asyncio
import json
import sys
import time
from contextlib import AsyncExitStack

from websockets.asyncio.client import connect

clock = time.monotonic_ns
GET = b"GET /events HTTP/1.1\r\nHost: localhost\r\n\r\n"
OK = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
START = {"type": "start", "sample_rate": 24000, "channels": 1}
END = {"type": "end"}


def text(sid, i):
    return f"{sid}/{i} hello 世界 🐑"


def pcm(sid, i):
    # 20 ms of synthetic signed mono samples at 24 kHz.
    return bytes([sid, i]) * 480


async def open_client(stack, mode, port):
    if mode == "sse":
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        stack.callback(writer.close)
        writer.write(GET)
        await writer.drain()
        assert await reader.readexactly(len(OK)) == OK

        async def receive():
            return await reader.readuntil(b"\n\n")
        return receive
    socket = await stack.enter_async_context(connect(
        f"ws://127.0.0.1:{port}", compression=None, ping_interval=None, proxy=None,
    ))
    return socket.recv


async def receive_wave(receive, mode, sid, count, wave):
    if mode == "pcm":
        assert json.loads(await receive()) == START
    elif mode == "sse":
        role = json.loads((await receive())[6:])
        assert role["choices"][0]["delta"] == {"role": "assistant"}
    frames = [await receive()]
    first = clock()
    for _ in range(count - 1):
        frames.append(await receive())
    if mode == "pcm":
        assert json.loads(await receive()) == END
    elif mode == "sse":
        stop = json.loads((await receive())[6:])
        assert stop["choices"][0]["finish_reason"] == "stop"
        assert await receive() == b"data: [DONE]\n\n"
    last = clock()
    for i, frame in enumerate(frames):
        if mode == "pcm":
            assert frame == pcm(sid, i)
        elif mode == "sse":
            assert frame.startswith(b"data: ")
            item = json.loads(frame[6:])
            assert item["id"] == str(sid)
            assert item["choices"][0]["delta"] == {"content": text(sid, i)}
        else:
            assert isinstance(frame, str)
            p = json.loads(frame)["params"]
            assert p["type"] == "message.delta" and p["session_id"] == str(sid)
            assert p["seq"] == wave * count + i + 1 and p["payload"] == {"text": text(sid, i)}
    return first, last


async def run():
    while line := sys.stdin.readline():
        ports, mode, count, waves = json.loads(line)
        async with AsyncExitStack() as stack:
            clients = [await open_client(stack, mode, port) for port in ports]
            print("ready", flush=True)
            for wave in range(waves):
                times = await asyncio.gather(*(receive_wave(c, mode, i, count, wave)
                                               for i, c in enumerate(clients)))
                print(json.dumps(times), flush=True)
            assert sys.stdin.readline().strip() == "close"
        print("closed", flush=True)


if __name__ == "__main__":
    asyncio.run(run())
