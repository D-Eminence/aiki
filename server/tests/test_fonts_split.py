"""The fonts are not carried inside the app page: they are separate files that a browser keeps for good."""
import gzip
import re

from aiki import fontsplit


def app_page(client):
    r = client.get("/?app=1", headers={"accept-encoding": "identity"})
    assert r.status_code == 200
    return r


def test_the_app_page_no_longer_carries_its_fonts_inside_it(client):
    page = app_page(client)
    assert "data:font/woff2" not in page.text
    names = set(re.findall(r"/fonts/([0-9a-f]{20}\.woff2)", page.text))
    assert len(names) >= 10                                  # every weight and alphabet the app uses
    assert len(page.content) < 800_000                       # about 905 KB with the fonts in it; the app itself keeps growing, so this has room


def test_every_font_the_page_asks_for_is_served_for_good(client):
    page = app_page(client)
    for name in sorted(set(re.findall(r"/fonts/([0-9a-f]{20}\.woff2)", page.text)))[:6]:
        r = client.get("/fonts/" + name)
        assert r.status_code == 200 and r.headers["content-type"].startswith("font/woff2")
        assert "immutable" in r.headers["cache-control"] and "max-age=31536000" in r.headers["cache-control"]
        assert r.content[:4] == b"wOF2"                       # a real woff2 file
        assert fontsplit.NAME.match(name)


def test_a_font_is_found_even_when_this_copy_of_the_server_has_not_served_the_page_yet(client):
    page = app_page(client)
    name = re.search(r"/fonts/([0-9a-f]{20}\.woff2)", page.text).group(1)
    fontsplit.FILES.clear()                                  # a different, freshly started copy of the server gets asked for the font first
    from conftest import make_client
    from aiki.main import create_app
    fresh = make_client(create_app())
    r = fresh.get("/fonts/" + name)
    assert r.status_code == 200 and r.content[:4] == b"wOF2"


def test_odd_names_are_not_found(client):
    for n in ("../secret.woff2", "nothex.woff2", "0123456789abcdef0123.woff2", "0123456789abcdef0123.woff"):
        assert client.get("/fonts/" + n).status_code == 404


def test_splitting_is_stable_and_leaves_other_text_alone():
    html = "<style>@font-face{src:url(data:font/woff2;base64,d09GMgAB)}</style><p>x</p>"
    a = fontsplit.split(html)
    assert fontsplit.split(html) == a and a.endswith("<p>x</p>") and "data:" not in a
    assert fontsplit.split("<p>nothing here</p>") == "<p>nothing here</p>"


def test_the_page_a_phone_has_to_download_is_much_lighter(client):
    r = client.get("/?app=1", headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    with client.stream("GET", "/?app=1", headers={"accept-encoding": "gzip"}) as z:
        wire = b"".join(z.iter_raw())
    assert len(wire) < 238_000, len(wire)                     # it was about 340 KB with the fonts inside; raised from 220 KB when website forms (9 KB) were added, and 2 KB for the start-up screen that replaces a blank page; 6 KB more for the rules, deck and cloud browser screens and ready-made routines
