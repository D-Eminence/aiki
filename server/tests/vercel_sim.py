"""A local stand-in for Vercel's Python runtime, for tests.

It wraps the app the way Vercel's launcher (vercel_runtime/vc_init.py) does for each request, using Vercel's own code:
- sets the invocation deadline (vercel_runtime.deadline), which the app reads through aiki.runtime.time_left();
- opens a wait_until collector (vercel_runtime.wait_until) and, after the response, waits for everything handed to it,
  exactly like the real runtime does before it ends the invocation.
And it enforces Vercel's payload limits, so code that would break on Vercel breaks here too:
- request bodies over 4.5 MB get 413 FUNCTION_PAYLOAD_TOO_LARGE;
- buffered (non-streamed) responses over 4.5 MB become a 500 FUNCTION_RESPONSE_PAYLOAD_TOO_LARGE.

Threads that outlive a response would be frozen on Vercel; tests also swap the thread pools for ones that refuse work,
so any job that does not go through wait_until fails loudly.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from vercel_runtime import deadline as vdeadline
from vercel_runtime.wait_until import begin_wait_until, finish_wait_until_async

LIMIT = int(4.5 * 1024 * 1024)


class VercelSim:
    def __init__(self, app, max_seconds: float = 300):
        self.app = app
        self.max_seconds = max_seconds
        self.stats = {"requests": 0, "too_big_requests": 0, "too_big_responses": 0, "streamed_big": 0}

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        self.stats["requests"] += 1
        headers = dict((k.lower(), v) for k, v in scope.get("headers") or [])
        size = int(headers.get(b"content-length", b"0") or 0)
        if size > LIMIT:
            self.stats["too_big_requests"] += 1
            return await _error(send, 413, "FUNCTION_PAYLOAD_TOO_LARGE")

        state = {"blocked": False, "sent": 0, "streaming": False}

        async def guarded(message):
            if message["type"] == "http.response.start":
                hs = dict((k.lower(), v) for k, v in message.get("headers") or [])
                cl = hs.get(b"content-length")
                if cl is not None and int(cl) > LIMIT:
                    state["blocked"] = True
                    self.stats["too_big_responses"] += 1
                    return await _error(send, 500, "FUNCTION_RESPONSE_PAYLOAD_TOO_LARGE")
                state["streaming"] = cl is None
                return await send(message)
            if state["blocked"]:
                return
            if message["type"] == "http.response.body":
                state["sent"] += len(message.get("body", b""))
                if state["streaming"] and state["sent"] > LIMIT and not state.get("counted"):
                    state["counted"] = True
                    self.stats["streamed_big"] += 1
            return await send(message)

        when = (datetime.now(timezone.utc) + timedelta(seconds=self.max_seconds)).isoformat().replace("+00:00", "Z")
        token = vdeadline.set_deadline(when)
        collector = begin_wait_until()
        try:
            await self.app(scope, receive, guarded)
        finally:
            try:
                await finish_wait_until_async(collector)
            finally:
                vdeadline.reset_deadline(token)


async def _error(send, status: int, code: str):
    body = json.dumps({"error": {"code": code, "message": code}}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


class RefusingPool:
    """Stands in for a thread pool on 'Vercel': background work must use wait_until, never a stray thread."""

    def submit(self, *a, **k):
        raise AssertionError("background work went to a thread pool instead of Vercel's wait_until")

    def shutdown(self, *a, **k):
        pass
