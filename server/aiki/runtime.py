"""Where the server runs: a normal long-lived process (Docker, Render, your computer) or Vercel Functions.

Work that must keep going after a response is sent (a helper's reply, a routine, an email) goes through background().
In a normal process that is a thread pool, as before. On Vercel a function is frozen once its response is out, so the
work is handed to Vercel's wait_until instead, which keeps the invocation alive until the work ends, up to the
function's maximum duration. time_left() tells long jobs how much of that is left so they can finish cleanly.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from concurrent.futures import Executor
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Callable

log = logging.getLogger("aiki.runtime")
# When the current request started (time.monotonic()). Copied into background jobs along with the rest of the context.
_request_started: ContextVar[float | None] = ContextVar("aiki_request_started", default=None)


class RequestClock:
    """ASGI middleware: remembers when each request started, for time_left() when Vercel gives no deadline."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        token = _request_started.set(time.monotonic())
        try:
            await self.app(scope, receive, send)
        finally:
            _request_started.reset(token)


def on_vercel() -> bool:
    return bool(os.environ.get("VERCEL"))


def serverless() -> bool:
    from .config import get_settings
    return get_settings().is_serverless


def _wait_until_hook() -> Callable[[Any], None] | None:
    """Vercel's per-request wait_until, or None outside a Vercel request."""
    try:
        from vercel.cache.context import get_context
    except Exception:  # noqa: BLE001  (not installed: not on Vercel, or an old deploy)
        return None
    try:
        return get_context().wait_until
    except Exception:  # noqa: BLE001
        return None


def _safe(fn: Callable, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception:  # noqa: BLE001
        log.exception("background job %s failed", getattr(fn, "__name__", fn))


def background(pool: Executor, fn: Callable, *args, **kwargs) -> None:
    """Run fn(*args, **kwargs) after the current response. Errors are logged, never raised."""
    if serverless():
        hook = _wait_until_hook()
        if hook is not None:
            try:
                hook(asyncio.to_thread(_safe, fn, *args, **kwargs))
                return
            except RuntimeError:
                # The invocation is already ending (we are inside its last background job): just do it here.
                _safe(fn, *args, **kwargs)
                return
        log.warning("no wait_until available for %s; running it in a thread", getattr(fn, "__name__", fn))
    pool.submit(_safe, fn, *args, **kwargs)


def deadline() -> datetime | None:
    """When Vercel will stop this invocation, if we are inside one."""
    try:
        import vercel_runtime  # present on Vercel: it is the process that runs the app
    except Exception:  # noqa: BLE001
        return None
    get = getattr(vercel_runtime, "get_deadline", None)
    try:
        d = get() if callable(get) else None
    except Exception:  # noqa: BLE001
        return None
    return d if isinstance(d, datetime) else None


def time_left() -> float | None:
    """Seconds left before this invocation is stopped. None means no limit (a normal server process)."""
    d = deadline()
    if d is not None:
        return (d - datetime.now(timezone.utc)).total_seconds()
    if serverless():
        # No deadline from Vercel: count the configured maximum from the start of the request.
        from .config import get_settings
        t0 = _request_started.get()
        used = time.monotonic() - t0 if t0 is not None else 0.0
        return float(get_settings().function_max_seconds) - used
    return None
