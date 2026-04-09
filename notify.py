"""
notify.py
---------
Sends run-summary notifications via Email (Gmail SMTP).

Run this file directly to test your email setup:
    python notify.py
"""

import logging
import smtplib
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import config

logger = logging.getLogger(__name__)


def _build_subject(results: list[dict]) -> str:
    """Build a meaningful email subject based on run results."""
    applied   = [r for r in results if r.get("status") == "SUCCESS"]
    skipped   = [r for r in results if r.get("status") == "SKIPPED_STATE"]
    no_issues = [r for r in results if r.get("status") == "NO_ISSUES"]

    if applied:
        names = ", ".join(r["company_name"] for r in applied[:2])
        suffix = f" (+{len(applied)-2} more)" if len(applied) > 2 else ""
        return f"[MeroShare Bot] Applied for {names}{suffix}"
    elif skipped and not no_issues:
        names = ", ".join(r["company_name"] for r in skipped[:2])
        suffix = f" (+{len(skipped)-2} more)" if len(skipped) > 2 else ""
        return f"[MeroShare Bot] Already applied - {names}{suffix}"
    elif no_issues:
        return "[MeroShare Bot] No new IPOs found"
    else:
        return "[MeroShare Bot] Run completed with issues"


def _build_body(results: list[dict], errors: list[str]) -> str:
    """Build a clean plain-text email body."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "MeroShare IPO Bot — Run Report",
        "=" * 40,
        f"Run time : {now}",
        f"Results  : {len(results)} item(s)",
        "",
    ]

    if not results and not errors:
        lines.append("No new Ordinary Share IPOs found. Nothing to apply for.")
    else:
        for r in results:
            company = r.get("company_name", "Unknown")
            status  = r.get("status", "UNKNOWN")
            detail  = r.get("message", "")

            if status == "SUCCESS":
                lines.append(f"  [APPLIED]          {company}")
            elif status == "ALREADY_APPLIED":
                lines.append(f"  [ALREADY APPLIED]  {company}")
            elif status == "SKIPPED_STATE":
                lines.append(f"  [SKIPPED]          {company} (applied in previous run)")
            elif status == "NO_ISSUES":
                lines.append(f"  [INFO]             No active IPOs found on MeroShare")
            elif status == "INVALID_CRN":
                lines.append(f"  [INVALID CRN]      {company} — check your CRN_NUMBER in .env")
            elif status == "INVALID_PIN":
                lines.append(f"  [INVALID PIN]      {company} — check your TRANSACTION_PIN in .env")
            elif status == "ERROR":
                lines.append(f"  [ERROR]            {company} — {detail}")
            else:
                lines.append(f"  [{status}]  {company} — {detail}")

        if errors:
            lines += ["", "Run-level Errors:", "-" * 20]
            for e in errors:
                lines.append(f"  - {e}")

    lines += [
        "",
        "=" * 40,
        "This is an automated message from your MeroShare IPO Bot.",
        "Do not reply to this email.",
    ]
    return "\n".join(lines)


def send_notification(results: list[dict], errors: list[str]) -> bool:
    """
    Send the run summary email.
    Returns True if sent successfully, False otherwise.
    """
    subject = _build_subject(results)
    body    = _build_body(results, errors)
    return _send_email(subject, body)


def send_error_alert(error_message: str) -> None:
    """Send a critical failure alert email."""
    now  = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    subject = "[MeroShare Bot] 🚨 Critical Failure"
    body = (
        f"MeroShare IPO Bot — CRITICAL FAILURE\n"
        f"{'=' * 40}\n"
        f"Time: {now}\n\n"
        f"Error:\n{error_message[:2000]}\n\n"
        f"Please check your bot configuration and logs."
    )
    _send_email(subject, body)


def _send_email(subject: str, body: str) -> bool:
    """
    Core email sending function using Gmail SMTP with TLS.

    Uses:
        SENDER_EMAIL    — Gmail address to send FROM (must be same as App Password account)
        SENDER_APP_PASS — Gmail App Password (16-char, NOT your Gmail login password)
        RECEIVER_EMAIL  — Address to send TO
    """
    try:
        msg = MIMEMultipart()
        msg["From"]    = config.SENDER_EMAIL
        msg["To"]      = config.RECEIVER_EMAIL
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        logger.info(
            "[notify] Connecting to Gmail SMTP (smtp.gmail.com:587)..."
        )

        with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(config.SENDER_EMAIL, config.SENDER_APP_PASS)
            server.sendmail(config.SENDER_EMAIL, config.RECEIVER_EMAIL, msg.as_string())

        logger.info(
            "[notify] Email sent successfully to %s", config.RECEIVER_EMAIL
        )
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error(
            "[notify] Gmail authentication failed!\n"
            "  FIX: SENDER_APP_PASS is wrong or not an App Password.\n"
            "  Steps to get a Gmail App Password:\n"
            "    1. Go to myaccount.google.com\n"
            "    2. Security → 2-Step Verification (must be ON)\n"
            "    3. Security → App passwords\n"
            "    4. Create one for 'Mail' and paste the 16-char code into SENDER_APP_PASS in .env"
        )
    except smtplib.SMTPRecipientsRefused:
        logger.error(
            "[notify] Recipient email '%s' was refused by Gmail.",
            config.RECEIVER_EMAIL
        )
    except smtplib.SMTPException as exc:
        logger.error("[notify] SMTP error: %s", exc)
    except TimeoutError:
        logger.error(
            "[notify] Connection to smtp.gmail.com timed out. Check your internet."
        )
    except Exception as exc:
        logger.error("[notify] Unexpected email error: %s", exc)

    return False


# ─────────────────────────────────────────────────────────────────────────────
# Run directly to test email:  python notify.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(levelname)s — %(message)s")

    print("\n" + "=" * 50)
    print("  MeroShare Bot — Email Setup Test")
    print("=" * 50)
    print(f"\n  Sending FROM : {config.SENDER_EMAIL}")
    print(f"  Sending TO   : {config.RECEIVER_EMAIL}")
    print(f"  App Password : {'*' * 12}{config.SENDER_APP_PASS[-4:]}")
    print()

    print("Sending test email...")
    success = _send_email(
        subject="[MeroShare Bot] ✅ Test Email — Setup Working",
        body=(
            "This is a test email from your MeroShare IPO Bot.\n\n"
            "If you received this, your email notification setup is working correctly!\n\n"
            "The bot will send you a report after each run."
        ),
    )

    if success:
        print(f"\n✅ Test email sent! Check your inbox at {config.RECEIVER_EMAIL}\n")
    else:
        print("\n❌ Email failed. Read the error above and fix your .env settings.\n")
        print("Common fixes:")
        print("  1. SENDER_APP_PASS must be a Gmail App Password (not your login password)")
        print("  2. Enable 2-Step Verification on your Google account first")
        print("  3. Go to: myaccount.google.com → Security → App passwords")
        print()

    sys.exit(0 if success else 1)
