"""A browser that runs on Cloudflare (Browser Run), so a form can be filled while the person's own computer is off.

The person brings their own Cloudflare account: its id and an API token with "Browser Rendering - Edit". This module only
talks to that service: it opens a session, drives one tab over the Chrome DevTools Protocol and hands out the live-view
link, where the person watches, signs in, solves any CAPTCHA and presses Submit themselves.
"""
from __future__ import annotations

import json
import logging
import time

import httpx

log = logging.getLogger("aiki.cloudbrowser")
API = "https://api.cloudflare.com/client/v4/accounts/{account}/browser-rendering/devtools/browser"
KEEP_ALIVE_MS = 600_000        # the longest the service keeps an idle browser
LIVE_MS = 3_600_000            # how long a live-view link opens


class BrowserError(Exception):
    def __init__(self, friendly: str, detail: str = ""):
        super().__init__(friendly)
        self.friendly, self.detail = friendly, detail


def http_client() -> httpx.Client:
    """Replaced in tests."""
    return httpx.Client(timeout=30)


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _refused(r: httpx.Response) -> BrowserError:
    if r.status_code in (401, 403):
        return BrowserError("Cloudflare refused that token. Make one with the “Browser Rendering - Edit” permission, for this account.", r.text[:300])
    if r.status_code == 404:
        return BrowserError("Cloudflare does not know that account id.", r.text[:300])
    if r.status_code == 429:
        return BrowserError("Today's browser time on Cloudflare is used up, or too many browsers are open. Try again later.", r.text[:300])
    return BrowserError("Cloudflare could not start a browser just now. Try again in a minute.", f"{r.status_code} {r.text[:300]}")


def open_session(account: str, token: str) -> str:
    try:
        with http_client() as c:
            r = c.post(API.format(account=account), params={"keep_alive": KEEP_ALIVE_MS}, headers=_headers(token))
    except httpx.HTTPError as e:
        raise BrowserError("Cloudflare could not be reached. Try again.", str(e)[:200]) from e
    if r.status_code >= 300:
        raise _refused(r)
    sid = str((r.json() or {}).get("sessionId") or "")
    if not sid:
        raise BrowserError("Cloudflare did not give a browser back. Try again.", r.text[:300])
    return sid


def close_session(account: str, token: str, sid: str) -> None:
    try:
        with http_client() as c:
            c.delete(f"{API.format(account=account)}/{sid}", headers=_headers(token))
    except httpx.HTTPError:
        log.warning("could not close a cloud browser; it ends by itself")


def socket_url(account: str, sid: str) -> str:
    return API.format(account=account).replace("https://", "wss://") + f"/{sid}"


def connect_socket(url: str, headers: dict):
    """Replaced in tests."""
    from websockets.sync.client import connect
    return connect(url, additional_headers=headers, max_size=30 * 1024 * 1024, open_timeout=20, close_timeout=3)


class Tab:
    """One page of a cloud browser. Closing this only stops talking to it: the browser itself stays open for the person."""

    def __init__(self, url: str, headers: dict | None = None):
        self.n, self.session = 0, ""
        try:
            self.ws = connect_socket(url, headers or {})
        except Exception as e:  # noqa: BLE001 - every way of failing to connect means the same to the person
            raise BrowserError("That browser has closed. Start it again.", str(e)[:200]) from e
        try:
            pages = [t for t in self.cmd("Target.getTargets", page=False).get("targetInfos", []) if t.get("type") == "page"]
            self.target = pages[0]["targetId"] if pages else self.cmd("Target.createTarget", {"url": "about:blank"}, page=False)["targetId"]
            self.session = self.cmd("Target.attachToTarget", {"targetId": self.target, "flatten": True}, page=False)["sessionId"]
        except Exception:
            self.close()
            raise

    def cmd(self, method: str, params: dict | None = None, *, page: bool = True, timeout: float = 30) -> dict:
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params or {}}
        if page and self.session:
            msg["sessionId"] = self.session
        end = time.monotonic() + timeout
        try:
            self.ws.send(json.dumps(msg))
            while True:
                got = json.loads(self.ws.recv(timeout=max(0.1, end - time.monotonic())))
                if got.get("id") != self.n:
                    continue   # an event, or a late answer to something older
                if "error" in got:
                    raise BrowserError("The cloud browser could not do that.", str(got["error"])[:300])
                return got.get("result") or {}
        except BrowserError:
            raise
        except Exception as e:  # noqa: BLE001
            raise BrowserError("The cloud browser stopped answering.", f"{method}: {e}"[:300]) from e

    def run(self, js: str):
        """Runs a piece of script in the page and gives back what it returns."""
        r = self.cmd("Runtime.evaluate", {"expression": js, "returnByValue": True, "awaitPromise": True})
        if r.get("exceptionDetails"):
            raise BrowserError("The page did not let Aiki read it.", str(r["exceptionDetails"].get("text", ""))[:200])
        return (r.get("result") or {}).get("value")

    def go(self, url: str) -> None:
        r = self.cmd("Page.navigate", {"url": url}, timeout=45)
        if r.get("errorText"):
            raise BrowserError("That page would not open in the cloud browser.", r["errorText"])
        self.settle()

    def settle(self, most: float = 12.0) -> None:
        """Waits until the page has stopped loading and drawing."""
        end, last, same = time.monotonic() + most, -1, 0
        time.sleep(0.6)
        while time.monotonic() < end:
            try:
                size = self.run("document.readyState==='loading'?-1:document.querySelectorAll('*').length")
            except BrowserError:
                size = -1   # between two pages
            same = same + 1 if size == last and size is not None and size >= 0 else 0
            if same >= 2:
                return
            last = size
            time.sleep(0.5)

    def live_url(self) -> str:
        """A link the person can open to watch this tab and use it."""
        try:
            return str(self.cmd("Cloudflare.getLiveView", {"mode": "tab", "expiresInMs": LIVE_MS}).get("devtoolsFrontendUrl") or "")
        except BrowserError:
            return ""

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:  # noqa: BLE001
            pass
