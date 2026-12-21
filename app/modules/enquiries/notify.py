"""Tells the club's staff that an enquiry has arrived, when mail is set up.

Set SMTP_HOST, SMTP_FROM and ENQUIRY_NOTIFY_EMAILS to switch it on. The email carries no
personal details: staff read the enquiry in the admin area, behind sign-in."""

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings


logger = logging.getLogger(__name__)

SOURCES = {"pgda": "PGDA course enquiry", "contact": "Contact form message", "job": "Job submission"}


def recipients() -> list[str]:
    return [address.strip() for address in settings.ENQUIRY_NOTIFY_EMAILS.split(",") if address.strip()]


def configured() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_FROM and recipients())


def new_enquiry(enquiry_id: int, source: str) -> None:
    if not configured():
        return
    message = EmailMessage()
    message["Subject"] = f"New {SOURCES.get(str(source), 'enquiry')} on the website"
    message["From"] = settings.SMTP_FROM
    message["To"] = ", ".join(recipients())
    message.set_content(
        f"A new {SOURCES.get(str(source), 'enquiry').lower()} has arrived (number {enquiry_id}).\n\n"
        "Sign in to the admin area and open Enquiries to read and answer it.\n"
    )
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
            if settings.SMTP_STARTTLS:
                server.starttls()
            if settings.SMTP_USERNAME:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD.get_secret_value())
            server.send_message(message)
    except (OSError, smtplib.SMTPException):
        # The enquiry is stored either way; staff still see it in the admin area.
        logger.exception("Could not send the email about enquiry %s", enquiry_id)
