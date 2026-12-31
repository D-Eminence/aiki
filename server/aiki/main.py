"""The Aiki server."""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import base64
import logging
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, edge
from .config import get_settings
from .db import engine, init_engine

log = logging.getLogger("aiki")


def run_migrations():
    from alembic import command
    from alembic.config import Config
    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.attributes["configure_logger"] = False
    # Almost every start-up finds the database already up to date. One small query says so; running Alembic itself costs
    # several round trips to the database before it reaches the same answer, and every cold start on Vercel pays for it.
    try:
        from alembic.script import ScriptDirectory
        head = ScriptDirectory.from_config(cfg).get_current_head()
        with engine().connect() as c:
            if [r[0] for r in c.exec_driver_sql("select version_num from alembic_version")] == [head]:
                return
    except Exception:  # noqa: BLE001  (no table yet, or anything unexpected: let Alembic do the work)
        pass
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    t0 = time.perf_counter()
    s = get_settings()
    init_engine()
    if s.auto_migrate:
        await asyncio.get_running_loop().run_in_executor(None, run_migrations)
    from .services import bus
    bus.set_loop(asyncio.get_running_loop())
    bus.start_listener()
    from .services import scheduler
    if not s.is_serverless:  # on Vercel the scheduled tick does this (housekeeping), so a cold start does not wait for a scan of every message
        scheduler.recover_stuck()
    # On Vercel a background thread would be frozen between requests: routines run from /api/internal/tick instead.
    if s.run_scheduler and s.env != "test" and not s.is_serverless:
        scheduler.start()
    from . import metrics
    metrics.COLD_START_MS = (time.perf_counter() - t0) * 1000
    yield
    scheduler.stop()


class GzipJson:
    """ASGI middleware: compresses the JSON the app talks in (a busy workspace's first download is hundreds of KB of repeating text, about a
    tenth of that once squeezed, which is seconds on a phone connection). Only JSON from /api/, only for callers that ask for gzip, only
    whole 200 answers: file downloads, partial content, live event streams and anything already encoded are left exactly as they are."""
    MIN = 1024
    LEVEL = 5

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") == "HEAD" or not scope.get("path", "").startswith("/api/"):
            return await self.app(scope, receive, send)
        if not any(k == b"accept-encoding" and b"gzip" in v.lower() for k, v in scope.get("headers") or []):
            return await self.app(scope, receive, send)
        held: dict | None = None
        parts: list[bytes] = []
        passthrough = False

        async def wrapped(message):
            nonlocal held, passthrough
            if passthrough:
                return await send(message)
            if message["type"] == "http.response.start":
                h = {k.lower(): v for k, v in message.get("headers") or []}
                if message.get("status") == 200 and h.get(b"content-type", b"").startswith(b"application/json") and b"content-encoding" not in h and b"content-range" not in h:
                    held = message
                    return
                passthrough = True
                return await send(message)
            if message["type"] == "http.response.body" and held is not None:
                parts.append(message.get("body", b""))
                if message.get("more_body", False):
                    return
                body = b"".join(parts)
                headers = [(k, v) for k, v in held.get("headers") or [] if k.lower() not in (b"content-length",)]
                if len(body) >= self.MIN:
                    body = gzip.compress(body, self.LEVEL)
                    vary = b", ".join([v for k, v in headers if k.lower() == b"vary"] + [b"Accept-Encoding"])
                    headers = [(k, v) for k, v in headers if k.lower() != b"vary"] + [(b"content-encoding", b"gzip"), (b"vary", vary)]
                headers.append((b"content-length", str(len(body)).encode()))
                passthrough = True
                await send(dict(held, headers=headers))
                return await send({"type": "http.response.body", "body": body, "more_body": False})
            return await send(message)

        await self.app(scope, receive, wrapped)


class StreamLargeResponses:
    """ASGI middleware for Vercel, which refuses buffered responses over 4.5 MB but accepts streamed ones. Responses
    bigger than LIMIT (a large first sync, a big file) are sent as a stream: no Content-Length, body in pieces."""
    LIMIT = 4 * 1024 * 1024
    PIECE = 1024 * 1024

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        chunked = False

        async def wrapped(message):
            nonlocal chunked
            if message["type"] == "http.response.start":
                headers = message.get("headers") or []
                size = next((int(v) for k, v in headers if k.lower() == b"content-length" and v.isdigit()), 0)
                if size > self.LIMIT:
                    chunked = True
                    message = dict(message, headers=[(k, v) for k, v in headers if k.lower() != b"content-length"])
                return await send(message)
            if message["type"] == "http.response.body" and chunked:
                body = message.get("body", b"")
                more = message.get("more_body", False)
                for i in range(0, max(len(body), 1), self.PIECE):
                    piece = body[i:i + self.PIECE]
                    last = i + self.PIECE >= len(body)
                    await send({"type": "http.response.body", "body": piece, "more_body": more or not last})
                return
            return await send(message)

        await self.app(scope, receive, wrapped)


_stamp: dict = {}


def _web_version(s) -> float | None:
    """Version stamp of the web app: web/dist/aiki.html when it exists, otherwise web/src, which is then built in
    memory (Vercel deploys from git, where web/dist is not committed). None when neither is there.
    On Vercel the files cannot change while the instance lives, so the answer is worked out once, not on every request."""
    if s.is_serverless and "v" in _stamp:
        return _stamp["v"]
    v = _web_version_now(s)
    if s.is_serverless:
        _stamp["v"] = v
    return v


def _web_version_now(s) -> float | None:
    p = s.web_path
    if p.exists():
        return p.stat().st_mtime
    web = Path(__file__).resolve().parent.parent.parent / "web"
    src = web / "src"
    if not (web / "build.py").exists() or not src.is_dir():
        return None
    return max(f.stat().st_mtime for f in src.rglob("*") if f.is_file())


def _build_from_src() -> str:
    import importlib.util
    web = Path(__file__).resolve().parent.parent.parent / "web"
    spec = importlib.util.spec_from_file_location("aiki_web_build", web / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod.build(web / "src")


def _csp(html: str) -> str:
    hashes = []
    for m in re.finditer(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S):
        hashes.append("'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode()).digest()).decode() + "'")
    return ("default-src 'self'; script-src " + " ".join(hashes or ["'self'"]) + "; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; media-src 'self' blob:; frame-src 'self' blob:; object-src 'none'; "
            "worker-src 'self'; manifest-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'self'")


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Aiki", version=__version__, lifespan=lifespan, docs_url="/api/docs" if s.env != "prod" else None,
                  redoc_url=None, openapi_url="/api/openapi.json" if s.env != "prod" else None)

    @app.exception_handler(StarletteHTTPException)
    async def http_exc(request: Request, exc: StarletteHTTPException):
        d = exc.detail
        body = d if isinstance(d, dict) and "code" in d else {"code": "error", "message": str(d)}
        return JSONResponse({"error": body}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def val_exc(request: Request, exc: RequestValidationError):
        return JSONResponse({"error": {"code": "invalid", "message": "Some of that was not valid. Check what you entered."}}, status_code=422)

    from . import metrics, runtime
    from .services import usage

    def count_for_admin(request: Request, route: str, ms: float, status: int):
        """The numbers on the /admin page. Gathered in memory; written after the answer has gone out."""
        path = request.url.path
        if not path.startswith("/api/") or path.startswith(("/api/admin", "/api/internal")) or route in ("(no route)", "/api/{rest:path}") or route.endswith("/events"):
            return
        key = request.method + " " + route
        usage.answered(key, ms, status)
        uid = getattr(request.state, "user_id", None)
        if uid and status < 400 and key in usage.ACTIONS:
            usage.seen(uid, usage.ACTIONS[key])
        if s.env != "test" and usage.due():
            runtime.background(usage.POOL, usage.flush)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        t0 = time.perf_counter()
        stats = metrics.begin()
        resp: Response = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        route = getattr(request.scope.get("route"), "path", None) or ("/" if request.url.path == "/" else "(no route)")
        metrics.record(request.method + " " + route, ms, resp.status_code, stats)
        count_for_admin(request, route, ms, resp.status_code)
        resp.headers["Server-Timing"] = metrics.header(ms, stats)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(self), geolocation=(), payment=()")
        if s.cookie_secure:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/") and "cache-control" not in resp.headers:
            resp.headers["Cache-Control"] = "no-store"
        return resp

    from .landing import landing_response, wants_app
    from .routers import admin, apps, auth, billing, calls, chat, files, google_signin, internal, legal, meet, members, meta, push, sync, team, talk, workspaces, account, applications
    from . import fontsplit, pwa
    for r in (auth.router, workspaces.router, sync.router, files.router, chat.router, apps.router, billing.router, meta.router, account.router,
              internal.router, google_signin.router, legal.router, pwa.router, team.router, members.router, talk.router, calls.router, meet.router, push.router, admin.router, applications.router, applications.phone):
        app.include_router(r)

    @app.get("/healthz")
    def healthz():
        with engine().connect() as c:
            c.exec_driver_sql("select 1")
        return {"ok": True, "version": __version__}

    _page: dict = {}

    def _load_page() -> bool:
        """Have the app page ready (built, fonts taken out, compressed). False when the web app was never built."""
        m = _web_version(s)
        if m is None:
            return False
        if _page.get("m") != m:
            html = fontsplit.split(s.web_path.read_text(encoding="utf-8") if s.web_path.exists() else _build_from_src())
            body = html.encode("utf-8")
            _page.update(m=m, html=html, csp=_csp(html), etag='"' + hashlib.sha1(body).hexdigest()[:20] + '"', body=body, gz=gzip.compress(body, 6))
        return True

    @app.get("/fonts/{name}")
    def font_file(name: str):
        """One of the app's fonts, as it was taken out of the page. The name is a fingerprint of the content, so it never changes: kept forever."""
        if not fontsplit.NAME.match(name):
            raise HTTPException(404, detail={"code": "not_found", "message": "Not found."})
        if name not in fontsplit.FILES:
            _load_page()   # another copy of the server may have been the one to serve the page
        raw = fontsplit.FILES.get(name)
        if raw is None:
            raise HTTPException(404, detail={"code": "not_found", "message": "Not found."})
        return Response(raw, media_type="font/woff2", headers=edge.headers(edge.YEAR, "public, max-age=31536000, immutable"))

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        if not wants_app(request):
            return landing_response()
        if not _load_page():
            return HTMLResponse("<h1>Aiki server is running</h1><p>The web app has not been built. Run <code>python build.py</code> in the web folder.</p>", status_code=200)
        h = {"Content-Security-Policy": _page["csp"], "Cache-Control": "no-cache", "ETag": _page["etag"], "Vary": "Accept-Encoding", "X-Aiki-Page": "app"}
        # "no-cache" means: ask first. With the ETag the answer to "is my copy still the newest?" is a few bytes, not the whole 800 KB app.
        # An address with a query (/?app=1, the installed app) shows the app to everybody, so it can be answered from nearby. Plain "/"
        # depends on the visitor's cookies (app or welcome page) and always goes to the server.
        if request.url.query:
            h.update(edge.headers())
        if _page["etag"] in [t.strip().removeprefix("W/") for t in request.headers.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=h)
        if "gzip" in request.headers.get("accept-encoding", ""):
            return Response(_page["gz"], media_type="text/html; charset=utf-8", headers={**h, "Content-Encoding": "gzip"})
        return Response(_page["body"], media_type="text/html; charset=utf-8", headers=h)

    @app.get("/home", response_class=HTMLResponse)
    def home():
        """The welcome page, for anyone: "Back to home page" links point here. ("/" opens the app for people who have signed in before.)"""
        if not s.landing_page:
            return RedirectResponse("/", status_code=307)
        return landing_response()

    @app.get("/api/{rest:path}")
    def api_404(rest: str):
        raise HTTPException(404, detail={"code": "not_found", "message": "Not found."})

    from .runtime import RequestClock
    app.add_middleware(GzipJson)   # inside StreamLargeResponses: that one measures what is actually sent
    if s.is_serverless:
        app.add_middleware(StreamLargeResponses)
    app.add_middleware(RequestClock)
    return app


app = create_app()
