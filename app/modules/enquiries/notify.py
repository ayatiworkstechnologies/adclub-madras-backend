"""Emails the club's staff the details of a new enquiry, when mail is set up.

Set SMTP_HOST, SMTP_FROM and a recipient list (ENQUIRY_NOTIFY_EMAILS, or one list per form:
ENQUIRY_NOTIFY_EMAILS_CONTACT, _PGDA, _JOB) to switch it on.

The enquiry is stored before any email is tried, so a mail failure never loses it. Each enquiry
records how its email went (`notify_status`), and is sent at most once: an attempt first claims
the row, so two attempts at the same time cannot both send. A failed email is tried again by
`python -m scripts.retry_notifications`, at most MAX_ATTEMPTS times in all."""

import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from sqlalchemy import select, update

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.auth.service import utc_now
from app.modules.enquiries import email_html
from app.modules.enquiries.model import Enquiry, EnquirySource, NotifyStatus


logger = logging.getLogger(__name__)

SOURCES = {"pgda": "PGDA course enquiry", "contact": "Contact form message", "job": "Job submission"}
TITLES = {"pgda": "New PGDA course enquiry", "contact": "New contact form message", "job": "New job submission"}
FORM_NAMES = {"pgda": "PGDA course enquiry form", "contact": "Contact form", "job": "Careers form"}
MAX_ATTEMPTS = 5
# An attempt that has not finished in this time was cut short, for example by a restart.
STALE_SENDING = timedelta(minutes=15)
# India has no daylight saving time.
IST = timezone(timedelta(hours=5, minutes=30), "IST")


def recipients(source: str) -> list[str]:
    lists = settings.enquiry_recipient_lists
    per_form = lists.get({
        EnquirySource.CONTACT: "ENQUIRY_NOTIFY_EMAILS_CONTACT",
        EnquirySource.PGDA: "ENQUIRY_NOTIFY_EMAILS_PGDA",
        EnquirySource.JOB: "ENQUIRY_NOTIFY_EMAILS_JOB",
    }.get(source, ""), [])
    return per_form or lists["ENQUIRY_NOTIFY_EMAILS"]


def configured(source: str) -> bool:
    """Mail is on for this form, to approved addresses only, over TLS (checked again here, as
    well as when the API starts, so that no setting can send an enquiry elsewhere)."""
    return bool(settings.SMTP_HOST and settings.SMTP_FROM and recipients(source)) and settings.smtp_problem() is None


def initial_status(source: str) -> NotifyStatus:
    return NotifyStatus.PENDING if configured(source) else NotifyStatus.OFF


def _one_line(text: str) -> str:
    return " ".join(text.split())


def compose(enquiry: Enquiry) -> EmailMessage:
    """The email about one enquiry: plain text, with the branded HTML version as an alternative."""
    content = content_of(enquiry)
    fields: list[tuple[str, str]] = [("Name", enquiry.name)]
    if enquiry.source == EnquirySource.JOB:
        fields = [("Company", enquiry.company), ("Job title", enquiry.profile)]
    elif enquiry.company:
        fields.append(("Company", enquiry.company))
    fields += [("Email", enquiry.email), ("Phone", enquiry.mobile)]
    if enquiry.source == EnquirySource.PGDA:
        fields.append(("Profile", enquiry.profile))

    kind = SOURCES.get(str(enquiry.source), "Enquiry")
    # Lower-case the opening word for the sentence, but keep an acronym such as PGDA.
    noun = kind if kind.split()[0].isupper() else kind[0].lower() + kind[1:]
    lines = [f"A new {noun} arrived on the website (number {enquiry.id}).", ""]
    lines += [f"{label}: {_one_line(value)}" for label, value in fields if value]
    lines.append(f"Received: {content.received}")
    if content.status:
        lines.append(f"Status: {content.status}")
    if enquiry.message:
        lines += ["", "Details:" if enquiry.source == EnquirySource.JOB else "Message:", enquiry.message]
    if enquiry.source == EnquirySource.JOB:
        lines += ["", "The logo is in the admin area. Nothing is published until a listing is made from it and published."]
    lines.append("")

    message = EmailMessage()
    who = enquiry.company if enquiry.source == EnquirySource.JOB else enquiry.name
    message["Subject"] = _one_line(f"New {kind}: {who}")[:200]
    message["From"] = sender()
    message["To"] = ", ".join(recipients(enquiry.source))
    # Answering the email answers the sender.
    message["Reply-To"] = formataddr((_one_line(enquiry.name), enquiry.email))
    message.set_content("\n".join(lines))
    message.add_alternative(email_html.render(content), subtype="html")
    # The logo travels with the HTML part (multipart/related), shown by its Content-ID.
    html = message.get_payload()[1]
    html.add_related(email_html.logo_png(), "image", "png", cid=f"<{email_html.LOGO_CID}>",
                     filename="adclub-logo.png", disposition="inline")
    return message


# The lines JobSubmission.details puts before a job's description.
JOB_DETAIL_LABELS = ("Job type", "Location", "Applications to", "Website", "Tagline", "Video", "Twitter")


def _job_details(message: str) -> tuple[list[tuple[str, str]], str]:
    """A job's stored details as labelled rows, and its description. A message in any other
    shape is kept whole as the description."""
    head, _, description = message.partition("\n\n")
    pairs = [line.partition(": ") for line in head.split("\n")] if head else []
    if all(sep and label in JOB_DETAIL_LABELS for label, sep, _ in pairs):
        return [(label, value) for label, _, value in pairs if value.strip()], description
    return [], message


def content_of(enquiry: Enquiry) -> email_html.EmailContent:
    """What the email about this enquiry says, from its stored values."""
    source = str(enquiry.source)
    received = enquiry.created_at.replace(tzinfo=timezone.utc).astimezone(IST)
    message_title, message = "Message", enquiry.message or ""
    if enquiry.source == EnquirySource.JOB:
        extra, message = _job_details(message)
        fields = [("Company", enquiry.company), ("Job title", enquiry.profile), ("Email", enquiry.email),
                  ("Phone", enquiry.mobile), *extra]
        message_title = "Job description"
    elif enquiry.source == EnquirySource.PGDA:
        fields = [("Name", enquiry.name), ("Email", enquiry.email), ("Phone", enquiry.mobile), ("Profile", enquiry.profile)]
    else:
        fields = [("Name", enquiry.name), ("Company", enquiry.company), ("Email", enquiry.email), ("Phone", enquiry.mobile)]
    is_job = enquiry.source == EnquirySource.JOB
    return email_html.EmailContent(
        form=source if source in SOURCES else "contact",
        form_name=FORM_NAMES.get(source, "website form"),
        title=TITLES.get(source, "New enquiry"),
        who=_one_line((enquiry.company if is_job else enquiry.name) or enquiry.email),
        reply_name=_one_line(enquiry.name or enquiry.email),
        reference=enquiry.id,
        received=f"{received:%d %b %Y, %I:%M %p} IST",
        fields=[(label, value) for label, value in fields if value and str(value).strip()],
        message_title=message_title,
        message=message,
        status="Pending approval" if is_job else "",
    )


def sender() -> str:
    """SMTP_FROM's address, shown with SMTP_FROM_NAME (Ad Club Madras)."""
    address = parseaddr(settings.SMTP_FROM)[1] or settings.SMTP_FROM.strip()
    name = _one_line(settings.SMTP_FROM_NAME)
    return formataddr((name, address)) if name else address


def _deliver(message: EmailMessage) -> None:
    # Verifies the server's certificate and name; smtplib does not by default.
    tls = ssl.create_default_context()
    if settings.SMTP_SSL:
        server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20, context=tls)
    else:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20)
    with server:
        if settings.SMTP_STARTTLS and not settings.SMTP_SSL:
            # Fails, rather than going on unencrypted, when the server offers no TLS.
            server.starttls(context=tls)
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD.get_secret_value())
        server.send_message(message)


def send(enquiry_id: int) -> NotifyStatus | None:
    """Sends the email about one enquiry, if it is due. Returns how it went, or None when the
    enquiry was not due (already sent, being sent, spam, or out of attempts)."""

    with SessionLocal() as db:
        now = utc_now()
        claimed = db.execute(
            update(Enquiry)
            .where(
                Enquiry.id == enquiry_id,
                Enquiry.notify_status.in_([NotifyStatus.PENDING, NotifyStatus.FAILED]),
                Enquiry.notify_attempts < MAX_ATTEMPTS,
            )
            .values(notify_status=NotifyStatus.SENDING, notify_attempts=Enquiry.notify_attempts + 1, notify_attempted_at=now)
        ).rowcount
        db.commit()
        if claimed != 1:
            return None

        enquiry = db.get(Enquiry, enquiry_id)
        if not configured(enquiry.source):
            enquiry.notify_status, enquiry.notify_error = NotifyStatus.OFF, ""
            db.commit()
            return NotifyStatus.OFF
        try:
            _deliver(compose(enquiry))
        except (OSError, smtplib.SMTPException, ValueError) as error:
            enquiry.notify_status = NotifyStatus.FAILED
            enquiry.notify_error = describe(error)
            db.commit()
            # The enquiry is stored either way; staff still see it in the admin area.
            logger.warning("Email about enquiry %s failed (attempt %s of %s): %s",
                           enquiry_id, enquiry.notify_attempts, MAX_ATTEMPTS, enquiry.notify_error)
            return NotifyStatus.FAILED
        enquiry.notify_status, enquiry.notify_error = NotifyStatus.SENT, ""
        db.commit()
        logger.info("Email about enquiry %s sent", enquiry_id)
        return NotifyStatus.SENT


def describe(error: Exception) -> str:
    """A fixed sentence for staff and the log. The mail server's own text is never kept: it can
    name accounts, hosts or addresses."""
    code = getattr(error, "smtp_code", None)
    suffix = f" (code {code})" if isinstance(code, int) else ""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return f"The mail server refused the sign-in{suffix}. Check SMTP_USERNAME and SMTP_PASSWORD."
    if isinstance(error, smtplib.SMTPNotSupportedError):
        return "The mail server does not offer TLS, so nothing was sent."
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "The mail server refused the recipients."
    if isinstance(error, smtplib.SMTPSenderRefused):
        return f"The mail server refused the sender address{suffix}. Check SMTP_FROM."
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return "The mail server closed the connection."
    if isinstance(error, smtplib.SMTPResponseException):
        return f"The mail server refused the email{suffix}."
    if isinstance(error, smtplib.SMTPException):
        return "The mail server could not take the email."
    if isinstance(error, ssl.SSLError):
        return "The secure connection to the mail server failed (certificate or TLS)."
    if isinstance(error, TimeoutError):
        return "The mail server did not answer in time."
    if isinstance(error, OSError):
        return "Could not reach the mail server."
    return "The email could not be prepared."


def due(db, now: datetime) -> list[int]:
    """Enquiries whose email should be tried again: failed ones with attempts left, pending ones
    whose first try never ran, and attempts cut short (these are marked failed first)."""

    db.execute(
        update(Enquiry)
        .where(Enquiry.notify_status == NotifyStatus.SENDING, Enquiry.notify_attempted_at < now - STALE_SENDING)
        .values(notify_status=NotifyStatus.FAILED, notify_error="The attempt was interrupted")
    )
    db.commit()
    return list(db.scalars(
        select(Enquiry.id)
        .where(
            Enquiry.notify_status.in_([NotifyStatus.FAILED, NotifyStatus.PENDING]),
            Enquiry.notify_attempts < MAX_ATTEMPTS,
            Enquiry.created_at < now - timedelta(minutes=2),
        )
        .order_by(Enquiry.id)
    ))
