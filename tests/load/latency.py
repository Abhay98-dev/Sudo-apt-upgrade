"""Adds network delay between the portal and a local test database.

A hosted database answers each statement only after a network round trip. A local one
answers at once, so a local load test hides every chain of small statements. This proxy
delays both directions, keeps the order of the bytes, and counts the round trips.
"""

import asyncio
import contextlib
import threading


class Proxy:
    def __init__(self, port, target, rtt_ms):
        self.port, self.target, self.delay = port, target, rtt_ms / 2000
        self.trips = self.opened = self.active = self.peak = 0
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        self.ready.wait(10)
        return self

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(asyncio.start_server(self._client, "127.0.0.1", self.port))
        self.ready.set()
        self.loop.run_forever()

    async def _client(self, reader, writer):
        up_reader, up_writer = await asyncio.open_connection("127.0.0.1", self.target)
        self.opened += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        state = {"answered": True}

        def sent():
            # A request that follows an answer starts a new round trip.
            if state["answered"]:
                self.trips += 1
                state["answered"] = False

        def answered():
            state["answered"] = True

        try:
            await asyncio.gather(
                self._pipe(reader, up_writer, sent), self._pipe(up_reader, writer, answered)
            )
        finally:
            self.active -= 1

    async def _pipe(self, reader, writer, seen):
        queue = asyncio.Queue()

        async def drain():
            while (item := await queue.get()) is not None:
                due, data = item
                await asyncio.sleep(max(0, due - self.loop.time()))
                writer.write(data)
            with contextlib.suppress(OSError):
                writer.close()

        task = asyncio.create_task(drain())
        with contextlib.suppress(OSError):
            while data := await reader.read(65536):
                seen()
                queue.put_nowait((self.loop.time() + self.delay, data))
        queue.put_nowait(None)
        await task
