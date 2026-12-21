"""Measure the existing Hermes writer through concurrent loopback WebSockets."""
import asyncio
import json
import resource
import sys
import time
from contextlib import AsyncExitStack
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect

from replay import frames
from tui_gateway.ws import WSTransport

arm, block = sys.argv[1], int(sys.argv[2])
clock = time.perf_counter


class Sender:
    def __init__(self, socket):
        self.send_text = socket.send


async def run(load):
    peers = asyncio.Queue()

    async def accept(socket):
        await peers.put(WSTransport(Sender(socket), asyncio.get_running_loop()))
        await socket.wait_closed()

    async with AsyncExitStack() as stack:
        srv = await stack.enter_async_context(serve(accept, "127.0.0.1", 0, compression=None))
        port = srv.sockets[0].getsockname()[1]
        pairs = []
        for i in range(load):
            client = await stack.enter_async_context(connect(f"ws://127.0.0.1:{port}", compression=None))
            pairs.append((client, await peers.get(), frames(i)))

        async def wave():
            # A common timestamp includes time spent behind other sessions on this loop.
            start = clock()
            async def one(client, writer, batch):
                assert await writer.write_many_async(batch)
                first = await client.recv()
                visible = clock()
                lines = [first] + [await client.recv() for _ in range(len(batch)-1)]
                end = clock()
                assert [json.loads(line) for line in lines] == batch
                return [(visible-start)*1000, (end-start)*1000]
            return await asyncio.gather(*(one(*p) for p in pairs))

        for _ in range(3):
            await wave()
        cpu, start = time.process_time(), clock()
        samples = []
        for _ in range(256//load):
            samples.extend(await wave())
        wall, cpu = clock()-start, time.process_time()-cpu
        assert len(samples)==256
        with open("results/wire.jsonl", "a") as out:
            print(json.dumps(dict(arm=arm, block=block, load=load, cpu_ms=cpu*1000/len(samples),
                                  rate=len(samples)/wall, rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                  samples=samples)),file=out)


async def main():
    for load in [1,8,32]:
        await asyncio.wait_for(run(load),30)
    print("loopback parity",arm,block,flush=True)


asyncio.run(main())
