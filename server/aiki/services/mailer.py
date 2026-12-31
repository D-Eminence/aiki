"""Email. SMTP when configured; otherwise messages are logged and kept in memory (dev and tests)."""
from __future__ import annotations

import html
import logging
import smtplib
import threading
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from ..config import get_settings

log = logging.getLogger("aiki.mail")
OUTBOX: list[dict] = []  # only filled when SMTP is not configured
_lock = threading.Lock()


def _wrap(title: str, body_html: str, button: tuple[str, str] | None = None) -> str:
    btn = ""
    if button:
        btn = (f'<p style="margin:24px 0"><a href="{html.escape(button[1])}" style="background:#3b3f9e;color:#fff;'
               f'padding:12px 20px;border-radius:10px;text-decoration:none;font-weight:600">{html.escape(button[0])}</a></p>')
    return (f'<div style="font-family:Arial,Helvetica,sans-serif;max-width:520px;margin:0 auto;padding:24px;color:#1b1c28">'
            f'<h2 style="margin:0 0 12px">{html.escape(title)}</h2>{body_html}{btn}'
            f'<p style="color:#6b6e80;font-size:13px;margin-top:32px">Aiki. If you did not expect this email, you can ignore it.</p></div>')


def send(to: str, subject: str, text: str, html_body: str | None = None, reply_to: str | None = None) -> bool:
    s = get_settings()
    to = parseaddr(to)[1]
    if not to:
        return False
    if not s.smtp_enabled:
        with _lock:
            OUTBOX.append({"to": to, "subject": subject, "text": text, "html": html_body})
            del OUTBOX[:-200]
        log.info("EMAIL (not sent, SMTP not configured) to=%s subject=%s\n%s", to, subject, text)
        return True
    msg = EmailMessage()
    msg["From"] = s.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as srv:
            if s.smtp_tls:
                srv.starttls()
            if s.smtp_user:
                srv.login(s.smtp_user, s.smtp_password)
            srv.send_message(msg)
        return True
    except Exception as e:  # noqa: BLE001
        log.error("SMTP send failed: %s", e)
        return False


_POOL = None


def send_async(*a, **k):
    """Send after the response (on Vercel, inside the same invocation via wait_until)."""
    global _POOL
    from concurrent.futures import ThreadPoolExecutor
    from .. import runtime
    if _POOL is None:
        _POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="aiki-mail")
    runtime.background(_POOL, send, *a, **k)


def link(path: str) -> str:
    return get_settings().base_url.rstrip("/") + path


def verify_email(to: str, name: str, token: str, code: str | None = None):
    """Confirmation email. With a code, the person can type it into the sign-in screen or just click the link."""
    url = link(f"/#/verify/{token}")
    hi = f"Hi {name or 'there'},"
    if not code:
        send(to, "Confirm your email for Aiki", f"{hi}\n\nConfirm your email to finish setting up Aiki:\n{url}\n\nThis link works for 48 hours.",
             _wrap("Confirm your email", f"<p>Hi {html.escape(name or 'there')}, confirm your email to finish setting up Aiki.</p>", ("Confirm email", url)))
        return
    box = ('<p style="font-size:32px;letter-spacing:8px;font-weight:700;background:#f1f2f9;border-radius:10px;padding:14px 18px;'
           f'display:inline-block;margin:8px 0">{html.escape(code)}</p>')
    send(to, f"{code} is your Aiki confirmation code",
         f"{hi}\n\nYour Aiki confirmation code is {code}\nIt works for 15 minutes. Type it into the Aiki sign-in screen.\n\n"
         f"Or confirm with one click (works for 48 hours):\n{url}\n\nIf you did not create an Aiki account, ignore this email.",
         _wrap("Confirm your email", f"<p>Hi {html.escape(name or 'there')}, type this code into Aiki. It works for 15 minutes.</p>{box}"
               "<p>Or confirm with one click:</p>", ("Confirm email", url)))


def reset_password(to: str, name: str, token: str, admin: bool = False):
    url = link(f"/admin#reset/{token}" if admin else f"/#/reset/{token}")
    send(to, "Reset your Aiki password", f"Hi {name or 'there'},\n\nUse this link to choose a new password:\n{url}\n\nIt works for 1 hour. If you did not ask for this, ignore this email.",
         _wrap("Reset your password", "<p>Use the button to choose a new password. The link works for 1 hour.</p>", ("Choose a new password", url)))


def invite(to: str, inviter: str, workspace: str, token: str):
    url = link(f"/#/invite/{token}")
    send(to, f"{inviter} invited you to {workspace} on Aiki",
         f"{inviter} invited you to join \"{workspace}\" on Aiki.\n\nAccept the invitation:\n{url}\n\nThis link works for 7 days.",
         _wrap("You are invited", f"<p><strong>{html.escape(inviter)}</strong> invited you to join <strong>{html.escape(workspace)}</strong> on Aiki.</p>", ("Accept invitation", url)))


def notice(to: str, title: str, body: str, path: str = "/#/inbox"):
    url = link(path)
    send(to, title, f"{title}\n\n{body}\n\nOpen Aiki: {url}",
         _wrap(title, f"<p>{html.escape(body).replace(chr(10), '<br>')}</p>", ("Open Aiki", url)))


def meeting_invite(to: str, host: str, title: str, when: str, call_id: str, *, pin: str | None, member: bool, agenda: str = "", workspace: str = ""):
    """The email a meeting invitation goes out as. Someone in the workspace opens the meeting in Aiki; anyone else gets the guest link and the PIN."""
    name = title or "a meeting"
    if member:
        url = link(f"/?app=1#/call/{call_id}")
        extra = f"\n\nAgenda:\n{agenda}" if agenda else ""
        send(to, f"{host} invited you to {name}", f"{host} invited you to {name} in {workspace or 'your workspace'}.\n\nWhen: {when}{extra}\n\nOpen the meeting in Aiki (you join with one click, no PIN):\n{url}",
             _wrap("You are invited to a meeting", f"<p><strong>{html.escape(host)}</strong> invited you to <strong>{html.escape(name)}</strong>.</p><p>When: {html.escape(when)}</p>"
                   + (f'<p style="white-space:pre-wrap">{html.escape(agenda)}</p>' if agenda else ""), ("Open the meeting", url)))
        return
    url = link(f"/#/meet/{call_id}")
    box = ('<p style="font-size:32px;letter-spacing:8px;font-weight:700;background:#f1f2f9;border-radius:10px;padding:14px 18px;'
           f'display:inline-block;margin:8px 0">{html.escape(pin or "")}</p>')
    extra = f"\n\nAgenda:\n{agenda}" if agenda else ""
    send(to, f"{host} invited you to {name}", f"{host} invited you to {name}.\n\nWhen: {when}{extra}\n\nJoin from any browser, no account needed. Open this link, type your name and this PIN:\nPIN: {pin}\n{url}\n\nThe PIN is from {host}. Do not share it.",
         _wrap("You are invited to a meeting", f"<p><strong>{html.escape(host)}</strong> invited you to <strong>{html.escape(name)}</strong>.</p><p>When: {html.escape(when)}</p>"
               + (f'<p style="white-space:pre-wrap">{html.escape(agenda)}</p>' if agenda else "")
               + f"<p>Open the link, type your name and this PIN. No account needed.</p>{box}", ("Join the meeting", url)))
