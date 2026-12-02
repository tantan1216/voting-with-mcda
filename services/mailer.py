"""Verification email delivery.

Real delivery uses SMTP with STARTTLS/SSL. For local demo runs (or tests) the
message can be placed in ``instance/mail_outbox``; the raw code is never
returned in an HTTP response and never written to application logs.
"""
import os
import secrets
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from flask import current_app


class MailDeliveryError(RuntimeError):
    """Raised when a verification email could not be handed to a mail server."""


def _build_message(to_email, full_name, code, expires_minutes):
    app = current_app
    greeting = full_name or "Student"
    safe_greeting = escape(greeting)
    text = (
        f"Hello {greeting},\n\n"
        "Use the verification code below to finish creating your PLMUN Voting "
        "System account:\n\n"
        f"    {code}\n\n"
        f"This code expires in {expires_minutes} minutes. It can be used once.\n"
        "If you did not request this account, you can safely ignore this email.\n\n"
        "For your security, never share this code with anyone.\n"
    )
    html = f"""\
<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:#063d20;color:#ffffff;font-family:Arial,sans-serif">
    <div style="max-width:520px;margin:0 auto;background:#0d5229;border:1px solid #2f8a4b;border-radius:18px;padding:28px">
      <h1 style="margin:0 0 12px;font-size:22px;color:#a9e900">PLMUN Voting System</h1>
      <p style="margin:0 0 16px">Hello {safe_greeting},</p>
      <p style="margin:0 0 16px">Use this code to verify your institutional email and activate your account:</p>
      <p style="margin:0 0 18px;font-size:34px;letter-spacing:8px;font-weight:bold;color:#ffe500;text-align:center">{code}</p>
      <p style="margin:0 0 12px">This code expires in <strong>{expires_minutes} minutes</strong> and can be used once.</p>
      <p style="margin:0;color:#c9e6d3;font-size:13px">If you did not request this account, you can ignore this email. Never share this code with anyone.</p>
    </div>
  </body>
</html>
"""
    message = EmailMessage()
    message["Subject"] = "Your PLMUN account verification code"
    message["From"] = formataddr(
        (app.config.get("MAIL_FROM_NAME", "PLMUN Voting System"),
         app.config.get("MAIL_FROM", "no-reply@plmun.edu.ph"))
    )
    message["To"] = to_email
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    return message


def _capture_for_testing(code, to_email):
    """Keep the code only in the test process, never in production paths."""
    outbox = current_app.extensions.setdefault("mail_outbox", [])
    outbox.append({
        "to": to_email,
        "code": code,
        "sent_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })


def _write_outbox_file(message):
    """Local demo backend: save an .eml file inside the git-ignored instance dir."""
    directory = current_app.config.get(
        "MAIL_OUTBOX_DIR",
        os.path.join(current_app.root_path, "instance", "mail_outbox"),
    )
    os.makedirs(directory, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"{stamp}-{secrets.token_hex(4)}.eml"
    with open(os.path.join(directory, filename), "wb") as handle:
        handle.write(bytes(message))


def send_verification_email(to_email, full_name, code, expires_minutes=None):
    """Send (or locally capture) a verification email.

    Raises :class:`MailDeliveryError` when no real mail server is configured.
    The exception text deliberately contains no OTP and no email address.
    """
    app = current_app
    expires_minutes = expires_minutes or app.config.get("OTP_TTL_MINUTES", 5)

    if app.testing:
        _capture_for_testing(code, to_email)
        return

    message = _build_message(to_email, full_name, code, expires_minutes)

    if app.config.get("MAIL_SUPPRESS_SEND"):
        _write_outbox_file(message)
        return

    host = (app.config.get("SMTP_HOST") or "").strip()
    if not host:
        raise MailDeliveryError(
            "Email delivery is not configured. Set SMTP_HOST (and the other "
            "SMTP settings) before registering real students."
        )

    port = int(app.config.get("SMTP_PORT", 587))
    timeout = int(app.config.get("SMTP_TIMEOUT", 15))
    context = ssl.create_default_context()
    try:
        if app.config.get("SMTP_USE_SSL"):
            server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=timeout)
        with server:
            server.ehlo()
            if app.config.get("SMTP_USE_TLS") and not app.config.get("SMTP_USE_SSL"):
                server.starttls(context=context)
                server.ehlo()
            username = app.config.get("SMTP_USERNAME")
            if username:
                server.login(username, app.config.get("SMTP_PASSWORD", ""))
            server.send_message(message)
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        raise MailDeliveryError(
            "The verification email could not be delivered right now. "
            "Please try resending it in a moment."
        ) from exc
