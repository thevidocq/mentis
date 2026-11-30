"""Retries for the background work when a service answers "not now" (restarting, overloaded):
the embedding service or Qdrant. Only the worker retries; a chat question fails fast instead."""

import logging
import time
from collections.abc import Callable

_log = logging.getLogger("mentis.retry")

# Waits between attempts (seconds): 4 attempts in about a minute. Tests set it to zeros.
DELAYS: tuple[float, ...] = (5, 15, 45)


def run(fn: Callable, transient: Callable[[Exception], bool], what: str):
    """Call fn(); on an exception for which transient(e) is true, wait and try again (DELAYS)."""
    for attempt, delay in enumerate((*DELAYS, None), start=1):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - re-raised below unless transient and attempts are left
            if delay is None or not transient(e):
                raise
            _log.warning("%s: attempt %d failed (%s), retrying in %ss", what, attempt, e.__class__.__name__, delay)
            time.sleep(delay)
