"""
Outgoing email: sign-up codes and teammate invitations.

Two transports, picked from the environment (never from wipit.toml or the database):
  - Resend's HTTP API:  RESEND_API_KEY  (+ WIPIT_EMAIL_FROM, e.g. "WIPit <no-reply@wipit.dev>")
  - SMTP:               SMTP_HOST, SMTP_PORT (587), SMTP_USERNAME, SMTP_PASSWORD (+ WIPIT_EMAIL_FROM)
With neither set, email is off: a laptop install signs people in without a code, and invitations are only shown
inside WIPit. Keys and message bodies are never logged (bodies hold one-time codes).
"""
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

import httpx

from app.core.ai.secrets import get_secret

logger = logging.getLogger("wipit.mailer")

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_FROM = "WIPit <no-reply@wipit.dev>"


class EmailError(Exception):
    """Sending failed. The message is safe to show: it never contains keys or the email body."""


def _resend_key() -> Optional[str]:
    return get_secret("RESEND_API_KEY")


def _smtp_host() -> Optional[str]:
    return (os.environ.get("SMTP_HOST") or "").strip() or None


def _dev_dir() -> Optional[str]:
    """WIPIT_EMAIL_DIR: development only. Messages are written there as files instead of being sent."""
    if os.environ.get("WIPIT_ENV") == "production":
        return None
    return (os.environ.get("WIPIT_EMAIL_DIR") or "").strip() or None


def is_configured() -> bool:
    if os.environ.get("WIPIT_TESTING") == "1" and os.environ.get("WIPIT_TEST_EMAIL") != "1":
        return False
    return bool(_resend_key() or _smtp_host() or _dev_dir())


def sender() -> str:
    # Environment first, then the laptop's .env, so a local server sends from the same address as production.
    return (get_secret("WIPIT_EMAIL_FROM") or "").strip() or DEFAULT_FROM


# Tests swap this for a list to capture messages instead of sending them.
outbox: Optional[list] = None


def send(to: str, subject: str, text: str, html: Optional[str] = None, reply_to: Optional[str] = None) -> None:
    """Send one email or raise EmailError. `reply_to` lets a reply go to someone other than the sender."""
    if outbox is not None:
        outbox.append({"to": to, "subject": subject, "text": text, "html": html, "reply_to": reply_to})
        return
    key = _resend_key()
    dev_dir = _dev_dir()
    if dev_dir and not key and not _smtp_host():
        import json
        import time
        Path(dev_dir).mkdir(parents=True, exist_ok=True)
        (Path(dev_dir) / f"{time.time_ns()}.json").write_text(
            json.dumps({"to": to, "subject": subject, "text": text}), encoding="utf-8")
        return
    if key:
        payload = {"from": sender(), "to": [to], "subject": subject, "text": text}
        if html:
            payload["html"] = html
        if reply_to:
            payload["reply_to"] = reply_to
        try:
            res = httpx.post(RESEND_URL, json=payload, headers={"Authorization": f"Bearer {key}"}, timeout=15)
        except httpx.HTTPError as e:
            raise EmailError(f"Couldn't reach the email service ({type(e).__name__}).") from e
        if res.status_code >= 400:
            # Resend's error text names the problem (unverified domain, bad sender) and never echoes the key.
            try:
                reason = res.json().get("message") or ""
            except ValueError:
                reason = ""
            logger.warning("Resend refused an email (HTTP %s): %s", res.status_code, reason[:200])
            raise EmailError("The email service refused the message. Check RESEND_API_KEY and WIPIT_EMAIL_FROM.")
        return

    host = _smtp_host()
    if not host:
        raise EmailError("Email isn't set up on this server.")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender(), to, subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    port = int(os.environ.get("SMTP_PORT") or 587)
    user = os.environ.get("SMTP_USERNAME") or ""
    password = get_secret("SMTP_PASSWORD") or ""
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=15) as smtp:
                if user:
                    smtp.login(user, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if user:
                    smtp.login(user, password)
                smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        logger.warning("SMTP send failed: %s", type(e).__name__)
        raise EmailError("Couldn't send the email. Check the SMTP settings.") from e


def app_url(path: str = "") -> str:
    """Where links in emails point: WIPIT_APP_URL, else the production app, else the local dev server."""
    base = (os.environ.get("WIPIT_APP_URL") or "").strip().rstrip("/")
    if not base:
        base = "https://app.wipit.dev" if os.environ.get("WIPIT_ENV") == "production" else "http://localhost:3000"
    return f"{base}{path}"


def _layout(heading: str, body_html: str) -> str:
    return (
        '<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:480px;margin:0 auto;'
        'padding:32px 24px;color:#0f172a">'
        f'<p style="font-size:18px;font-weight:600;margin:0 0 24px">WIPit</p>'
        f'<h1 style="font-size:20px;margin:0 0 16px">{heading}</h1>{body_html}'
        '<p style="font-size:12px;color:#64748b;margin-top:32px">If you didn\'t expect this email, you can ignore it.</p>'
        '</div>'
    )


def send_verification_code(to: str, code: str, minutes: int) -> None:
    text = (f"Your WIPit verification code is {code}\n\n"
            f"Enter it on the sign-up page to confirm your email. It expires in {minutes} minutes.\n\n"
            "If you didn't try to create a WIPit account, ignore this email.")
    html = _layout(
        "Confirm your email",
        f'<p style="margin:0 0 16px">Enter this code on the sign-up page. It expires in {minutes} minutes.</p>'
        f'<p style="font-size:32px;font-weight:700;letter-spacing:8px;margin:0 0 16px">{code}</p>',
    )
    send(to, f"{code} is your WIPit code", text, html)


def send_invitation(to: str, inviter: str, project: str, team: str, link: str, message: Optional[str]) -> None:
    from html import escape
    note = f'\n\n"{message}"' if message else ""
    text = (f"{inviter} invited you to join the {team} team in {project} on WIPit.{note}\n\n"
            f"Accept the invitation: {link}\n\nSign up or sign in with this email address ({to}) to join.")
    html = _layout(
        f"Join {escape(project)} on WIPit",
        f'<p style="margin:0 0 16px">{escape(inviter)} invited you to the <b>{escape(team)}</b> team.</p>'
        + (f'<p style="margin:0 0 16px;color:#475569">&ldquo;{escape(message)}&rdquo;</p>' if message else "")
        + f'<p style="margin:24px 0"><a href="{escape(link)}" style="background:#7c3aed;color:#fff;padding:10px 18px;'
          'border-radius:8px;text-decoration:none;font-weight:600">Accept invitation</a></p>'
          f'<p style="font-size:13px;color:#475569">Sign up or sign in with {escape(to)} to join.</p>',
    )
    send(to, f"{inviter} invited you to {project} on WIPit", text, html)
