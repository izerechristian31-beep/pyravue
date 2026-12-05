"""Small asyncio helpers for Qt pages."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Coroutine

log = logging.getLogger(__name__)


def run_async(coro: Coroutine[Any, Any, Any], on_error: Callable[[Exception], None] | None = None):
    """Schedule a coroutine on the running qasync loop.

    When widgets are constructed in headless tests there is no running loop;
    the coroutine is closed cleanly so constructing the UI still succeeds.
    """

    try:
        task = asyncio.ensure_future(coro)
    except RuntimeError:
        close = getattr(coro, "close", None)
        if callable(close):
            close()
        log.warning("No asyncio event loop; UI action was not started")
        return None

    def done(finished: asyncio.Future) -> None:
        try:
            finished.result()
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001 - surfaced through the logger
            log.exception("Unhandled UI network task")
            if on_error is not None:
                on_error(exc)

    task.add_done_callback(done)
    return task


def show_toast(widget, message: str, tone: str = "blue") -> None:
    window = widget.window() if widget is not None else None
    toast = getattr(window, "show_toast", None)
    if callable(toast):
        toast(message, tone)
