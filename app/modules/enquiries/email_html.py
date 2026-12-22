"""The branded HTML part of the staff email about an enquiry.

The layout is in email_templates/: base.html (the club header and footer) and one
content template per form (contact.html, pgda.html, job.html). They are built for email clients:
tables, inline styles, no scripts and no web fonts. Every value a visitor typed is escaped here,
before it reaches a template."""

import re
from dataclasses import dataclass
from functools import lru_cache
from html import escape
from pathlib import Path
from string import Template

TEMPLATES = Path(__file__).with_name("email_templates")
# The club's logo as a PNG (email clients do not show SVG), sent inside each email and shown
# through its Content-ID, so it appears without loading anything from a website.
LOGO_FILE = TEMPLATES / "adclub-logo.png"
LOGO_CID = "adclub-logo@adclubmadras.com"


@lru_cache
def logo_png() -> bytes:
    return LOGO_FILE.read_bytes()

_EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_PHONE = re.compile(r"^\+?[0-9][0-9 ()-]{4,24}$")

_FONT = "font-family:Arial, Helvetica, sans-serif;"


@dataclass
class EmailContent:
    """What one email says; the same data also makes the plain-text part."""

    form: str  # contact, pgda or job
    form_name: str  # "Contact form"
    title: str  # "New contact form message"
    who: str  # the person or company, as the intro names them
    reply_name: str
    reference: int
    received: str  # "22 Dec 2026, 02:40 PM IST"
    fields: list[tuple[str, str]]
    message_title: str = ""
    message: str = ""
    status: str = ""  # shown as a badge, such as "Pending approval"


@lru_cache
def _template(name: str) -> Template:
    return Template((TEMPLATES / name).read_text(encoding="utf-8"))


def _e(value: str) -> str:
    return escape(str(value), quote=True)


def _multiline(value: str) -> str:
    """Escaped, with the visitor's line breaks kept (Outlook ignores white-space: pre-wrap)."""
    lines = str(value).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "<br>\n".join(_e(line) for line in lines)


def _value(label: str, value: str) -> str:
    """Email addresses and phone numbers become links; nothing else a visitor typed does."""
    text = _e(value)
    link = f"color:#0F6546; text-decoration:underline; {_FONT}"
    if label in ("Email", "Applications to") and _EMAIL.match(value):
        return f'<a href="mailto:{_e(value)}" style="{link}">{text}</a>'
    if label == "Phone" and _PHONE.match(value):
        return f'<a href="tel:{_e(re.sub(r"[^0-9+]", "", value))}" style="{link}">{text}</a>'
    return _multiline(value)


def _rows(rows: list[tuple[str, str]]) -> str:
    cells = []
    for i, (label, value) in enumerate(rows):
        line = "border-top:1px solid #F7E7C6;" if i else ""
        cells.append(
            "<tr>"
            f'<td class="detail-label" width="150" valign="top" style="width:150px; padding:12px 16px 12px 0; {line} {_FONT} '
            f'font-size:13px; line-height:20px; font-weight:bold; color:#5E5A4F;">{_e(label)}</td>'
            f'<td class="detail-value" valign="top" style="padding:12px 0; {line} {_FONT} font-size:15px; line-height:22px; '
            f'color:#171717; word-break:break-word;">{value}</td>'
            "</tr>"
        )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 24px 0;">'
        + "".join(cells) + "</table>"
    )


def _summary(content: EmailContent) -> str:
    rows = [("Reference", f"#{content.reference}"), ("Received", _e(content.received))]
    if content.status:
        rows.append((
            "Status",
            f'<span style="display:inline-block; padding:3px 10px; border-radius:12px; background-color:#FEC902; '
            f'border:1px solid #E0B200; {_FONT} font-size:13px; line-height:18px; font-weight:bold; color:#171717;">'
            f"{_e(content.status)}</span>",
        ))
    cells = "".join(
        f'<tr><td style="padding:3px 12px 3px 0; {_FONT} font-size:13px; line-height:20px; color:#5E5A4F;">{label}</td>'
        f'<td style="padding:3px 0; {_FONT} font-size:13px; line-height:20px; font-weight:bold; color:#171717;">{value}</td></tr>'
        for label, value in rows
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 24px 0;">'
        '<tr><td bgcolor="#FFFAE5" style="background-color:#FFFAE5; padding:14px 18px; border-radius:4px;">'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0">{cells}</table>'
        "</td></tr></table>"
    )


def _details(content: EmailContent) -> str:
    return _rows([(label, _value(label, value)) for label, value in content.fields])


def _message(content: EmailContent) -> str:
    if not content.message.strip():
        return ""
    return (
        f'<p style="margin:0 0 8px 0; {_FONT} font-size:13px; line-height:20px; font-weight:bold; color:#5E5A4F;">'
        f"{_e(content.message_title)}</p>"
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 24px 0;">'
        '<tr><td style="padding:16px 18px; border:1px solid #F7E7C6; border-radius:4px; '
        f'{_FONT} font-size:15px; line-height:23px; color:#171717; word-break:break-word;">'
        f"{_multiline(content.message.strip())}</td></tr></table>"
    )


def render(content: EmailContent) -> str:
    body = _template(f"{content.form}.html").substitute(
        who=_e(content.who),
        summary=_summary(content),
        details=_details(content),
        message=_message(content),
    )
    return _template("base.html").substitute(
        title=_e(f"{content.title}: {content.who}"),
        preheader=_e(f"Reference #{content.reference}, received {content.received}."),
        content=body,
        logo_src=f"cid:{LOGO_CID}",
        form_name=_e(content.form_name),
        reply_name=_e(content.reply_name),
    )
