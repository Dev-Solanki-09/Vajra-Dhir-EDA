"""
Thread-safe in-process reactive event bus for Vajra-Dhir EDA daemon.

Decouples mutation producers (HW-IR transactions, KiCad sync, DRC runs,
cross-probe updates) from SSE/WebSocket consumers with bounded per-subscriber
queues and non-blocking backpressure.
"""

from __future__ import annotations
import logging

import queue
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Set


class Subscription:
    """Bounded topic-filtered subscription handle for ReactiveBus."""

    def __init__(
        self,
        bus: "ReactiveBus",
        *,
        topic_prefix: Optional[str] = None,
        max_queue: int = 256,
    ) -> None:
        self._bus = bus
        self.topic_prefix = topic_prefix.strip() if topic_prefix else None
        self._queue: queue.Queue[Dict[str, Any]] = queue.Queue(maxsize=max(1, max_queue))
        self.dropped_count = 0
        self._closed = False

    def matches(self, event_type: str) -> bool:
        if self.topic_prefix is None:
            return True
        return event_type == self.topic_prefix or event_type.startswith(self.topic_prefix)

    def push(self, event: Dict[str, Any]) -> None:
        if self._closed:
            return
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 47)
            self.dropped_count += 1
            try:
                self._queue.put_nowait(event)
            except queue.Full:
                self.dropped_count += 1

    def get(self, timeout: Optional[float] = None) -> Optional[Dict[str, Any]]:
        if self._closed and self._queue.empty():
            return None
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._bus._unsubscribe(self)

    def __enter__(self) -> "Subscription":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


class ReactiveBus:
    """Thread-safe pub/sub bus with monotonic sequence numbers and bounded queues."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: Set[Subscription] = set()
        self._seq: int = 0
        self._published_count: int = 0
        self._dropped_count: int = 0

    def subscribe(
        self,
        *,
        topic_prefix: Optional[str] = None,
        max_queue: int = 256,
    ) -> Subscription:
        sub = Subscription(self, topic_prefix=topic_prefix, max_queue=max_queue)
        with self._lock:
            self._subscribers.add(sub)
        return sub

    def _unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            self._subscribers.discard(sub)
            self._dropped_count += sub.dropped_count
            sub.dropped_count = 0

    def publish(
        self,
        event_type: str,
        payload: Dict[str, Any],
        *,
        rev_id: Optional[int] = None,
        origin: str = "daemon",
    ) -> int:
        if not event_type or not isinstance(event_type, str):
            raise ValueError("event_type must be a non-empty string")
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._published_count += 1
            subscribers = tuple(self._subscribers)

        envelope: Dict[str, Any] = {
            "seq": seq,
            "type": event_type,
            "ts": datetime.now(timezone.utc).isoformat(),
            "origin": origin,
            "payload": dict(payload),
        }
        if rev_id is not None:
            envelope["rev_id"] = int(rev_id)

        for sub in subscribers:
            if sub.matches(event_type):
                sub.push(envelope)
        return seq

    def stats(self) -> Dict[str, int]:
        with self._lock:
            active_drops = sum(s.dropped_count for s in self._subscribers)
            return {
                "seq": self._seq,
                "subscribers": len(self._subscribers),
                "published_count": self._published_count,
                "dropped_count": self._dropped_count + active_drops,
            }

    def reset(self) -> None:
        with self._lock:
            for sub in list(self._subscribers):
                sub._closed = True
            self._subscribers.clear()
            self._seq = 0
            self._published_count = 0
            self._dropped_count = 0


_DEFAULT_BUS = ReactiveBus()


def get_reactive_bus() -> ReactiveBus:
    """Return the process-wide ReactiveBus singleton."""
    return _DEFAULT_BUS
