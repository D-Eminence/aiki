"""Install and offline support: the web manifest, the app icons and the service worker.

The manifest and icons are what let a phone or laptop "install" Aiki as an app. The service worker keeps a copy of the app
on the device so it still opens with no connection. It never keeps API answers: the data itself is kept by the app (see
`offlineCopy` in web/src/js/02-sync.js). PWA=false removes all of it and tells devices that already have it to clear it out.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, Response

from . import edge
from .config import get_settings

router = APIRouter(tags=["pwa"])

WEB = Path(__file__).resolve().parent.parent.parent / "web"
ICONS = WEB / "src" / "icons"
ICON_FILES = {"icon-192.png", "icon-512.png", "maskable-512.png", "apple-touch-icon.png"}
START = "/?app=1"

MANIFEST = {
    "id": START,
    "name": "Aiki",
    "short_name": "Aiki",
    "description": "Say it once. Get it done. AI helpers that do the work and ask before anything leaves the app.",
    "start_url": START,
    "scope": "/",
    "display": "standalone",
    "display_override": ["standalone", "minimal-ui"],
    "orientation": "any",
    "background_color": "#FAF8F4",
    "theme_color": "#3340A3",
    "lang": "en",
    "dir": "ltr",
    "categories": ["productivity", "business"],
    "prefer_related_applications": False,
    "icons": [
        {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
    # "Share to Aiki" on Android: a shared link or message lands on the Applications page
    "share_target": {"action": "/share", "method": "POST", "enctype": "multipart/form-data", "params": {
        "title": "title", "text": "text", "url": "url",
        "files": [{"name": "media", "accept": ["image/png", "image/jpeg", "image/webp", ".png", ".jpg", ".jpeg", ".webp"]}]}},
    "shortcuts": [
        {"name": "Today", "url": "/?app=1#/today", "icons": [{"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"}]},
        {"name": "Chat with a helper", "short_name": "Chat", "url": "/?app=1#/chat", "icons": [{"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"}]},
        {"name": "To-dos", "url": "/?app=1#/todos", "icons": [{"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"}]},
    ],
}

# What the worker keeps for the "no connection" case: the app itself and the plain pages. Never anything under /api/.
SW = r"""/* Aiki service worker. Version: __VERSION__ */
const V = '__VERSION__';
const SHELL = 'aiki-shell-' + V;
const APP = '/__app', LANDING = '/__landing';           // cache keys, not real addresses
const PAGES = new Set(['/about', '/privacy', '/terms']);
const WARM = ['/?app=1', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png', '/icons/apple-touch-icon.png', '/about', '/privacy', '/terms'];
const SLOW_MS = 2500;  // a slow network (or a server waking up) should not leave a blank tab: after this long the saved copy opens, and the new one is kept for next time

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(SHELL);
    // each one on its own: a miss must not stop the worker from installing
    await Promise.all(WARM.map(async u => {
      try {
        const res = await fetch(new Request(u, {cache: 'reload'}));
        if (!res.ok) return;
        const key = u === '/?app=1' ? APP : u;
        if (u === '/?app=1') {
          // the app's fonts are separate files (named after their content): keep them too, so the app looks right with no connection
          try {
            const names = new Set((await res.clone().text()).match(/\/fonts\/[0-9a-f]{20}\.woff2/g) || []);
            await Promise.all([...names].map(async f => { try { const r = await fetch(f); if (r.ok) await c.put(f, r); } catch (_) {} }));
          } catch (_) {}
        }
        await c.put(key, res);
      } catch (_) {}
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('aiki-') && k !== SHELL) await caches.delete(k);
    await self.clients.claim();
  })());
});

function keyOf(url, res) {
  if (url.pathname === '/') {
    const kind = res.headers.get('x-aiki-page');
    return kind === 'app' ? APP : kind === 'landing' ? LANDING : null;
  }
  return PAGES.has(url.pathname) ? url.pathname : null;
}

async function remember(url, res) {
  const key = keyOf(url, res);
  if (!key || !res.ok) return;
  const c = await caches.open(SHELL);
  await c.put(key, res);
}

async function stored(url) {
  const c = await caches.open(SHELL);
  const o = {ignoreVary: true};
  if (url.pathname === '/') return (await c.match(APP, o)) || (await c.match(LANDING, o));
  return c.match(url.pathname, o);
}

function offlinePage() {
  const html = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Aiki is offline</title>' +
    '<style>body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;box-sizing:border-box;font:16px/1.5 system-ui,sans-serif;background:#FAF8F4;color:#1d1b2e;text-align:center}' +
    'main{max-width:360px}h1{font-size:24px;margin:0 0 8px}p{margin:0 0 20px;color:#555}button{font:inherit;padding:12px 20px;border-radius:12px;border:0;background:#3340A3;color:#fff;min-height:44px}</style></head>' +
    '<body><main><h1>You are offline</h1><p>Aiki is not saved on this device yet. Connect to the internet once and open Aiki, and it will open without a connection from then on.</p>' +
    '<button onclick="location.reload()">Try again</button></main></body></html>';
  return new Response(html, {status: 503, headers: {'content-type': 'text/html; charset=utf-8'}});
}

async function page(e, req, url) {
  const live = fetch(req).then(res => { try { e.waitUntil(remember(url, res.clone()).catch(() => {})); } catch (_) {} return res; });
  // The installed app (and any visit made with ?app=1) opens from the saved copy straight away, however slow the network or the server is, while the
  // newest copy is fetched and kept for the next start. The page itself notices when it is behind and offers "A newer version of Aiki is ready".
  if (url.pathname === '/' && url.searchParams.has('app')) {
    const c = await caches.open(SHELL);
    const mine = await c.match(APP, {ignoreVary: true});
    if (mine) { e.waitUntil(live.catch(() => {})); return mine; }
  }
  // everything else: the network first, so people always get the newest page; the saved copy answers when the network fails or is slow
  const slow = new Promise(r => setTimeout(() => r(null), SLOW_MS));
  const first = await Promise.race([live.catch(() => undefined), slow]);
  if (first) return first;
  const hit = await stored(url);
  if (hit) { e.waitUntil(live.catch(() => {})); return hit; }
  return first === null ? live.catch(() => offlinePage()) : offlinePage();
}

async function fixed(req) {
  const c = await caches.open(SHELL);
  const hit = await c.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok) await c.put(req, res.clone());
  return res;
}

// Web push: a notification arrives even when Aiki is closed or the device is locked. A call keeps ringing for about half a minute
// (the notification is shown again, with sound and vibration, until someone answers or dismisses it); a message buzzes once.
// A browser cannot play its own ringtone or take over the lock screen like a phone call: the sound is the device's notification sound.
const BUZZ = {call: [700, 250, 700, 250, 700, 250, 700], message: [120, 80, 120], work: [200, 100, 200]};
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function seen() {
  const wins = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
  return wins.some(w => w.visibilityState === 'visible' && w.focused);
}
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = {title: 'Aiki', body: e.data ? e.data.text() : ''}; }
  e.waitUntil((async () => {
    // someone looking at Aiki right now already sees it inside the app (a test notification is always shown)
    if (!d.force && await seen()) return;
    const call = d.kind === 'call', title = d.title || 'Aiki';
    const opts = {
      body: d.body || '', tag: d.tag || undefined, renotify: !!d.tag, icon: '/icons/icon-192.png', badge: '/icons/icon-192.png',
      data: {url: d.url || '/?app=1', kind: d.kind || ''}, silent: false, timestamp: Date.now(),
      vibrate: BUZZ[d.kind] || [150, 80, 150],
      // a call stays on the screen until it is answered; so does an urgent reminder, but not every message
      requireInteraction: call || (d.urgency === 'high' && !d.kind),
    };
    if (call) opts.actions = [{action: 'join', title: 'Join'}, {action: 'dismiss', title: 'Not now'}];
    await self.registration.showNotification(title, opts);
    if (!call || !d.tag) return;
    for (let i = 0; i < 5; i++) {
      await sleep(6000);
      const open = await self.registration.getNotifications({tag: d.tag});
      if (!open.length) return;                                        // answered, dismissed or replaced
      if (await seen()) { open.forEach(n => n.close()); return; }      // they opened Aiki: it rings inside the app
      await self.registration.showNotification(title, opts);           // same tag: replaces the old one and alerts again
    }
  })());
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  if (e.action === 'dismiss') return;
  const target = new URL((e.notification.data && e.notification.data.url) || '/?app=1', location.origin);
  if (target.origin !== location.origin) return;
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    const mine = wins.find(w => new URL(w.url).origin === location.origin);
    if (mine) {
      try { await mine.focus(); } catch (_) {}
      try { await mine.navigate(target.href); } catch (_) {}
      return;
    }
    await self.clients.openWindow(target.href);
  })());
});

// "Share to Aiki": what the phone hands over is set aside on this phone, and the app sends it once it is open and signed in.
async function takeShared(req) {
  // the phone's share list sends no referring page; another website posting a form here does, and is ignored
  if (req.referrer && !req.referrer.startsWith(location.origin + '/')) return Response.redirect('/?app=1#/applications', 303);
  try {
    const f = await req.formData(), box = await caches.open('shared-inbox'), at = Date.now();
    let n = 0;
    for (const file of f.getAll('media')) {
      if (file && file.size) await box.put('/__shared/' + at + '-' + (n++), new Response(file, {headers: {'content-type': file.type || 'image/png'}}));
    }
    const words = ['url', 'text', 'title'].map(k => String(f.get(k) || '').trim()).filter(Boolean).join('\n').slice(0, 4000);
    if (!n && words) await box.put('/__shared/' + at + '-t', new Response(words, {headers: {'content-type': 'text/plain'}}));
  } catch (_) {}
  return Response.redirect('/?app=1#/applications?shared=1', 303);
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method === 'POST' && new URL(req.url).pathname === '/share') return e.respondWith(takeShared(req));
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin || url.pathname.startsWith('/api/') || url.pathname === '/drive-picker' || url.pathname === '/admin') return;  // the Drive picker page is always live (it needs a fresh token), and so is the admin page
  if (req.mode === 'navigate') return e.respondWith(page(e, req, url));
  if (url.pathname === '/manifest.webmanifest' || url.pathname.startsWith('/icons/') || url.pathname.startsWith('/fonts/')) e.respondWith(fixed(req).catch(() => Response.error()));
});
"""

# Served when PWA=false: a worker that removes itself and everything it kept.
SW_OFF = """/* Aiki: offline support is switched off on this server. This worker clears itself away. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k.startsWith('aiki-')) await caches.delete(k);
  await self.registration.unregister();
  for (const c of await self.clients.matchAll()) c.navigate(c.url);
})()));
"""


_STAMP: dict = {}


def version() -> str:
    """Changes whenever the app, the welcome page or this worker changes, so devices pick up the new copy."""
    files = [f for f in sorted((WEB / "src").rglob("*")) if f.is_file() and f.suffix in {".js", ".css", ".html"}]
    key = tuple((str(f), f.stat().st_mtime_ns) for f in files) + (SW, json.dumps(MANIFEST, sort_keys=True), str(Path(__file__).with_name("landing.py").stat().st_mtime_ns))
    cache = _STAMP
    if cache.get("key") != key:
        h = hashlib.sha256()
        for f in files:
            h.update(f.read_bytes())
        h.update(SW.encode())
        h.update(json.dumps(MANIFEST, sort_keys=True).encode())
        h.update(Path(__file__).with_name("landing.py").read_bytes())
        cache.update(key=key, v=h.hexdigest()[:12])
    return cache["v"]


def enabled() -> bool:
    return bool(get_settings().pwa)


@router.get("/manifest.webmanifest")
def manifest():
    if not enabled():
        raise HTTPException(404)
    return Response(json.dumps(MANIFEST, separators=(",", ":")), media_type="application/manifest+json",
                    headers=edge.headers(browser="public, max-age=3600"))


@router.get("/share")
def share(title: str = "", text: str = "", url: str = ""):
    """Takes what was shared into the app and opens the Applications page with it in the box. Nothing is added until they press Add."""
    shared = "\n".join(x.strip() for x in (url, text, title) if x.strip())[:4000]
    return RedirectResponse(f"{START}#/applications?add={quote(shared, safe='')}", status_code=303, headers={"Cache-Control": "no-store"})


@router.post("/share")
def share_without_worker(title: str = Form(""), text: str = Form(""), url: str = Form("")):
    """Only reached when the app's worker is not running yet. Words are kept; a picture has to be shared again."""
    return share(title, text, url)


@router.get("/icons/{name}")
def icon(name: str):
    if not enabled() or name not in ICON_FILES:
        raise HTTPException(404)
    return Response((ICONS / name).read_bytes(), media_type="image/png", headers=edge.headers(browser="public, max-age=86400"))


@router.get("/sw.js")
def service_worker():
    # The browser checks this file for changes. It must come from "/" to cover the whole app, and the browser must ask each time.
    body = SW.replace("__VERSION__", version()) if enabled() else SW_OFF
    return Response(body, media_type="text/javascript", headers={**edge.headers(), "Service-Worker-Allowed": "/"})
