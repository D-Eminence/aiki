"""The Privacy Policy and Terms of Service pages, at /privacy and /terms.

These are drafts written from what the code does. Read them, change what is not true for your business, and have a lawyer
review them. The name and contact address come from LEGAL_NAME and LEGAL_CONTACT_EMAIL.
"""
from __future__ import annotations

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from ..config import get_settings
from ..services import google

router = APIRouter(tags=["legal"])


def _google_can_do() -> dict:
    """What this server really asks Google for. The pages must say the same, or Google's verification and the people reading them are misled."""
    rd, dm = google.reading_enabled(), google.drive_mode()
    drive_long = {"picked": ", and read the Drive files you choose in Google's file picker (a helper cannot see anything else in your Drive)",
                  "all": ", and find and read your Drive files (read only)"}.get(dm or "", "")
    drive_short = {"picked": "you pick the files in Google's file picker, and a helper can read only those files (read only) when you ask it to. Aiki cannot see anything else in your Drive. Taking a file off the list stops helpers using it.",
                   "all": "a helper can search and read your files (read only) when you ask it to."}.get(dm or "", "")
    return {"rd": rd, "dm": dm, "drive_long": drive_long, "drive_short": drive_short}

UPDATED = "10 December 2026"
CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"

CSS = """
:root{color-scheme:light dark}
body{margin:0;font:16px/1.65 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:Canvas;color:CanvasText}
main{max-width:720px;margin:0 auto;padding:24px 20px 64px}
header{display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin-bottom:8px}
header a{color:inherit}
nav a{margin-right:16px}
h1{font-size:30px;line-height:1.2;margin:16px 0 4px}
h2{font-size:20px;margin:32px 0 8px}
p,li{margin:8px 0}
ul{padding-left:1.3em}
.muted{opacity:.7;font-size:14px}
a{color:LinkText}
@media (pointer:coarse){header a,footer a{display:inline-block;padding:12px 8px}nav a{margin-right:8px}}
"""


def _contact(s) -> str:
    if s.legal_contact_email.strip():
        e = escape(s.legal_contact_email.strip())
        return f'<a href="mailto:{e}">{e}</a>'
    return "the contact address shown on the Aiki sign-in page"


def _page(title: str, body: str, other: tuple[str, str]) -> HTMLResponse:
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)} · Aiki</title><meta name="robots" content="index,follow"><style>{CSS}</style></head><body><main>'
            f'<header><strong><a href="/">Aiki</a></strong><nav><a href="/?app=1">Open the app</a><a href="{other[0]}">{escape(other[1])}</a></nav></header>'
            f'<h1>{escape(title)}</h1><p class="muted">Last updated {UPDATED}</p>{body}</main></body></html>')
    return HTMLResponse(html, headers={"Content-Security-Policy": CSP, "Cache-Control": "public, max-age=300"})


def _talk_and_calls(s) -> dict:
    """The privacy page must describe team chat and calls exactly as this server runs them (calls and recordings can be switched off; the STUN helper is the operator's choice)."""
    stun = [u.strip() for u in (s.call_stun_urls or "").split(",") if u.strip()]
    google_stun = any("google.com" in u for u in stun)
    relay = bool((s.call_turn_urls or "").strip())
    calls = (f'<li><strong>Calls and meetings:</strong> every call or meeting keeps a permanent record that the people who could see the call can open: who was invited, who joined and left and for how long, the notes people added the messages typed during the call, and who shared their screen and for how long (not what was on it). Nobody can edit or delete that record, and an administrator cannot open a private one-to-one call they were not on. '
             f'Sound, picture and shared screens go directly between the devices of the people on the call and are not stored on our servers'
             + (", except when a relay server is needed to connect two devices, which passes the encrypted stream along without keeping it" if relay else "")
             + ". To set up that direct connection, each device contacts a connection helper (a STUN server"
             + (", run by Google by default" if google_stun else "")
             + ") that learns the device's IP address."
             + (' If someone chooses to record a call, everyone on it is told, and the recording is kept in our file storage until a workspace administrator deletes it; the call record then shows who deleted it and when.' if s.call_recordings else "")
             + "</li>") if s.calls else ""
    return {"calls": calls}


@router.get("/privacy", response_class=HTMLResponse)
def privacy():
    s = get_settings()
    n = escape(s.legal_name.strip() or "Aiki")
    c = _contact(s)
    g = _google_can_do()
    tc = _talk_and_calls(s)
    body = f"""
<p>This policy explains what information Aiki collects, why, who sees it, and the choices you have. Aiki is run by {n} ("we", "us"). Questions: {c}.</p>

<h2>1. What Aiki is</h2>
<p>Aiki is a workspace app. You keep to-dos, files, chats and routines in it, and AI "helpers" do work for you inside your workspace.
Helpers are powered by Claude, an AI model from Anthropic.</p>

<h2>2. Information we collect</h2>
<ul>
<li><strong>Account details:</strong> your name, email address, time zone and language. If you sign up with a password, we store only a one-way hash of it, never the password. If you use Continue with Google, we store your Google account ID and email address.</li>
<li><strong>Your workspace content:</strong> the to-dos, files, folders, chats and messages, routines, comments and settings you create or ask helpers to create, and what you upload.</li>
<li><strong>Team chat:</strong> messages you send to channels, groups and one-to-one chats in a workspace. A channel can be read by everyone in the workspace (guests can read but not write). A group or one-to-one chat can be read only by the people in it. Workspace administrators cannot read private groups or one-to-one chats. Messages can be edited or deleted by their author, and the chat shows that they were.</li>
{tc['calls']}
<li><strong>Usage:</strong> how many helper actions you use and how much file storage you use.</li>
<li><strong>Technical details:</strong> your IP address and browser type, kept with each signed-in session so you can see and end your sessions, and used to prevent abuse and for security.</li>
<li><strong>Cookies:</strong> only the cookies that keep you signed in and complete a Google sign-in. We do not use advertising or tracking cookies.</li>
</ul>

<h2>3. Information from Google</h2>
<p>You can use Google in two ways. Each one asks for your permission on a Google screen, and you can say no.</p>
<ul>
<li><strong>Continue with Google (sign-in):</strong> we receive your name, email address and Google account ID, only to create your account or sign you in.</li>
<li><strong>Connecting Gmail, Google Calendar or Google Drive (optional):</strong> depending on what you connect, a helper can send email you have approved, {"read and search your email, " if g["rd"] else ""}see your calendar events{g["drive_long"]}.{"" if g["rd"] else " Aiki does not read or search your inbox."} A helper uses this only to do the task you asked for. Email is never sent until you approve it.</li>
</ul>
<p>We store the connection (an access token and a refresh token) encrypted, so you do not have to sign in again for every task. Content a helper reads from Google is sent to Anthropic to produce the helper's answer. It can appear in the helper's reply or in the to-dos and files the helper creates for you, and it is then kept with your workspace content like anything else you save.</p>
<p><strong>Limited Use.</strong> Aiki's use and transfer to any other app of information received from Google APIs adheres to the
<a href="https://developers.google.com/terms/api-services-user-data-policy" rel="noopener">Google API Services User Data Policy</a>, including the Limited Use requirements. In particular, we use Google data only to provide the features you asked for. We do not sell it, we do not use it for advertising, we do not use it to build or train AI models, and nobody at {n} reads it unless you ask us to for support, it is needed to investigate abuse or security problems, or the law requires it.</p>
<p>You can disconnect a Google app at any time in Aiki under Apps. That also revokes our access with Google. You can also remove Aiki in your Google Account under Security, "Third-party apps with account access".</p>

<h2>4. How we use information</h2>
<ul>
<li>To run Aiki: sign you in, save your workspace, run your routines, and send the emails you approve.</li>
<li>To send service emails: confirmation codes, password resets, invitations and routine results.</li>
<li>To keep Aiki safe and working: limit abuse, fix bugs and prevent fraud.</li>
<li>To meet legal duties.</li>
</ul>

<h2>5. Who we share it with</h2>
<p>We do not sell your information. We use these service providers to run Aiki, and they handle your information only for us:</p>
<ul>
<li><strong>Anthropic</strong> (Claude): receives your messages and, when a task needs them, the files, {"emails, " if g["rd"] else ""}calendar entries or Drive content a helper reads, to produce replies. See <a href="https://www.anthropic.com/legal/privacy" rel="noopener">Anthropic's privacy policy</a>.</li>
<li><strong>Google:</strong> only when you sign in with Google or connect a Google app.</li>
<li><strong>Supabase:</strong> our database and file storage.</li>
<li><strong>Vercel:</strong> hosting.</li>
<li><strong>Brevo:</strong> sending our emails to you.</li>
<li><strong>Paystack:</strong> card payments, if you buy a paid plan. We do not see or store your card number.</li>
</ul>
<p>Other people in a workspace you join can see what is shared in that workspace. We may also disclose information if the law requires it or to protect people from harm.</p>

<h2>6. Where information is kept</h2>
<p>Our providers may store and process information in countries outside Nigeria. We choose providers that protect information with appropriate safeguards, in line with the Nigeria Data Protection Act 2023.</p>

<h2>7. How long we keep it</h2>
<p>We keep your information while your account exists. You can delete your account in Settings under Security. That deletes your account, the workspaces you own, their files and your Google connections. Copies in backups are removed as the backups expire. We may keep limited records where the law requires it.</p>

<h2>8. Security</h2>
<p>We use encrypted connections, store passwords as hashes, encrypt Google access tokens, limit repeated sign-in attempts, and protect database tables with row-level security. No service is perfectly secure, so please use a strong, unique password.</p>

<h2>9. Your rights</h2>
<p>You can ask to see, correct or delete your information, object to or restrict how we use it, and withdraw consent. You can export your data in Settings under Your data and delete your account in Settings under Security. For anything else, contact us at {c}. You can also complain to the Nigeria Data Protection Commission.</p>

<h2>10. Children</h2>
<p>Aiki is not for people under 18, and we do not knowingly collect information from them.</p>

<h2>11. Changes</h2>
<p>If we change this policy in a way that matters, we will tell you in the app or by email before it takes effect. The date at the top shows the latest version.</p>

<h2>12. Contact</h2>
<p>{n}. Email: {c}.</p>
"""
    return _page("Privacy Policy", body, ("/terms", "Terms of Service"))


@router.get("/terms", response_class=HTMLResponse)
def terms():
    s = get_settings()
    n = escape(s.legal_name.strip() or "Aiki")
    c = _contact(s)
    body = f"""
<p>These terms are the agreement between you and {n} ("we", "us") for using Aiki. By creating an account or using Aiki, you agree to them and to our <a href="/privacy">Privacy Policy</a>. If you do not agree, do not use Aiki.</p>

<h2>1. The service</h2>
<p>Aiki is a workspace app with AI helpers that work on your to-dos, files, chats and routines, and can connect to your Google account. Aiki is currently free to use. We may change, limit or stop features, and we may introduce paid plans. If we do, we will tell you before anything you already use becomes paid.</p>

<h2>2. Your account</h2>
<ul>
<li>You must be at least 18 and able to make a binding agreement.</li>
<li>Give accurate details, keep your sign-in details to yourself, and tell us if you think someone else has used your account. You are responsible for what happens under your account.</li>
<li>One person per account.</li>
</ul>

<h2>3. Your content</h2>
<p>You keep ownership of what you put into Aiki. You give us permission to store, process and display it only as needed to run Aiki for you, including sending it to our service providers (see the Privacy Policy). You are responsible for your content and for having the right to use it.</p>

<h2>4. AI helpers</h2>
<ul>
<li>Helpers can be wrong. They can misread a file, miss something, or write something inaccurate. Check anything important before you act on it.</li>
<li>Helpers draft emails and ask for your approval first. Nothing is sent from your Gmail until you approve it, and you are responsible for the emails you approve.</li>
<li>Do not rely on helpers for legal, medical, financial or other professional advice.</li>
</ul>

<h2>5. Connected Google accounts</h2>
<p>When you connect Gmail, Google Calendar or Google Drive, you allow Aiki to use them as described in the Privacy Policy. Google's own terms also apply to your Google account. You can disconnect at any time in Aiki under Apps.</p>

<h2>6. Acceptable use</h2>
<p>Do not use Aiki to:</p>
<ul>
<li>break the law or other people's rights;</li>
<li>send spam, scams or harassment, or send email you are not allowed to send;</li>
<li>upload malware, or try to break, probe or overload Aiki or get around its limits;</li>
<li>access someone else's account or data;</li>
<li>record, copy or share a call or someone's messages in a way the law or the other people have not allowed (Aiki tells everyone on a call when it is being recorded, but you stay responsible for having the right to record);</li>
<li>create content that is illegal, harmful or abusive, or use helpers in ways that Anthropic's or Google's usage rules forbid.</li>
</ul>
<p>We may limit or suspend access to protect Aiki and its users.</p>

<h2>7. Availability and changes</h2>
<p>We work to keep Aiki running, but we do not promise it will always be available or error-free. Back up what matters to you. You can export your data in Settings under Your data. We may update Aiki and these terms. If a change matters, we will tell you before it takes effect, and using Aiki after that means you accept it.</p>

<h2>8. Paid plans</h2>
<p>If you buy a paid plan, the price and limits shown when you buy apply. Payments are in naira through Paystack. You can cancel at any time and keep the plan until the end of the period you paid for.</p>

<h2>9. Ending your use</h2>
<p>You can stop using Aiki and delete your account at any time in Settings under Security. We may suspend or end your access if you break these terms or put Aiki or others at risk.</p>

<h2>10. No warranty</h2>
<p>Aiki is provided "as is" and "as available". To the fullest extent the law allows, we make no promises about accuracy, fitness for a particular purpose or uninterrupted use.</p>

<h2>11. Limit of liability</h2>
<p>To the fullest extent the law allows, we are not liable for indirect or consequential loss, lost profit, or lost data, and our total liability to you for any claim is limited to the amount you paid us in the 12 months before the claim, or zero if you paid nothing. Nothing in these terms limits liability that cannot be limited by law.</p>

<h2>12. Governing law</h2>
<p>These terms are governed by the laws of the Federal Republic of Nigeria, and the courts of Nigeria can hear disputes about them, unless the law where you live gives you rights that cannot be waived.</p>

<h2>13. Contact</h2>
<p>{n}. Email: {c}.</p>
"""
    return _page("Terms of Service", body, ("/privacy", "Privacy Policy"))


@router.get("/googleec0d90162cabcb34.html", response_class=HTMLResponse)
def google_site_verification():
    """Proves to Google Search Console that this site is ours. Google needs it to review the app. Do not remove it."""
    return HTMLResponse("google-site-verification: googleec0d90162cabcb34.html", headers={"Cache-Control": "public, max-age=300"})


@router.get("/about", response_class=HTMLResponse)
def about():
    """The public home page that Google's app verification asks for: what Aiki is, what it does with Google data, and links to the policies."""
    s = get_settings()
    c = _contact(s)
    g = _google_can_do()
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Aiki: a workspace where AI helpers do the work</title>
<meta name="description" content="Aiki is a workspace where you say what you need and an AI helper does it: to-dos, files, chats and routines. Optional Gmail, Google Calendar and Google Drive connections. Email is only sent after you approve it.">
<meta name="robots" content="index,follow"><style>{CSS}.btn{{display:inline-block;padding:10px 18px;border-radius:8px;background:LinkText;color:Canvas;text-decoration:none;font-weight:600}}.lead{{font-size:19px;line-height:1.55}}</style></head><body><main>
<header><strong><a href="/about">Aiki</a></strong><nav><a href="/privacy">Privacy Policy</a><a href="/terms">Terms of Service</a></nav></header>
<h1>Aiki: a workspace where AI helpers do the work</h1>
<p class="lead">Say what you need, and an AI helper does it. Aiki keeps your to-dos, files, chats and routines in one workspace, and helpers work on them for you. Anything that leaves the app, such as an email, waits for your OK first.</p>
<p><a class="btn" href="/">Open Aiki</a></p>

<h2>What you can do with Aiki</h2>
<ul>
<li><strong>To-dos and files:</strong> ask a helper to add, update or write them for you.</li>
<li><strong>Chats:</strong> talk to a helper in plain language, privately or with your team.</li>
<li><strong>Routines:</strong> set up work that runs on a schedule, such as a morning summary, and get the results in your Inbox.</li>
<li><strong>Teams:</strong> invite people into a shared workspace with roles.</li>
<li><strong>Team chat and calls:</strong> channels, groups and one-to-one chats{", and audio or video calls and meetings with up to " + str(get_settings().call_max_people) + " people, with raised hands, emoji reactions, notes and a chat inside each call. Every call keeps a permanent record" if get_settings().calls else ""}.</li>
<li><strong>Google, if you choose:</strong> connect Gmail, Google Calendar and Google Drive so helpers can work with your email, schedule and documents.</li>
</ul>

<h2>How Aiki uses your Google account</h2>
<p>Aiki asks for Google access only for features you turn on, and Google shows you each permission before you agree.</p>
<ul>
<li><strong>Continue with Google:</strong> Aiki receives your name and email address to create your account or sign you in.</li>
<li><strong>Gmail:</strong> {"a helper can search and read your email when you ask it to, and can send an email from your account only after you approve it." if g["rd"] else "a helper can send an email from your account only after you approve it. Aiki does not read or search your inbox."}</li>
<li><strong>Google Calendar:</strong> a helper can see your events (read only) when you ask what is coming up.</li>
{"<li><strong>Google Drive:</strong> " + g["drive_short"] + "</li>" if g["dm"] else ""}
</ul>
<p>Aiki uses this information only to do what you asked. It does not sell it, does not use it for advertising, and does not use it to train AI models. You can disconnect any Google app in Aiki under Apps, or remove Aiki in your Google Account settings, at any time.</p>
<p>Aiki's use and transfer to any other app of information received from Google APIs adheres to the <a href="https://developers.google.com/terms/api-services-user-data-policy" rel="noopener">Google API Services User Data Policy</a>, including the Limited Use requirements. Read the full <a href="/privacy">Privacy Policy</a> and <a href="/terms">Terms of Service</a>.</p>

<h2>Contact</h2>
<p>Questions: {c}.</p>
<p><a class="btn" href="/">Open Aiki</a></p>
<p class="muted"><a href="/privacy">Privacy Policy</a> · <a href="/terms">Terms of Service</a></p>
</main></body></html>"""
    return HTMLResponse(html, headers={"Content-Security-Policy": CSP, "Cache-Control": "public, max-age=300"})
