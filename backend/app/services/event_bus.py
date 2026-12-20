import asyncio
import json
import logging
from typing import AsyncGenerator, Dict, Any, Optional, Tuple

logger = logging.getLogger("wipit.event_bus")


class EventBus:
    """
    In-memory publish-subscribe event bus for Server-Sent Events (SSE).

    `publish()` is called both from the asyncio event loop (request handlers) and from worker
    threads (job handlers run via `asyncio.to_thread`). `asyncio.Queue` is not thread-safe, so
    every subscriber remembers the loop it lives on and cross-thread publishes are marshalled
    onto that loop with `call_soon_threadsafe`.
    """

    def __init__(self):
        self._subscribers: Dict[int, Tuple[asyncio.Queue, asyncio.AbstractEventLoop]] = {}
        self._closed = False

    async def subscribe(self) -> AsyncGenerator[str, None]:
        """Subscribe to the event stream. Yields formatted SSE messages with heartbeat."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        key = id(queue)
        self._subscribers[key] = (queue, asyncio.get_running_loop())
        try:
            yield "event: connected\ndata: {}\n\n"
            while not self._closed:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    if data is None:  # close(): the server is shutting down, so end the stream
                        return
                    yield data
                except asyncio.TimeoutError:
                    # Heartbeat comment keeps connections alive through proxies
                    yield ": heartbeat\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            self._subscribers.pop(key, None)

    def close(self) -> None:
        """End every open stream so the server can shut down (otherwise Ctrl+C waits on SSE forever).
        Safe to call from a signal handler or any thread."""
        self._closed = True
        for queue, loop in list(self._subscribers.values()):
            if not loop.is_closed():
                loop.call_soon_threadsafe(self._put, queue, None)

    def reopen(self) -> None:
        self._closed = False

    @staticmethod
    def _put(queue: asyncio.Queue, payload: str) -> None:
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            logger.warning("Subscriber queue full, discarding event.")

    def publish(self, event_type: str, data: Dict[str, Any], event_id: Optional[int] = None):
        """Publish an event to all active SSE subscribers (safe to call from any thread)."""
        msg_id = f"id: {event_id}\n" if event_id is not None else ""
        payload = f"{msg_id}event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"

        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None

        for queue, loop in list(self._subscribers.values()):
            if loop is current_loop:
                self._put(queue, payload)
            elif not loop.is_closed():
                loop.call_soon_threadsafe(self._put, queue, payload)


# Global singleton instance
event_bus = EventBus()
