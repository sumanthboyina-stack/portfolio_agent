"""
Async bridge for the chat runners. The runners (chat_agent_run / apex_run) push (event, value) pairs to anything with .put();
`iter_events` runs one as a task on the CURRENT event loop and yields what it pushes, so a caller gets an async generator instead of a
thread + queue.Queue. Cancelling the consumer (client disconnect) cancels the task.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable


class AsyncSink:
    """put() is called from the same event loop as the consumer (the runners are coroutines), so put_nowait is enough."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue = asyncio.Queue()

    def put(self, item) -> None:
        self.queue.put_nowait(item)


_END = object()


async def iter_events(run: Callable[[AsyncSink], Awaitable[None]]) -> AsyncIterator[tuple[str, object]]:
    sink = AsyncSink()
    task = asyncio.ensure_future(run(sink))
    task.add_done_callback(lambda _t: sink.put(_END))
    try:
        while True:
            item = await sink.queue.get()
            if item is _END:
                break
            yield item
        exc = task.exception() if not task.cancelled() else None
        if exc is not None:
            yield ("error", f"{type(exc).__name__}")
            yield ("done", "")
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
