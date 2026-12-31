"""The About page, Privacy Policy and Terms of Service, at /about, /privacy and /terms.

They are plain server-rendered HTML (no script), they link to each other, and what they say about Google comes from the same settings
that decide what Aiki asks Google for, so the pages cannot drift from the app. The operator's name and contact address come from
LEGAL_NAME and LEGAL_CONTACT_EMAIL. These are drafts written from what the code does: read them, change what is not true for your
business, and have a lawyer review them. Change UPDATED whenever the wording changes.
"""
from __future__ import annotations

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from .. import edge
from ..config import get_settings
from ..services import google

router = APIRouter(tags=["legal"])

UPDATED = "11 December 2026"
# Google requires this sentence, word for word, wherever an app explains how it uses Google user data. The connect screens of the
# app say the same thing (from the same constant, via /api/config).
LIMITED_USE = google.LIMITED_USE
GOOGLE_POLICY_URL = "https://developers.google.com/terms/api-services-user-data-policy"
GOOGLE_PERMISSIONS_URL = "https://myaccount.google.com/permissions"
CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"

CSS = """
:root{color-scheme:light dark}
body{margin:0;font:16px/1.65 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:Canvas;color:CanvasText}
main{max-width:720px;margin:0 auto;padding:24px 20px 64px}
header{display:flex;gap:8px 16px;align-items:center;flex-wrap:wrap;margin-bottom:8px}
header a,footer a{color:inherit}
nav{display:flex;flex-wrap:wrap;gap:0 16px}
nav a[aria-current=page]{font-weight:700;text-decoration:none}
footer{margin-top:40px;padding-top:16px;border-top:1px solid color-mix(in srgb,CanvasText 20%,transparent)}
h1{font-size:30px;line-height:1.2;margin:16px 0 4px}
h2{font-size:20px;margin:32px 0 8px}
h3{font-size:17px;margin:20px 0 4px}
p,li{margin:8px 0}
ul{padding-left:1.3em}
.muted{opacity:.7;font-size:14px}
a{color:LinkText}
.btn{display:inline-block;padding:10px 18px;border-radius:8px;background:LinkText;color:Canvas;text-decoration:none;font-weight:600}
.lead{font-size:19px;line-height:1.55}
@media (pointer:coarse){header a,footer a{display:inline-block;padding:12px 8px}nav{gap:0 4px}}
"""

PAGES = (("/about", "About"), ("/privacy", "Privacy Policy"), ("/terms", "Terms of Service"))


def _nav(here: str) -> str:
    cur = ' aria-current="page"'
    links = "".join(f'<a href="{u}"{cur if u == here else ""}>{escape(t)}</a>' for u, t in PAGES)
    return f'<nav aria-label="Aiki pages">{links}<a href="/?app=1">Open the app</a></nav>'


def _contact(s) -> str:
    if s.legal_contact_email.strip():
        e = escape(s.legal_contact_email.strip())
        return f'<a href="mailto:{e}">{e}</a>'
    return "the contact address shown on the Aiki sign-in page"


def _operator(s) -> str:
    return escape(s.legal_name.strip() or "AIKI WORKSPACE")


def _shell(here: str, head_extra: str, body: str, s) -> HTMLResponse:
    """Every page has the same frame: the name "Aiki", links to the other two pages (top and bottom), and who runs it."""
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'{head_extra}<meta name="robots" content="index,follow"><style>{CSS}</style></head><body><main>'
            f'<header><strong><a href="/about">Aiki</a></strong>{_nav(here)}</header>'
            f'{body}'
            f'<footer><p class="muted">Aiki is run by {_operator(s)}. Contact: {_contact(s)}.</p>'
            f'<p class="muted"><a href="/about">About</a> · <a href="/privacy">Privacy Policy</a> · <a href="/terms">Terms of Service</a></p></footer>'
            f'</main></body></html>')
    return HTMLResponse(html, headers={"Content-Security-Policy": CSP, **edge.headers(browser="public, max-age=300")})


def _page(title: str, here: str, body: str, s) -> HTMLResponse:
    return _shell(here, f"<title>{escape(title)} · Aiki</title>", f'<h1>{escape(title)}</h1><p class="muted">Last updated {UPDATED}</p>{body}', s)


def _google_can_do() -> dict:
    """What this server really asks Google for. The pages must say the same, or Google's verification and the people reading them are misled."""
    rd, dm = google.reading_enabled(), google.drive_mode()
    return {"rd": rd, "dm": dm}


def _names(g: dict, joiner: str) -> str:
    """"Gmail, Google Calendar and Google Drive": Drive is named only when this server offers it."""
    return f"Gmail, Google Calendar {joiner} Google Drive" if g["dm"] else f"Gmail {joiner} Google Calendar"


def _short(g: dict) -> str:
    """The one-paragraph version at the top of the privacy page."""
    rd, dm = g["rd"], g["dm"]
    parts = ["Aiki can <strong>send</strong> an email from your Gmail, but only after you approve that email." if not rd else
             "Aiki can <strong>send</strong> an email from your Gmail, but only after you approve that email, and can read and search your email when you ask a helper to.",
             "It can <strong>see your calendar events</strong> (read only)."]
    if dm == "picked":
        parts.append("It can read <strong>only the Drive files you pick</strong> in Google's file picker, and it cannot see the rest of your Drive.")
    elif dm == "all":
        parts.append("It can search and read your Drive files (read only) when you ask a helper to.")
    if not rd:
        parts.append("It never reads or searches your inbox.")
    parts.append("We do not sell your information, show ads, or use Google data to train AI models.")
    return " ".join(parts)


def _google_items(g: dict) -> str:
    """The three connectable apps, one list item each, in the words of what Aiki is allowed to do with each (privacy page)."""
    rd, dm = g["rd"], g["dm"]
    if rd:
        gmail = ("<li><strong>Gmail: read and send.</strong> Permissions: read your email (gmail.readonly) and send email on your behalf (gmail.send). "
                 "A helper can search and read your email when you ask it to. It drafts an email inside Aiki and nothing is sent until you approve that email.</li>")
    else:
        gmail = ("<li><strong>Gmail: send only, and only after you approve.</strong> Permission: send email on your behalf (gmail.send). When you ask a helper to write an email, "
                 "it drafts it inside Aiki and shows it to you. Nothing is sent until you approve that email, and then Aiki sends it from your Gmail account. "
                 "Aiki never reads, searches or lists your inbox, your drafts, your sent mail or any other message.</li>")
    cal = ("<li><strong>Google Calendar: see events, read only.</strong> Permission: see your events (calendar.events.readonly). When you ask a helper about your schedule, "
           "Aiki fetches the title, start and end time and place of your upcoming events (up to 30 events, looking at most 30 days ahead). "
           "It cannot create, change or delete events, and it cannot see your list of calendars or their settings.</li>")
    if dm == "picked":
        drive = ("<li><strong>Google Drive: only the files you pick.</strong> Permission: the files you choose with this app (drive.file), used with Google's own file picker. "
                 "You choose files in the picker (Google Docs, Sheets and Slides, and text, CSV, JSON or Markdown files). Aiki checks each choice with Google and keeps only the file's name, type and ID. "
                 "A helper can read those files, and only those, when you ask it to. Aiki cannot see, list or search anything else in your Drive, and it never creates, changes or deletes a file. "
                 "(Google words this permission for every app as \"see, edit, create and delete the files you use with this app\". Aiki only reads.) "
                 "You can take a file off the list at any time and helpers stop using it.</li>")
    elif dm == "all":
        drive = ("<li><strong>Google Drive: read only.</strong> Permission: see and download your Drive files (drive.readonly). A helper can search and read your files when you ask it to. "
                 "It cannot create, change or delete files.</li>")
    else:
        drive = ""
    return gmail + cal + drive


def _google_summary(g: dict) -> str:
    """The same three apps, short (About page)."""
    rd, dm = g["rd"], g["dm"]
    gmail = ("a helper can search and read your email when you ask it to, and can send an email from your account only after you approve it." if rd
             else "a helper can send an email from your account, and only after you approve that email. Aiki never reads or searches your inbox.")
    drive = {"picked": "you pick the files in Google's file picker, and a helper can read only those files (read only) when you ask it to. Aiki cannot see anything else in your Drive.",
             "all": "a helper can search and read your files (read only) when you ask it to."}.get(dm or "", "")
    return (f"<li><strong>Gmail:</strong> {gmail}</li>"
            "<li><strong>Google Calendar:</strong> a helper can see your events (read only) when you ask what is coming up. It cannot change your calendar.</li>"
            + (f"<li><strong>Google Drive:</strong> {drive}</li>" if drive else ""))


def _talk_and_calls(s) -> dict:
    """The privacy page must describe team chat and calls exactly as this server runs them (calls and recordings can be switched off; the STUN helper is the operator's choice)."""
    stun = [u.strip() for u in (s.call_stun_urls or "").split(",") if u.strip()]
    google_stun = any("google.com" in u for u in stun)
    relay = bool((s.call_turn_urls or "").strip()) or bool((s.call_cloudflare_turn_key_id or "").strip() and (s.call_cloudflare_turn_secret or "").strip())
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
    n = _operator(s)
    c = _contact(s)
    g = _google_can_do()
    rd = g["rd"]
    tc = _talk_and_calls(s)
    body = f"""
<p>This policy explains what information Aiki collects, why, who sees it, and the choices you have. Aiki is run by <strong>{n}</strong> ("we", "us"). Questions, or a request to see or delete your information: {c}.</p>
<p>The short version about your Google account: {_short(g)}</p>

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
<p>Aiki uses Google in two separate ways. Each one asks for your permission on a Google screen first, and you can say no. Nothing is connected until you agree, and you choose each app on its own.</p>

<h3>Continue with Google (sign-in)</h3>
<p>If you choose Continue with Google, Google tells us your name, email address and Google account ID (the permissions openid, email and profile). We use them only to create your account or sign you in. This does not give Aiki any access to your Gmail, Calendar or Drive.</p>

<h3>Connecting {_names(g, "or")} (optional)</h3>
<p>Aiki asks Google for the narrowest permission that does each job:</p>
<ul>
{_google_items(g)}
</ul>

<h3>What we store</h3>
<ul>
<li>For each connected app: the Google account's email address, the list of permissions Google granted, and the access token and refresh token that let Aiki keep working without asking you to sign in every time. <strong>The tokens are stored encrypted</strong>; we keep no readable copy.</li>
{"<li>For Drive: the name, type and ID of each file you picked. Not the file itself.</li>" if g["dm"] == "picked" else ""}
<li>Aiki does not keep a copy of your {"Gmail, your calendar or your Drive" if g["dm"] else "Gmail or your calendar"}. What a helper reads from Google is used to answer you. If the helper puts some of it in its reply, a to-do or a file, that is saved in your workspace like anything else you save, and you can delete it there.</li>
</ul>

<h3>What is sent to Anthropic, and why</h3>
<p>Helpers are powered by Claude, an AI model from Anthropic. To answer you, Aiki sends Anthropic what the task needs: your message and the recent conversation, the parts of your workspace the helper needs (such as to-dos and the text of your files), the text of the email a helper is drafting for you, and, only when you ask a helper to use them, the details of your calendar events{" or the text of a Drive file you picked" if g["dm"] == "picked" else " or the text of a Drive file" if g["dm"] == "all" else ""}{" or an email it reads" if rd else ""}. Anthropic processes this only to write the reply, draft or answer and send it back to us. We send Google data to nobody else for any other purpose. See <a href="https://www.anthropic.com/legal/privacy" rel="noopener">Anthropic's privacy policy</a> for how it handles data.</p>

<h3>Limited Use of Google data</h3>
<p>{LIMITED_USE} Read the <a href="{GOOGLE_POLICY_URL}" rel="noopener">Google API Services User Data Policy</a>. In plain words:</p>
<ul>
<li>We use Google data only to provide the features you asked for, as described on this page.</li>
<li>We do not sell Google data, and we do not use it for advertising of any kind.</li>
<li>We do not use it to develop, improve or train AI or machine-learning models.</li>
<li>We pass it on only to run those features (to Anthropic, as described above), to keep Aiki secure or stop abuse, because the law requires it, or with your permission.</li>
<li>Nobody at {n} reads it unless you ask us to for support, it is needed to investigate abuse or a security problem, or the law requires it.</li>
</ul>

<h3>How to disconnect, revoke or delete</h3>
<ul>
<li><strong>In Aiki:</strong> open Apps, choose the app, press Manage, then Disconnect. Aiki tells Google to end the access and deletes the stored tokens and the list of picked files.</li>
<li><strong>In your Google Account:</strong> open <a href="{GOOGLE_PERMISSIONS_URL}" rel="noopener">your Google Account's list of apps and services with access to your account</a>, choose Aiki, and remove its access. Aiki then shows the connection as needing to be reconnected, and can no longer use it.</li>
<li><strong>Delete everything:</strong> delete your account in Settings under Security. That deletes your account, the workspaces you own and their files, and your Google connections, and it ends Aiki's access with Google.</li>
<li><strong>Things a helper saved from Google data</strong> (for example a to-do made from an event) stay in your workspace until you delete them, or delete your account.</li>
{"<li>Earlier versions of Aiki could ask for more (reading email, or your whole Drive). Aiki no longer asks for that. If you connected under the old permission, Aiki shows &quot;Reconnect to use the narrower permission&quot; on that app, and reconnecting ends the old permission with Google.</li>" if not rd else ""}
<li>You can also write to {c} and ask us to delete your information.</li>
</ul>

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
<li><strong>Anthropic</strong> (Claude): receives what a helper needs to answer you, as described in section 3. See <a href="https://www.anthropic.com/legal/privacy" rel="noopener">Anthropic's privacy policy</a>.</li>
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
<p>We keep your information while your account exists. Google connection tokens are deleted when you disconnect the app or delete your account. You can delete your account in Settings under Security. That deletes your account, the workspaces you own, their files and your Google connections. Copies in backups are removed as the backups expire. We may keep limited records where the law requires it.</p>

<h2>8. Security</h2>
<p>We use encrypted connections, store passwords as hashes, encrypt Google access tokens, limit repeated sign-in attempts, and protect database tables with row-level security. No service is perfectly secure, so please use a strong, unique password.</p>

<h2>9. Your rights</h2>
<p>You can ask to see, correct or delete your information, object to or restrict how we use it, and withdraw consent. You can export your data in Settings under Your data and delete your account in Settings under Security. For anything else, contact us at {c}. You can also complain to the Nigeria Data Protection Commission.</p>

<h2>10. Children</h2>
<p>Aiki is not for people under 18, and we do not knowingly collect information from them.</p>

<h2>11. Changes</h2>
<p>If we change this policy in a way that matters, we will tell you in the app or by email before it takes effect. The date at the top shows the latest version.</p>

<h2>12. Contact</h2>
<p>{n}. Email: {c}. See also our <a href="/terms">Terms of Service</a> and the <a href="/about">About page</a>.</p>
"""
    return _page("Privacy Policy", "/privacy", body, s)


@router.get("/terms", response_class=HTMLResponse)
def terms():
    s = get_settings()
    n = _operator(s)
    c = _contact(s)
    g = _google_can_do()
    terms_apps = ("Gmail to send email you approve (Aiki does not read or search your inbox), " if not g["rd"] else "Gmail to read your email when you ask and to send email you approve, ") \
        + ("Google Calendar to see your events (read only)" if not g["dm"] else "Google Calendar to see your events (read only), and Google Drive "
           + ("only for the files you pick in Google's file picker" if g["dm"] == "picked" else "to read your files (read only)"))
    body = f"""
<p>These terms are the agreement between you and <strong>{n}</strong> ("we", "us") for using Aiki. By creating an account or using Aiki, you agree to them and to our <a href="/privacy">Privacy Policy</a>. If you do not agree, do not use Aiki. Aiki is described on the <a href="/about">About page</a>.</p>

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
<p>When you connect {_names(g, "or")}, you allow Aiki to use them only as the <a href="/privacy">Privacy Policy</a> describes:
{terms_apps}.
{LIMITED_USE} Google's own terms also apply to your Google account. You can disconnect at any time in Aiki under Apps, or remove Aiki's access in your Google Account.</p>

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
    return _page("Terms of Service", "/terms", body, s)


@router.get("/googleec0d90162cabcb34.html", response_class=HTMLResponse)
def google_site_verification():
    """Proves to Google Search Console that this site is ours. Google needs it to review the app. Do not remove it."""
    return HTMLResponse("google-site-verification: googleec0d90162cabcb34.html", headers={"Cache-Control": "public, max-age=300"})


@router.get("/about", response_class=HTMLResponse)
def about():
    """The public home page that Google's app verification asks for: the name Aiki, what it does, how it uses Google data, links to the policies."""
    s = get_settings()
    n = _operator(s)
    c = _contact(s)
    g = _google_can_do()
    calls = (", and audio or video calls and meetings with up to " + str(s.call_max_people) + " people, with raised hands, emoji reactions, notes and a chat inside each call. Every call keeps a permanent record") if s.calls else ""
    head = ('<title>Aiki: a workspace where AI helpers do the work</title>'
            '<meta name="description" content="Aiki is a workspace where you say what you need and an AI helper does it: to-dos, files, chats and routines. Optional Google connections: Gmail send-only after you approve, Calendar events read only, and only the Drive files you pick.">')
    body = f"""
<h1>Aiki: a workspace where AI helpers do the work</h1>
<p class="muted">Last updated {UPDATED}</p>
<p class="lead">Say what you need, and an AI helper does it. Aiki keeps your to-dos, files, chats and routines in one workspace, and helpers work on them for you. Anything that leaves the app, such as an email, waits for your OK first.</p>
<p><a class="btn" href="/?app=1">Open Aiki</a></p>

<h2>What you can do with Aiki</h2>
<ul>
<li><strong>To-dos and files:</strong> ask a helper to add, update or write them for you.</li>
<li><strong>Chats:</strong> talk to a helper in plain language, privately or with your team.</li>
<li><strong>Routines:</strong> set up work that runs on a schedule, such as a morning summary, and get the results in your Inbox.</li>
<li><strong>Teams:</strong> invite people into a shared workspace with roles.</li>
<li><strong>Team chat and calls:</strong> channels, groups and one-to-one chats{calls}.</li>
<li><strong>Google, if you choose:</strong> connect {_names(g, "and")}, each on its own, so helpers can work with them in the limited ways below.</li>
</ul>

<h2>How Aiki uses your Google account</h2>
<p>Aiki asks for Google access only for features you turn on. Google shows you each permission before you agree, and you can disconnect at any time.</p>
<ul>
<li><strong>Continue with Google:</strong> Aiki receives your name, email address and account ID, only to create your account or sign you in.</li>
{_google_summary(g)}
</ul>
<p>Aiki stores your Google connection encrypted, and uses what it gets from Google only to do what you asked. It does not sell it, does not use it for advertising, and does not use it to train AI models. To write a reply, a helper may send the calendar events{" or picked file text" if g["dm"] == "picked" else ""} it needs to Anthropic, the company behind the Claude AI model, and to nobody else.</p>
<p>{LIMITED_USE} Read the <a href="{GOOGLE_POLICY_URL}" rel="noopener">Google API Services User Data Policy</a>.</p>
<p>To disconnect, open Apps in Aiki and press Manage, then Disconnect, or remove Aiki in <a href="{GOOGLE_PERMISSIONS_URL}" rel="noopener">your Google Account</a>. The full details are in the <a href="/privacy">Privacy Policy</a>, and the rules for using Aiki are in the <a href="/terms">Terms of Service</a>.</p>

<h2>Who runs Aiki</h2>
<p>Aiki is run by <strong>{n}</strong>. Questions: {c}.</p>
<p><a class="btn" href="/?app=1">Open Aiki</a></p>
"""
    return _shell("/about", head, body, s)
