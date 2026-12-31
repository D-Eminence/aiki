"""What Vercel may keep near people: only answers that are the same for everyone, and never one that reads or sets a cookie."""
from conftest import H, make_client

EDGE = "vercel-cdn-cache-control"


def test_the_shared_answers_are_marked(app):
    c = make_client(app)
    for path in ["/api/config", "/?app=1", "/manifest.webmanifest", "/sw.js", "/icons/icon-192.png", "/privacy", "/terms", "/about"]:
        r = c.get(path)
        assert r.status_code == 200 and r.headers[EDGE].startswith("max-age="), path
        assert "set-cookie" not in r.headers and "Cookie" not in r.headers.get("vary", ""), path


def test_anything_about_a_person_is_not(me, app):
    for path in ["/api/auth/me", f"/api/w/{me.wid}/snapshot", "/healthz"]:
        r = me.c.get(path)
        assert r.status_code == 200 and EDGE not in r.headers, path
    # plain "/" is the app or the welcome page depending on the visitor's cookies
    signed_in, stranger = me.c.get("/"), make_client(app).get("/")
    assert EDGE not in signed_in.headers and EDGE not in stranger.headers
    assert signed_in.headers["x-aiki-page"] == "app" and stranger.headers["x-aiki-page"] == "landing"


def test_a_signed_in_visitor_gets_the_same_app_page_as_a_stranger(me, app):
    assert me.c.get("/?app=1").content == make_client(app).get("/?app=1").content
    assert me.c.get("/api/config").json() == make_client(app).get("/api/config", headers=H).json()
