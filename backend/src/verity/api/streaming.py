from collections.abc import Generator

import anyio
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send


class EventStreamResponse(StreamingResponse):
    """Server-sent events from a generator, which is closed as soon as the reader leaves.

    StreamingResponse alone only drops its reference on a disconnect. The generator would then sit
    suspended with the request to the model still open, and still being paid for.
    """

    def __init__(self, events: Generator[str]):
        super().__init__(
            events,
            media_type="text/event-stream",
            # X-Accel-Buffering and no-transform stop proxies from holding the stream back.
            headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
        )
        self._events = events

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Shielded, because this also runs while the request is being cancelled.
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(self._events.close)
