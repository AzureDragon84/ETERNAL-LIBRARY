"""The shared queue of model request slots.

One counter of `llm_workers` slots serves every job in the process. A request
takes a slot, calls the provider, and gives the slot back. A handler that starts
its own thread pool cannot raise the total, so the provider never sees more
requests than the setting allows. Threads are not the unit here; requests are.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional

from ...exceptions import AbortedException

# How often a waiting request looks at its stop signal.
_POLL = 0.1


class SlotTimeout(RuntimeError):
    """A request hit its deadline while queueing for a slot."""


class RequestSlots:
    """A moving ceiling of model requests, plus the live numbers for the panel."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = 0
        self._waiting = 0
        self._peak = 0
        self._by_task: Dict[str, int] = {}

    def acquire(
        self, capacity: int, task: str, signal=None, timeout: Optional[float] = None
    ) -> None:
        """Wait for a free slot, then take it. `capacity` is re-read each call.

        `timeout` bounds the wait to what is left of the caller's request
        deadline: a request must not pass its deadline while it queues here.
        """
        limit = max(1, int(capacity))
        deadline = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        with self._lock:
            self._waiting += 1
        try:
            while True:
                with self._lock:
                    if self._active < limit:
                        self._active += 1
                        self._waiting -= 1
                        self._peak = max(self._peak, self._active)
                        self._by_task[task] = self._by_task.get(task, 0) + 1
                        return
                if signal is not None and signal.is_set():
                    raise AbortedException("Stopped while waiting for a model request slot")
                if deadline is not None and time.monotonic() >= deadline:
                    raise SlotTimeout(
                        f"No model request slot opened within {max(0.0, float(timeout or 0))}s"
                    )
                time.sleep(_POLL)
        except BaseException:
            with self._lock:
                self._waiting = max(0, self._waiting - 1)
            raise

    def release(self, task: str) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)
            left = self._by_task.get(task, 0) - 1
            if left > 0:
                self._by_task[task] = left
            else:
                self._by_task.pop(task, None)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "in_flight": self._active,
                "waiting": self._waiting,
                "peak": self._peak,
                "by_task": dict(sorted(self._by_task.items())),
            }
