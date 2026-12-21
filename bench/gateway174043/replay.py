"""One process per arm/block. Exercise the real Hermes consumers with recording sinks."""
import asyncio
import json
import logging
import math
import resource
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from gateway.stream_consumer import GatewayStreamConsumer
from tests.gateway.test_streaming_tts_consumer import FakeVoiceAdapter, FakeStreamer, _make_consumer
from tui_gateway import ws

clock = time.perf_counter
arm, block = sys.argv[1], int(sys.argv[2])
output = Path("results/replay.jsonl")
text = "The synthetic gateway reply arrived safely."


class Messaging:
    MAX_MESSAGE_LENGTH = 4096

    def __init__(self):
        self.items = []

    async def send(self, *, content, **kwargs):
        self.items.append((clock(), content))
        return SimpleNamespace(success=True, message_id="one")

    edit_message = send


async def message(idx, delay, variant):
    adapter = Messaging()
    consumer = GatewayStreamConsumer(adapter, str(idx))
    task = asyncio.create_task(consumer.run())
    await asyncio.sleep(delay)
    # A worker posts either a completed short burst, or a longer streamed reply.
    def produce():
        t0 = clock()
        if variant == "tool":
            consumer.on_delta("<think>private</think>")
        chunks = [text] if variant == "short" else [text[i:i+3] for i in range(0, len(text), 3)]
        for chunk in chunks:
            consumer.on_delta(chunk)
        if variant != "long":
            consumer.finish(text)
        return t0, clock(), consumer._queue.qsize()
    start, boundary, depth = await asyncio.to_thread(produce)
    if variant == "long":
        await asyncio.sleep(.065)
        boundary = clock()
        consumer.finish(text)
    await task
    end = clock()
    assert adapter.items and adapter.items[-1][1] == text and consumer.already_sent
    assert all("private" not in msg for _, msg in adapter.items)
    assert len(adapter.items) <= (2 if variant == "long" else 1)
    return dict(first=(adapter.items[0][0]-start)*1000, last=(end-boundary)*1000,
                frames=len(adapter.items), depth=depth, variant=variant)


class Socket:
    def __init__(self):
        self.lines = []

    async def send_text(self, line):
        self.lines.append((clock(), line))


def frames(idx):
    return [dict(jsonrpc="2.0", method="event",
                 params=dict(type="message.delta", session_id=str(idx), seq=i,
                             payload=dict(text="Hello 世界 🐑" if i % 2 else "stream "))) for i in range(32)]


async def websocket(idx, delay, variant):
    sock = Socket()
    transport = ws.WSTransport(sock, asyncio.get_running_loop())
    batch = frames(idx)
    start = clock()
    await transport.write_many_async(batch)
    end = clock()
    assert [json.loads(line) for _, line in sock.lines] == batch
    return dict(first=(sock.lines[0][0]-start)*1000, last=(end-start)*1000, frames=len(batch))


class Voice(FakeVoiceAdapter):
    async def write_streaming_tts(self, handle, chunk):
        if not self.written_chunks:
            self.first = clock()
        await super().write_streaming_tts(handle, chunk)


class Source(FakeStreamer):
    def stream(self, clause):
        self.called = clock()
        yield from super().stream(clause)


async def voice(idx, delay, variant):
    adapter, source = Voice(), Source(chunks_per_clause=2)
    consumer = _make_consumer(adapter, str(idx), asyncio.get_running_loop(), source)
    consumer.start()
    start = clock()
    consumer.on_delta(text + " ")
    consumer.finish()
    assert await consumer.wait_complete(timeout=5) and not consumer.dropped
    end = clock()
    assert adapter.written_chunks == [b"chunk-1-0", b"chunk-1-1"] and adapter.finish_count == 1
    return dict(first=(adapter.first-start)*1000, last=(end-start)*1000, frames=2,
                to_provider=(source.called-start)*1000)


def record(row):
    with output.open("a") as out:
        print(json.dumps(dict(arm=arm, block=block, **row)), file=out)


async def main():
    for name, run in (("message", message), ("ws", websocket), ("voice", voice)):
        await run(0, .002, "short")
        for load in [1, 8, 32]:
            samples = []
            cpu, wall = time.process_time(), clock()
            for group in range(math.ceil(40/load)):
                # Sweep the 50 ms poll at the same phase offsets in every arm.
                tasks = [run(i, .001 + ((group*load+i+block*7)*17 % 45)/1000,
                             ("short", "burst", "tool", "long")[(group*load+i+block)%4])
                         for i in range(load)]
                samples.extend(await asyncio.wait_for(asyncio.gather(*tasks), 10))
            wall, cpu = clock()-wall, time.process_time()-cpu
            record(dict(path=name, load=load, cpu_ms=cpu*1000/len(samples), rate=len(samples)/wall,
                        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, samples=samples))
    log = logging.getLogger("encode")
    batch = frames(1)
    start = clock()
    for _ in range(500):
        for frame in batch:
            ws.serialize_frame(frame, "loopback", log)
    record(dict(path="encode", us=(clock()-start)*1e6/(500*len(batch))))
    print("verified", arm, block, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
