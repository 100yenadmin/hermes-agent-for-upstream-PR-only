"""Exercise the outbound transport after publication or provider output."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import resource
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path

from gateway.platforms.api_server import _sse_frame
from gateway.session_events import SessionEvents
from client import START, END, text, pcm, open_client, receive_wave
from peers import attach, make_peer

clock = time.monotonic_ns
CASES = {
    "burst": ("text", 32, 0),
    "paced": ("text", 8, .005),
    "chat": ("sse", 32, 0),
    "voice": ("pcm", 8, 0),
}


def chat(sid, delta, reason=None):
    return _sse_frame({"id": str(sid), "object": "chat.completion.chunk", "created": 1,
                       "model": "fixture", "choices": [{"index": 0, "delta": delta,
                                                        "finish_reason": reason}]})


def produce(sid, session, peer, mode, count, pause):
    start = clock()
    if mode == "pcm":
        assert peer.submit(json.dumps(START).encode(), False)
    elif mode == "sse":
        assert peer.submit(chat(sid, {"role": "assistant"}), False)
    for i in range(count):
        if i and pause:
            time.sleep(pause)
        if mode == "text":
            assert session.publish(str(sid), {"text": text(sid, i)}, event_type="message.delta")
        elif mode == "sse":
            assert peer.submit(chat(sid, {"content": text(sid, i)}), False)
        else:
            assert peer.submit(pcm(sid, i), True)
    if mode == "pcm":
        assert peer.submit(json.dumps(END).encode(), False)
    elif mode == "sse":
        assert peer.submit(chat(sid, {}, "stop"), False)
        assert peer.submit(b"data: [DONE]\n\n", False)
    if hasattr(peer, "finish_batch"):
        peer.finish_batch()
    return start


async def checks():
    # Reject both frame-count and byte overflow, including the queued frame.
    for arm in ("python", "rust", "batch"):
        for limits in [(1, 100), (100, 2)]:
            peer = await make_peer(arm, "text", limits)
            assert peer.submit(b"ab", False) and not peer.submit(b"x", False)
            assert peer.stats()[2] and not peer.submit(b"later", False)
            peer.close()
            if arm == "python":
                peer.server.close()
        for mode, count, pause in CASES.values():
            peer = await make_peer(arm, mode)
            async with AsyncExitStack() as stack:
                recv = await open_client(stack, mode, peer.port)
                session = SessionEvents()
                await attach(arm, peer, session)
                await asyncio.to_thread(produce, 0, session, peer, mode, count, pause)
                await receive_wave(recv, mode, 0, count, 0)
                if mode == "text":
                    from tui_gateway import event_replay
                    records = event_replay._replay_buffers[session._key]
                    assert [seq for seq, _, _ in records] == list(range(1, count+1))
                    assert json.loads(records[-1][1])["payload"]["text"] == text(0, count-1)
            for _ in range(100):
                if peer.stats()[2]:
                    break
                await asyncio.sleep(.01)
            assert peer.stats()[2] and not peer.submit(b"after-close", False)
            peer.close()
        if arm == "batch":
            peer = await make_peer(arm, "text")
            async with AsyncExitStack() as stack:
                recv = await open_client(stack, "text", peer.port)
                assert peer.submit(b"first", False) and await recv() == "first"
                assert peer.submit(b"tail", False)
                assert await asyncio.wait_for(recv(), 1) == "tail"
            peer.close()
        peer = await make_peer(arm, "text")
        async with AsyncExitStack() as stack:
            await open_client(stack, "text", peer.port)
            peer.close()
            assert not peer.submit(b"cancelled", False)
        print("PASS", arm, "replay, ordering, SSE, PCM, overflow, disconnect, cancel", flush=True)


async def measure(client, arm, block, case, load):
    mode, count, pause = CASES[case]
    peers = [await make_peer(arm, mode) for _ in range(load)]
    sessions = [SessionEvents() for _ in peers]
    warm = 2
    waves = (32 if pause else 64) // load
    client.stdin.write((json.dumps([[p.port for p in peers], mode, count, waves+warm])+"\n").encode())
    assert await client.stdout.readline() == b"ready\n"
    for peer, session in zip(peers, sessions):
        await attach(arm, peer, session)

    def counters():
        stats = [p.stats() for p in peers]
        assert not any(row[2] for row in stats)
        return sum(r[0] for r in stats), sum(r[1] for r in stats)

    samples = []
    for wave in range(warm+waves):
        if wave == warm:
            sent0, flush0 = counters()
            wall0, cpu0 = clock(), time.process_time_ns()
        start = clock()
        workers = await asyncio.gather(*(asyncio.to_thread(produce, sid, s, p, mode, count, pause)
                                         for sid, (s, p) in enumerate(zip(sessions, peers))))
        times = json.loads(await client.stdout.readline())
        assert len(times) == load
        if wave >= warm:
            for worker, (first, last) in zip(workers, times):
                assert start <= worker <= first <= last
                samples.append([(t - start) / 1e6 for t in (first, last, worker)])
    wall, cpu = clock()-wall0, time.process_time_ns()-cpu0
    expected = count + {"text": 0, "pcm": 2, "sse": 3}[mode]
    sent, flush = counters()
    assert sent == (warm+waves)*load*expected and sent0 == warm*load*expected
    row = dict(arm=arm, block=block, case=case, load=load, samples=samples,
               rate=len(samples)*1e9/wall, cpu=cpu/1e6/len(samples),
               rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               frames=sent-sent0, flushes=flush-flush0)
    client.stdin.write(b"close\n")
    assert await client.stdout.readline() == b"closed\n"
    for peer in peers:
        peer.close()
    with open("results/transport.jsonl", "a") as out:
        print(json.dumps(row), file=out)


async def main():
    if sys.argv[1] == "checks":
        await asyncio.wait_for(checks(), 30)
        return
    # Do not let a small default pool serialize 32 paced producers in four groups.
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=32))
    arm, block = sys.argv[1], int(sys.argv[2])
    client = await asyncio.create_subprocess_exec(
        sys.executable, str(Path(__file__).with_name("client.py")),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    try:
        for case in CASES:
            for load in [1, 8, 32]:
                await asyncio.wait_for(measure(client, arm, block, case, load), 45)
            print("PASS", arm, block, case, flush=True)
    finally:
        client.stdin.close()
        await asyncio.wait_for(client.wait(), 10)
    assert client.returncode == 0


if __name__ == "__main__":
    asyncio.run(main())
