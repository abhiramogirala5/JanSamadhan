"""Twilio WhatsApp notification service (stdlib/httpx, no LLM, graceful no-op when unconfigured)."""
import logging
import re

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

STATUS_MESSAGES = {
    "assigned": lambda ticket, title, _reason: (
        f"Your complaint has been assigned to a department and is under review.\n\n"
        f"Ticket: *{ticket}*\nIssue: {title}"
    ),
    "in_progress": lambda ticket, title, _reason: (
        f"Work has started on your complaint. Our team is actively working on it.\n\n"
        f"Ticket: *{ticket}*\nIssue: {title}"
    ),
    "resolved": lambda ticket, title, _reason: (
        f"Great news! Your complaint has been resolved. Thank you for reporting it.\n\n"
        f"Ticket: *{ticket}*\nIssue: {title}"
    ),
    "rejected": lambda ticket, title, reason: (
        f"Your complaint was rejected.\n\n"
        f"Ticket: *{ticket}*\nIssue: {title}\n\n*Reason:* {reason or 'Not specified'}"
    ),
    "escalated": lambda ticket, title, _reason: (
        f"Your complaint has been escalated to higher authorities for priority attention.\n\n"
        f"Ticket: *{ticket}*\nIssue: {title}"
    ),
}


def strip_to_indian_phone(raw: str | None) -> str:
    """Strip WhatsApp prefix and Indian country code to a 10-digit phone string."""
    if not raw:
        return ""
    cleaned = raw.replace("whatsapp:", "").strip()
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[2:]
    return digits.lstrip("0")


def to_e164_india(phone: str) -> str:
    """Normalize a phone string to E.164 format (+91...)."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("91") and len(digits) > 10:
        return f"+{digits}"
    return f"+91{digits}"


def send_whatsapp(phone: str | None, message: str, timeout: float = 5.0) -> bool:
    """Send a WhatsApp message via Twilio REST API. Returns False cleanly if unconfigured or on error."""
    if not settings.twilio_account_sid or not settings.twilio_auth_token:
        logger.info("[WhatsApp] Twilio not configured — skipping send")
        return False
    if not phone:
        return False

    to = f"whatsapp:{to_e164_india(phone)}"
    url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json"
    try:
        resp = httpx.post(
            url,
            data={"From": settings.twilio_whatsapp_from, "To": to, "Body": message},
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            timeout=timeout,
        )
        resp.raise_for_status()
        logger.info("[WhatsApp] Sent to %s", to)
        return True
    except Exception as exc:
        logger.warning("[WhatsApp] Failed to send to %s: %s", to, exc)
        return False


def notify_status_change(
    phone: str | None,
    ticket_number: str,
    status: str,
    reason: str = "",
    title: str = "",
) -> bool:
    """Send a formatted complaint status update message to a citizen."""
    builder = STATUS_MESSAGES.get(status)
    if not builder:
        return False
    body = (
        f"*JanSamadhan Update*\n\n"
        f"{builder(ticket_number, title, reason)}\n\n"
        f"Track your complaint at {settings.frontend_url}"
    )
    return send_whatsapp(phone, body)
