"""Per-chapter retry with the notebook's backoff.

The pool already retries quota and provider hiccups across projects; this is the
chapter-level retry from PLAN_LLM.md: two attempts after the first, 5 s and 20 s
apart, honouring the job's stop signal. A cancelled job stops waiting at once.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Optional, Tuple, Type, TypeVar

from ...exceptions import AbortedException

logger = logging.getLogger(__name__)

# Tests shorten this; production uses the plan's 5 s and 20 s.
RETRY_DELAYS: Tuple[float, ...] = (5.0, 20.0)

T = TypeVar("T")


def retry_call(
    call: Callable[[], T],
    *,
    signal=None,
    delays: Optional[Tuple[float, ...]] = None,
    label: str = "request",
    non_retryable: Tuple[Type[BaseException], ...] = (),
) -> T:
    """Call `call`, retrying transient failures with an interruptible backoff."""
    wait = RETRY_DELAYS if delays is None else tuple(delays)
    last: Optional[Exception] = None
    for attempt in range(len(wait) + 1):
        if signal is not None and signal.is_set():
            raise AbortedException(f"Stopped while retrying {label}")
        try:
            return call()
        except AbortedException:
            raise
        except Exception as error:
            if non_retryable and isinstance(error, non_retryable):
                raise
            last = error
            if attempt >= len(wait):
                raise
            delay = max(0.0, float(wait[attempt]))
            logger.warning(
                "%s failed (%s); retry %s/%s in %.1fs",
                label,
                error,
                attempt + 1,
                len(wait),
                delay,
            )
            end = time.monotonic() + delay
            while time.monotonic() < end:
                if signal is not None and signal.is_set():
                    raise AbortedException(f"Stopped while retrying {label}")
                time.sleep(min(0.2, max(0.0, end - time.monotonic())))
    assert last is not None  # pragma: no cover - the loop returns or raises above
    raise last  # pragma: no cover
