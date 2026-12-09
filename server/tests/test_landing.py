"""The welcome page at "/" for people who have not signed in, and who still goes straight to the app."""
import base64
import hashlib
import re

from aiki.config import get_settings
from aiki import landing


def test_home_page_shows_the_welcome_page_to_visitors(client):
    r = client.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    t = r.text
    assert "Say it once." in t and "Get it done." in t and "Nothing leaves without your OK." in t
    assert 'href="/?app=1"' in t and 'href="/privacy"' in t and 'href="/terms"' in t and 'href="/about"' in t
    assert "Google API Services User Data Policy" in t and "Limited Use" in t
    assert 'name="description"' in t and 'rel="canonical"' in t
    assert r.headers["vary"] == "Cookie"


def test_welcome_page_is_self_contained_and_its_only_script_is_allowed_by_hash(client):
    r = client.get("/")
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src 'sha256-" in csp
    scripts = re.findall(r"<script>(.*?)</script>", r.text, re.S)
    assert scripts == [landing.REDIRECT_JS]
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
    assert f"'sha256-{digest}'" in csp
    assert not re.search(r'src="https?://|rel="stylesheet"|url\(https?://|@import', r.text)  # nothing loaded from another site
    assert "@font-face" in r.text and "data:font/woff2;base64," in r.text  # the app's own letters, nothing to download


def test_links_with_a_hash_address_open_the_app(client):
    # confirm-email, reset-password and invite links look like /#/verify/..., so the page sends them on to the app
    assert "location.hash.indexOf('#/')===0" in landing.REDIRECT_JS and "/?app=1" in landing.REDIRECT_JS


def test_people_who_signed_in_before_or_ask_for_the_app_get_the_app(client):
    def app_html(r):
        return r.status_code == 200 and landing.REDIRECT_JS not in r.text and "Nothing leaves without your OK." not in r.text
    assert app_html(client.get("/?app=1"))
    assert app_html(client.get("/?anything=1"))
    assert app_html(client.get("/", cookies={landing.HINT_COOKIE: "1"}))
    assert app_html(client.get("/", cookies={"aiki_at": "x"}))  # just came back from Google with a session


def test_welcome_page_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "landing_page", False)
    r = client.get("/")
    assert landing.REDIRECT_JS not in r.text and "Nothing leaves without your OK." not in r.text
