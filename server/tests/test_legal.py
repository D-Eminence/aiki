"""The Privacy Policy and Terms pages."""
from aiki.config import get_settings


import re
from pathlib import Path

from aiki.routers import legal
from aiki.services import google

PAGES = ("/about", "/privacy", "/terms")
SENTENCE = ("Aiki's use and transfer to any other app of information received from Google APIs will adhere to Google API Services User Data Policy, "
            "including the Limited Use requirements.")


def text_of(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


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


def test_the_operator_and_contact_default_to_aiki_workspace(client):
    for path in PAGES:
        t = client.get(path).text
        assert "AIKI WORKSPACE" in t and 'href="mailto:aikiworkflow@gmail.com"' in t, path


def test_terms_page_and_links(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "legal_contact_email", "")
    r = client.get("/terms")
    assert r.status_code == 200 and "Terms of Service" in r.text and 'href="/privacy"' in r.text
    assert "the contact address shown on the Aiki sign-in page" in r.text  # no email set: no broken mailto link
    assert 'mailto:' not in r.text


def test_pages_need_no_sign_in_and_are_not_api(client):
    assert all(client.get(p).status_code == 200 for p in PAGES)
    assert client.get("/api/privacy").status_code == 404


def test_google_site_verification_file(client):
    """Google Search Console checks this file to prove the site is ours. Keep it."""
    r = client.get("/googleec0d90162cabcb34.html")
    assert r.status_code == 200 and r.text == "google-site-verification: googleec0d90162cabcb34.html"


def test_the_three_pages_are_server_rendered_dated_and_link_to_each_other(client):
    """What Google's verification looks at: plain pages (no script), the name Aiki, a Last updated date, links between them, the exact sentence."""
    for path in PAGES:
        r = client.get(path)
        t = r.text
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html"), path
        assert "<script" not in t and "default-src 'none'" in r.headers["content-security-policy"], path  # no JavaScript is needed to read them
        assert "Last updated 11 December 2026" in text_of(t), path
        assert "Aiki" in text_of(t) and "<title>" in t, path
        for other in PAGES:
            assert f'href="{other}"' in t, (path, other)  # each page links to the other two (and to itself in the menu)
        assert SENTENCE in text_of(t), path  # word for word, in the visible text
        assert SENTENCE in t, path  # and in the HTML source, unbroken by tags
    assert legal.LIMITED_USE == SENTENCE == google.LIMITED_USE


def test_about_page_is_the_public_home_page(client, monkeypatch):
    """Google's app verification wants a public page that says what Aiki is, how Google data is used, and links to the policies."""
    monkeypatch.setattr(get_settings(), "legal_contact_email", "help@example.com")
    r = client.get("/about")
    t = r.text
    assert r.status_code == 200 and "<title>Aiki: a workspace where AI helpers do the work</title>" in t
    assert "a workspace where AI helpers do the work" in t and "How Aiki uses your Google account" in t
    assert 'href="/privacy"' in t and 'href="/terms"' in t and "mailto:help@example.com" in t
    assert "Google API Services User Data Policy" in t and "Limited Use" in t
    # what it says about Google, in short
    plain = text_of(t)
    assert "Gmail: a helper can send an email from your account, and only after you approve that email" in plain
    assert "Aiki never reads or searches your inbox" in plain
    assert "Google Calendar: a helper can see your events (read only)" in plain
    assert "you pick the files in Google's file picker" in plain or "Google Drive:" not in plain


def test_the_pages_describe_exactly_what_aiki_asks_google_for_by_default(client, monkeypatch):
    """GOOGLE_READ_ACCESS=false and GOOGLE_DRIVE_ACCESS=picked (the defaults): send-only Gmail, calendar events, picked Drive files, and nothing that reads."""
    st = get_settings()
    monkeypatch.setattr(st, "google_client_id", "805379827797-abc.apps.googleusercontent.com")
    monkeypatch.setattr(st, "google_picker_key", "AIzaSyFakeKeyForTests")
    assert google.reading_enabled() is False and google.drive_mode() == "picked"
    scopes = {x for a in ("gmail", "gcal", "gdrive") for x in google.app_scopes(a)}
    assert scopes == {"https://www.googleapis.com/auth/gmail.send", "https://www.googleapis.com/auth/calendar.events.readonly", "https://www.googleapis.com/auth/drive.file"}
    p = text_of(client.get("/privacy").text)
    for must in ("gmail.send", "calendar.events.readonly", "drive.file", "Nothing is sent until you approve that email",
                 "Aiki never reads, searches or lists your inbox", "cannot create, change or delete events", "cannot see your list of calendars",
                 "Aiki cannot see, list or search anything else in your Drive", "The tokens are stored encrypted",
                 "What is sent to Anthropic, and why", "We do not sell Google data", "do not use it for advertising of any kind",
                 "We do not use it to develop, improve or train AI or machine-learning models",
                 "Disconnect", "Delete everything", "ends Aiki's access with Google",
                 "Earlier versions of Aiki could ask for more", "Reconnect to use the narrower permission"):
        assert must in p, must
    assert "gmail.readonly" not in p and "drive.readonly" not in p and "search and read your email" not in p
    assert 'href="https://myaccount.google.com/permissions"' in client.get("/privacy").text and 'href="https://myaccount.google.com/permissions"' in client.get("/about").text
    t = text_of(client.get("/terms").text)
    assert "Gmail to send email you approve (Aiki does not read or search your inbox)" in t and "only for the files you pick in Google's file picker" in t
    assert "Reading email" not in t


def test_pages_say_what_aiki_really_asks_google_for(client, monkeypatch):
    """The policy must match the permissions Google is asked for: reading email only when it is switched on, Drive as this server has it."""
    st = get_settings()
    monkeypatch.setattr(st, "google_client_id", "805379827797-abc.apps.googleusercontent.com")
    monkeypatch.setattr(st, "google_picker_key", "AIzaSyFakeKeyForTests")
    says = {  # what each page says, for reading off / on
        False: {"/privacy": "Aiki never reads, searches or lists your inbox", "/about": "Aiki never reads or searches your inbox", "/terms": "Aiki does not read or search your inbox"},
        True: {"/privacy": "read your email (gmail.readonly)", "/about": "search and read your email when you ask it to", "/terms": "Gmail to read your email when you ask"}}
    for reading, drive in ((True, "all"), (False, "picked")):
        monkeypatch.setattr(st, "google_read_access", reading)
        monkeypatch.setattr(st, "google_drive_access", "auto")
        assert google.drive_mode() == drive
        for path in ("/privacy", "/about", "/terms"):
            t = text_of(client.get(path).text)
            assert says[reading][path] in t, (reading, path)
            assert says[not reading][path] not in t, (reading, path)
            assert ("Google's file picker" in t) is (drive == "picked"), (drive, path)
            assert ("read your files (read only)" in t or "search and read your files" in t or "see and download your Drive files" in t) is (drive == "all"), (drive, path)
        p = text_of(client.get("/privacy").text)
        assert ("gmail.readonly" in p) is reading and ("drive.readonly" in p) is (drive == "all")
    # Drive not offered at all (no picker keys, no read access): the pages do not promise it
    monkeypatch.setattr(st, "google_picker_key", "")
    assert google.drive_mode() is None
    for path in PAGES:
        t = text_of(client.get(path).text)
        assert "file picker" not in t and "Google Drive" not in t and "your Drive" not in t.replace("or your whole Drive", ""), path


def test_the_connect_screens_say_the_same_as_the_pages(client, monkeypatch):
    """The app's connect screens (words from /api/config) and the web source carry the same statements and the exact sentence."""
    st = get_settings()
    monkeypatch.setattr(st, "google_client_id", "805379827797-abc.apps.googleusercontent.com")
    monkeypatch.setattr(st, "google_client_secret", "x")
    monkeypatch.setattr(st, "google_picker_key", "AIzaSyFakeKeyForTests")
    cfg = client.get("/api/config").json()
    copy, use = cfg["googleCopy"], cfg["googleUse"]
    assert use["limited"] == SENTENCE
    assert copy["gmail"]["perms"] == ["Send email from your Gmail, only after you approve each one"] and "never reads, searches or lists your inbox" in copy["gmail"]["never"]
    assert copy["gcal"]["perms"] == ["See your calendar events (read only)"] and "cannot create, change or delete events" in copy["gcal"]["never"]
    assert copy["gdrive"]["perms"] == ["See and read only the files you choose in Google's file picker (read only)"] and "rest of your Drive" in copy["gdrive"]["never"]
    blob = " ".join([use["keep"], use["send"], use["undo"]] + [x for a in copy.values() for x in a["perms"] + [a["never"], a["desc"]]])
    assert "encrypted" in use["keep"] and "Anthropic" in use["send"] and "train AI models" in use["send"] and "disconnect" in use["undo"]
    assert not re.search(r"read your email|search and read|whole drive|find and read your files", blob, re.I)
    # the wider (non-default) setting is described as what it is, from the same source
    monkeypatch.setattr(st, "google_read_access", True)
    monkeypatch.setattr(st, "google_drive_access", "auto")
    wide = client.get("/api/config").json()["googleCopy"]
    assert "Search and read your messages" in " ".join(wide["gmail"]["perms"]) and "Search file names" in wide["gdrive"]["perms"][0]
    # the web app has the narrow words as its fallback, and none of the wide ones in its source
    web = Path(__file__).resolve().parents[2] / "web" / "src" / "js"
    if web.exists():
        src = "".join(f.read_text() for f in web.glob("*.js"))
        assert not re.search(r"read your email|Search and read|whole Drive|Read threads|add events", src, re.I)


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
