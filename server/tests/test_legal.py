"""The Privacy Policy and Terms pages."""
from aiki.config import get_settings


def test_privacy_page(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "legal_name", "Acme <Ltd>")
    monkeypatch.setattr(get_settings(), "legal_contact_email", "help@example.com")
    r = client.get("/privacy")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    t = r.text
    assert "Privacy Policy" in t and "Google API Services User Data Policy" in t and "Limited Use" in t
    assert "Anthropic" in t and "Supabase" in t and "Vercel" in t and "Brevo" in t
    assert 'mailto:help@example.com' in t and "Acme &lt;Ltd&gt;" in t and "Acme <Ltd>" not in t  # names are escaped
    assert "default-src 'none'" in r.headers["content-security-policy"] and "<script" not in t


def test_terms_page_and_links(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "legal_contact_email", "")
    r = client.get("/terms")
    assert r.status_code == 200 and "Terms of Service" in r.text and 'href="/privacy"' in r.text
    assert "the contact address shown on the Aiki sign-in page" in r.text  # no email set: no broken mailto link
    assert 'mailto:' not in r.text


def test_pages_need_no_sign_in_and_are_not_api(client):
    assert client.get("/privacy").status_code == 200 and client.get("/terms").status_code == 200
    assert client.get("/api/privacy").status_code == 404


def test_google_site_verification_file(client):
    """Google Search Console checks this file to prove the site is ours. Keep it."""
    r = client.get("/googleec0d90162cabcb34.html")
    assert r.status_code == 200 and r.text == "google-site-verification: googleec0d90162cabcb34.html"


def test_about_page_is_the_public_home_page(client, monkeypatch):
    """Google's app verification wants a public page that says what Aiki is, how Google data is used, and links to the policies."""
    monkeypatch.setattr(get_settings(), "legal_contact_email", "help@example.com")
    r = client.get("/about")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    t = r.text
    assert "a workspace where AI helpers do the work" in t and "How Aiki uses your Google account" in t
    assert "Google API Services User Data Policy" in t and "Limited Use" in t
    assert 'href="/privacy"' in t and 'href="/terms"' in t and 'href="/"' in t and "mailto:help@example.com" in t
    assert "default-src 'none'" in r.headers["content-security-policy"] and "<script" not in t


def test_pages_say_what_aiki_really_asks_google_for(client, monkeypatch):
    """The policy must match the permissions Google is asked for: reading email only when it is switched on, Drive as this server has it."""
    from aiki.services import google
    st = get_settings()
    monkeypatch.setattr(st, "google_client_id", "805379827797-abc.apps.googleusercontent.com")
    monkeypatch.setattr(st, "google_picker_key", "AIzaSyFakeKeyForTests")
    for reading, drive in ((True, "all"), (False, "picked")):
        monkeypatch.setattr(st, "google_read_access", reading)
        monkeypatch.setattr(st, "google_drive_access", "auto")
        assert google.drive_mode() == drive
        for path in ("/privacy", "/about"):
            t = client.get(path).text
            assert ("search and read your email" in t or "read and search your email" in t) is reading, path
            assert ("does not read or search your inbox" in t) is (not reading), path
            assert ("choose in Google's file picker" in t or "pick the files in Google's file picker" in t) is (drive == "picked"), path
            assert ("search and read your files" in t or "find and read your Drive files" in t) is (drive == "all"), path
    # Drive not offered at all (no picker keys, no read access): the pages do not promise it
    monkeypatch.setattr(st, "google_picker_key", "")
    assert google.drive_mode() is None
    for path in ("/privacy", "/about"):
        t = client.get(path).text
        assert "file picker" not in t and "your Drive files" not in t and "read your files" not in t, path
    # and the Anthropic line names email only when email can be read
    monkeypatch.setattr(st, "google_read_access", True)
    assert "the files, emails, calendar entries" in client.get("/privacy").text
    monkeypatch.setattr(st, "google_read_access", False)
    assert "the files, calendar entries" in client.get("/privacy").text


def test_privacy_page_describes_chat_and_calls_as_the_server_runs_them(client, monkeypatch):
    s = get_settings()
    t = client.get("/privacy").text
    assert "Team chat:" in t and "cannot read private groups or one-to-one chats" in t
    assert "Calls and meetings:" in t and "run by Google by default" in t and "recording is kept in our file storage" in t
    monkeypatch.setattr(s, "call_stun_urls", "stun:stun.example.org:3478")
    monkeypatch.setattr(s, "call_turn_urls", "turn:turn.example.org:3478")
    monkeypatch.setattr(s, "call_recordings", False)
    t = client.get("/privacy").text
    assert "run by Google" not in t and "relay server is needed" in t and "recording is kept" not in t
    monkeypatch.setattr(s, "calls", False)
    t = client.get("/privacy").text
    assert "Calls and meetings:" not in t and "Team chat:" in t
    assert "audio or video calls" not in client.get("/about").text
