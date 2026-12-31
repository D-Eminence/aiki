"""Install and offline support: the manifest, the icons, the service worker, and the PWA=false switch."""
import json
import struct

from aiki import landing, pwa
from aiki.config import get_settings


def png_size(data: bytes):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def test_manifest_describes_an_installable_app(client):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/manifest+json")
    m = r.json()
    assert m["name"] == "Aiki" and m["display"] == "standalone" and m["scope"] == "/"
    assert m["start_url"] == "/?app=1"  # an installed app opens the app, not the welcome page
    assert m["theme_color"] == "#3340A3" and m["background_color"]
    purposes = {(i["sizes"], i["purpose"]) for i in m["icons"]}
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= purposes
    for s in m["shortcuts"]:
        assert s["url"].startswith("/?app=1#/")


def test_every_icon_in_the_manifest_is_a_png_of_the_size_it_claims(client):
    for i in client.get("/manifest.webmanifest").json()["icons"]:
        r = client.get(i["src"])
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        w, h = i["sizes"].split("x")
        assert png_size(r.content) == (int(w), int(h))
    r = client.get("/icons/apple-touch-icon.png")
    assert r.status_code == 200 and png_size(r.content) == (180, 180)
    assert client.get("/icons/nope.png").status_code == 404
    assert client.get("/icons/../config.py").status_code in (404, 422)


def test_service_worker_is_served_fresh_from_the_root(client):
    r = client.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert "max-age=0" in r.headers["cache-control"]
    assert r.headers["service-worker-allowed"] == "/"
    assert "__VERSION__" not in r.text and pwa.version() in r.text
    assert "startsWith('/api/')" in r.text  # data is never kept by the worker: only the app and plain pages
    assert client.get("/sw.js").text == r.text  # the same until something changes, so devices do not reinstall for nothing


def test_the_app_and_welcome_page_say_which_they_are_so_the_worker_keeps_the_right_one(client):
    assert client.get("/").headers["x-aiki-page"] == "landing"
    app = client.get("/?app=1")
    assert app.headers["x-aiki-page"] == "app"
    csp = app.headers["content-security-policy"]
    assert "worker-src 'self'" in csp and "manifest-src 'self'" in csp  # the app's script rule would otherwise block the worker
    assert 'rel="manifest"' in client.get("/").text
    assert "manifest-src 'self'" in client.get("/").headers["content-security-policy"]


def test_config_tells_the_app_whether_install_and_offline_are_on(client):
    assert client.get("/api/config").json()["pwa"] is True


def test_switching_pwa_off_removes_it_and_cleans_up_devices(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "pwa", False)
    landing._page.cache_clear()
    try:
        assert client.get("/manifest.webmanifest").status_code == 404
        assert client.get("/icons/icon-192.png").status_code == 404
        assert client.get("/api/config").json()["pwa"] is False
        sw = client.get("/sw.js")
        assert sw.status_code == 200 and "unregister" in sw.text and "caches.delete" in sw.text and "fetch" not in sw.text
        assert 'rel="manifest"' not in client.get("/").text
    finally:
        monkeypatch.setattr(get_settings(), "pwa", True)
        landing._page.cache_clear()


def test_manifest_is_valid_json_text():
    json.loads(json.dumps(pwa.MANIFEST))
