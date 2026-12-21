"""Publish real session events from worker threads to concurrent loopback clients."""
import asyncio
import json
import resource
import sys
import time
from contextlib import AsyncExitStack
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect

from gateway.session_events import SessionEvents
from tui_gateway import event_replay
from tui_gateway.ws import WSTransport

arm, block = sys.argv[1], int(sys.argv[2])
clock = time.perf_counter
texts = ["Hello 世界 🐑", "stream "] * 16


class Sink:
    def __init__(self, socket):
        self.socket = socket
        self.first = None

    async def send_text(self, line):
        if self.first is None:
            self.first = clock()
        await self.socket.send(line)
        if self.first_sent is None:
            self.first_sent = clock()


def coverage():
    # Outside the timed path, check both actual encoder selection and replay bytes.
    from unittest.mock import patch
    import orjson
    events = SessionEvents()
    with patch.object(orjson, "dumps", wraps=orjson.dumps) as encode:
        events.publish("example", {"text": texts[0]}, event_type="message.delta")
        calls = encode.call_count
    assert calls == int(arm == "rust")
    seq, raw, size = event_replay._replay_buffers[events._key][-1]
    assert seq == 1 and size == len(raw) and json.loads(raw)["payload"]["text"] == texts[0]
    return calls


async def run(load):
    peers = asyncio.Queue()
    async def accept(socket):
        sink = Sink(socket)
        events = SessionEvents()
        assert events.fanout.attach(WSTransport(sink, asyncio.get_running_loop()))
        await peers.put((events, sink))
        await socket.wait_closed()

    async with AsyncExitStack() as stack:
        srv = await stack.enter_async_context(serve(accept, "127.0.0.1", 0, compression=None))
        port = srv.sockets[0].getsockname()[1]
        pairs = []
        for i in range(load):
            client = await stack.enter_async_context(connect(f"ws://127.0.0.1:{port}", compression=None))
            events, sink = await peers.get()
            pairs.append((client, events, sink, str(i)))

        async def wave():
            start = clock()
            async def one(client, events, sink, sid):
                sink.first = sink.first_sent = None
                prior = events.sequence
                def publish():
                    worker = clock()
                    for i, text in enumerate(texts):
                        assert events.publish(sid, {"text": text}, event_type="message.delta")
                        if not i:
                            first_return = clock()
                    return worker, first_return
                work = asyncio.create_task(asyncio.to_thread(publish))
                first = await client.recv()
                visible = clock()
                lines = [first] + [await client.recv() for _ in range(len(texts)-1)]
                end = clock()
                worker, first_return = await work
                for pos, line in enumerate(lines, 1):
                    params = json.loads(line)["params"]
                    assert params["seq"] == prior+pos and params["session_id"] == sid
                    assert params["type"] == "message.delta" and params["payload"] == {"text":texts[pos-1]}
                assert events.sequence == prior+len(texts)
                return [(t-start)*1000 for t in (visible, end, worker, first_return, sink.first, sink.first_sent)]
            return await asyncio.gather(*(one(*p) for p in pairs))

        for _ in range(2):
            await wave()
        cpu, start = time.process_time(), clock()
        samples = []
        for _ in range(64//load):
            samples.extend(await wave())
        wall, cpu = clock()-start, time.process_time()-cpu
        assert len(samples)==64
        with open("results/wire.jsonl", "a") as out:
            print(json.dumps(dict(arm=arm, block=block, load=load, cpu_ms=cpu*1000/len(samples),
                                  rate=len(samples)/wall, rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                  native_per_checked_delta=hits, samples=samples)),file=out)


async def main():
    for load in [1,8,32]:
        await asyncio.wait_for(run(load),45)
    print("session parity",arm,block,flush=True)


if __name__ == "__main__":
    hits = coverage()
    asyncio.run(main())
