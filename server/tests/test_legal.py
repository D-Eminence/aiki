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
