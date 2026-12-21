"""Outbound benchmark only. No live route registration or profile access."""
import asyncio
import threading
from collections import deque
from contextlib import suppress

from websockets.asyncio.server import serve
from websockets.frames import Frame, OP_BINARY, OP_TEXT

from gateway.platforms.api_server import ThreadSafeAsyncQueue
from tui_gateway.transport import FanoutTransport
from tui_gateway.ws import WSTransport, _sanitize_ws_text

GET = b"GET /events HTTP/1.1\r\nHost: localhost\r\n\r\n"
OK = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
LIMITS = FanoutTransport._MAX_PENDING_FRAMES, FanoutTransport._MAX_PENDING_BYTES


class SessionSink:
    """Single fixed peer per session. Keep publication, sequence and replay in Hermes."""

    def __init__(self, peer):
        self.peer = peer

    def write(self, obj, *, encoded, overflow):
        assert encoded is not None, "standard session events only"
        return self.peer.submit(_sanitize_ws_text(encoded).encode(), False)


class PythonPeer:
    """One bounded mailbox per socket. Schedule a wake only on the idle edge."""

    def __init__(self, mode, frames, size, baseline=False):
        self.mode = mode
        self.frames, self.limit = frames, size
        self.loop = asyncio.get_running_loop()
        self.pending = deque()
        self.lock = threading.Lock()
        self.signal = asyncio.Event()
        self.ready = asyncio.Event()
        self.active = self.closed = False
        self.size = self.sent = self.flushes = 0
        self.baseline = baseline
        self.task = self.ws = self.writer = None
        if baseline:
            self.queue = ThreadSafeAsyncQueue()

    async def listen(self):
        if self.mode == "sse":
            self.server = await asyncio.start_server(self.http, "127.0.0.1", 0)
        else:
            self.server = await serve(self.websocket, "127.0.0.1", 0, compression=None, ping_interval=None)
        self.port = self.server.sockets[0].getsockname()[1]

    async def http(self, reader, writer):
        self.writer = writer
        try:
            assert await reader.readexactly(len(GET)) == GET
            writer.write(OK)
            await writer.drain()
            await self.connected(reader.read(1))
        finally:
            writer.close()

    async def websocket(self, socket):
        self.ws = socket
        await self.connected(socket.wait_closed())

    async def connected(self, disconnected):
        self.server.close(close_connections=False) if self.ws else self.server.close()
        self.task = asyncio.create_task(self.drain())
        self.ready.set()
        try:
            await disconnected
        finally:
            self.close()
            with suppress(asyncio.CancelledError, ConnectionError):
                await self.task

    async def send_text(self, text):
        # Main's WSTransport calls this itself, one send per frame.
        await self.ws.send(text)
        self.sent += 1
        self.flushes += 1

    def submit(self, data, binary):
        if self.baseline:
            self.queue.put_threadsafe((binary, data))
            return True
        with self.lock:
            if self.closed:
                return False
            if len(self.pending) >= self.frames or self.size + len(data) > self.limit:
                self.closed = True
                self.loop.call_soon_threadsafe(self.close)
                return False
            self.pending.append((binary, data))
            self.size += len(data)
            if not self.active:
                self.active = True
                self.loop.call_soon_threadsafe(self.signal.set)
            return True

    async def batch(self):
        if self.baseline:
            return [await self.queue.get()]
        while True:
            with self.lock:
                if self.pending:
                    batch = [self.pending.popleft() for _ in range(min(32, len(self.pending)))]
                    self.size -= sum(len(data) for _, data in batch)
                    return batch
                self.active = False
                self.signal.clear()
            await self.signal.wait()

    async def drain(self):
        try:
            while not self.closed:
                batch = await self.batch()
                async with asyncio.timeout(30):
                    if self.writer:
                        self.writer.write(b"".join(data for _, data in batch))
                        await self.writer.drain()
                    elif self.baseline:
                        binary, data = batch[0]
                        await self.ws.send(data, text=not binary)
                    else:
                        # Compression is disabled. Preserve each message boundary in one write.
                        async with self.ws.send_context():
                            self.ws.transport.write(b"".join(
                                Frame(OP_BINARY if binary else OP_TEXT, data).serialize(mask=False)
                                for binary, data in batch
                            ))
                self.sent += len(batch)
                self.flushes += 1
        finally:
            self.close()

    def stats(self):
        return self.sent, self.flushes, self.closed

    def close(self):
        with self.lock:
            self.closed = True
            self.pending.clear()
            self.size = 0
        if self.task and self.task is not asyncio.current_task():
            self.task.cancel()
        if self.writer:
            self.writer.close()
        if self.ws:
            self.ws.transport.close()


async def make_peer(arm, mode, limits=LIMITS):
    if arm in ("rust", "batch"):
        from hermes_wire import Peer
        return Peer(mode, *limits, arm == "batch")
    peer = PythonPeer(mode, *limits, baseline=arm == "base")
    await peer.listen()
    return peer


async def attach(arm, peer, session):
    if arm in ("base", "python"):
        await peer.ready.wait()
    if arm == "base":
        assert session.fanout.attach(WSTransport(peer, asyncio.get_running_loop()))
    else:
        session.fanout = SessionSink(peer)
